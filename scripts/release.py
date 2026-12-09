#!/usr/bin/env python3
# Copyright (C) 2026 the xrnrule authors
#
# This file is part of Loop Habit Tracker (the xrnloop fork). It is free software under the GNU
# General Public License, version 3 or later; see LICENSE.txt.
"""Publishes the phone app's release APK to the xrnloop server's /update/. The app finds it there
(Settings → Update), checks it and installs it on a tap, so a release needs no cable and no adb.

    python3 scripts/release.py            build, check and publish
    python3 scripts/release.py --check    everything up to the upload, which it leaves out

It stops at the first thing wrong, before anything reaches the server:

- the checkout must be on xrnloop (the default branch) with nothing uncommitted: what is built is what the folders hold;
- the release key's settings (../xrn-signing.properties beside the repo) must be there, which they
  are only from the main checkout: elsewhere Gradle builds an unsigned APK;
- the server must not already have this versionCode or a later one. Nothing is bumped here: bump
  versionCode and versionName in uhabits-android/build.gradle.kts in a commit of their own first;
- the APK must be signed by the certificate pinned in the config ("signer"), the one the app on
  the phone carries, or Android refuses the update.

Reads ~/.config/xrnloop/release.json, which never enters the repo:

    { "server": "https://<host>/xrnloop", "ssh": ["<ssh host>", "<another way in>"],
      "signer": "<SHA-256 of the installed app's signing certificate>",
      "dir": "<the server's data folder>/update" }

"dir" is relative to the ssh login's home and defaults to xrnloop-sync/data/update. The first ssh
host that answers is used. The APK goes up first and app.json last, each written beside its name and
moved into place, so the phone never hears of a file that isn't whole.

Gradle runs with JDK 17, as this fork's build needs: $JAVA_HOME when it is set, otherwise
/usr/lib/jvm/java-17-openjdk when that is there.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.request

ANDROID = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = ANDROID
GRADLE = os.path.join(ANDROID, "uhabits-android", "build.gradle.kts")
APK_DIR = os.path.join(ANDROID, "uhabits-android", "build", "outputs", "apk", "release")
SIGNING = os.path.join(os.path.dirname(REPO), "xrn-signing.properties")
CONFIG = os.path.join(os.path.expanduser("~"), ".config", "xrnloop", "release.json")
RELEASE_BRANCH = "xrnloop"
PACKAGE = "com.xern.xrnloop"
DEFAULT_DIR = "xrnloop-sync/data/update"
JDK17 = "/usr/lib/jvm/java-17-openjdk"
UPDATE_PATH = "/update/app.json"
SAFE_DIR = re.compile(r"[A-Za-z0-9._/-]+")


class Refused(Exception):
    """Why this isn't released."""


def tree_refusals(git):
    """Why the checkout isn't one to release from; empty if it is. `git(*args)` returns git's output."""
    out = []
    branch = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch != RELEASE_BRANCH:
        out.append(f"on {branch}, not {RELEASE_BRANCH}")
    changed = git("status", "--porcelain").strip()
    if changed:
        out.append(f"not committed:\n{changed}")
    return out


def pinned_signer(text):
    """The config's "signer" as apksigner prints a SHA-256: lower case hex, no colons."""
    signer = str(text or "").lower().replace(":", "").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", signer):
        raise Refused(f'{CONFIG} needs "signer": the SHA-256 of the installed app\'s signing certificate')
    return signer


def read_config(doc):
    """(server, ssh hosts, signer, remote dir) from release.json's contents."""
    if not isinstance(doc, dict):
        raise Refused(f"{CONFIG} must hold a JSON object")
    server = str(doc.get("server") or "").rstrip("/")
    hosts = doc.get("ssh")
    hosts = [hosts] if isinstance(hosts, str) else hosts
    if not re.match(r"https://[^/]+", server):
        raise Refused(f'{CONFIG} needs "server": the server\'s https address, ending in /xrnloop')
    if not isinstance(hosts, list) or not hosts or not all(isinstance(h, str) and h for h in hosts):
        raise Refused(f'{CONFIG} needs "ssh": the server\'s ssh host, or a list of ways in')
    folder = str(doc.get("dir") or DEFAULT_DIR).strip("/")
    if not SAFE_DIR.fullmatch(folder) or ".." in folder.split("/"):
        raise Refused(f'{CONFIG}\'s "dir" must be a plain path under the ssh login\'s home')
    return server, hosts, pinned_signer(doc.get("signer")), folder


def version_code(gradle_text):
    match = re.search(r"\bversionCode\s*=\s*(\d+)", gradle_text)
    if not match:
        raise Refused(f"no versionCode in {GRADLE}")
    return int(match[1])


def check_newer(code, live):
    """Refuses a build the phone wouldn't take: the server's release has this versionCode or later."""
    live_code = live.get("versionCode") if isinstance(live, dict) else None
    if isinstance(live_code, int) and live_code >= code:
        raise Refused(
            f"the server already has build {live_code} ({live.get('versionName', '?')}), and this is {code}: "
            "bump versionCode and versionName in uhabits-android/build.gradle.kts in a commit of their own, then run this again"
        )


def signer_of(apksigner_output):
    """The first signer's certificate SHA-256 from `apksigner verify --print-certs`, or None."""
    match = re.search(r"certificate SHA-256 digest: ([0-9a-f]{64})", apksigner_output)
    return match[1] if match else None


def check_signer(cert, signer):
    """Unchecked is as bad as wrong: a build signed another way reached the server once, for another
    app, and the phone refused it."""
    if not cert:
        raise Refused("couldn't read the APK's signer to check it against the pinned one")
    if cert != signer:
        raise Refused(f"the APK is signed by {cert}, not the installed app's {signer}: the phone would refuse it")


def release_doc(apk, code, name):
    """app.json: what the phone app reads before downloading the APK it names."""
    return {
        "versionCode": code,
        "versionName": name,
        "apk": f"xrnloop-{code}.apk",
        "size": len(apk),
        "sha256": hashlib.sha256(apk).hexdigest(),
    }


def build_tools():
    """The newest build-tools of the SDK local.properties (or ANDROID_HOME) names."""
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    try:
        with open(os.path.join(ANDROID, "local.properties"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("sdk.dir="):
                    sdk = line.split("=", 1)[1].strip()
    except OSError:
        pass
    if not sdk or not os.path.isdir(os.path.join(sdk, "build-tools")):
        raise Refused("no Android SDK: set sdk.dir in local.properties or ANDROID_HOME")
    versions = sorted(os.listdir(os.path.join(sdk, "build-tools")),
                      key=lambda v: [int(p) if p.isdigit() else 0 for p in re.split(r"[.-]", v)])
    return os.path.join(sdk, "build-tools", versions[-1])


def gradle_env(environ):
    """The environment Gradle runs in: JDK 17 (this fork's build needs it) and the debug key's folder."""
    env = dict(environ, ANDROID_USER_HOME=environ.get("ANDROID_USER_HOME", os.path.expanduser("~/.android")))
    if not env.get("JAVA_HOME") and os.path.isdir(JDK17):
        env["JAVA_HOME"] = JDK17
    return env


def run(args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kw).stdout


def first_host(hosts):
    for host in hosts:
        ok = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, "true"],
                            capture_output=True).returncode == 0
        if ok:
            return host
    raise Refused(f"none of {', '.join(hosts)} answers over ssh")


def main(argv=None):
    p = argparse.ArgumentParser(description="Publish the phone app's release APK to the xrnloop server.")
    p.add_argument("--check", action="store_true", help="build and check, but upload nothing")
    args = p.parse_args(argv)

    refusals = tree_refusals(lambda *a: run(["git", "-C", REPO, *a]))
    if refusals:
        raise Refused("\n".join(refusals))
    if not os.path.isfile(SIGNING):
        raise Refused(f"no {SIGNING}: Gradle would build an unsigned APK. Releases are made from the main checkout")
    try:
        with open(CONFIG, encoding="utf-8") as f:
            config = json.load(f)
    except OSError:
        raise Refused(f"""no {CONFIG}. Create it with the server's address, its ssh host and the installed app's
signing certificate (apksigner verify --print-certs on the APK it was installed from):
  {{ "server": "https://<host>/xrnloop", "ssh": ["<ssh host>"], "signer": "<SHA-256>" }}""") from None
    server, hosts, signer, folder = read_config(config)
    host = first_host(hosts)
    remote = shlex.quote(folder)

    def ssh(command, data=None):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", host, command], input=data, check=True,
                              capture_output=True).stdout

    with open(GRADLE, encoding="utf-8") as f:
        code = version_code(f.read())
    live_text = ssh(f"cat {remote}/app.json 2>/dev/null || true").decode().strip()
    check_newer(code, json.loads(live_text) if live_text else None)

    # No daemon left behind: Gradle's and Kotlin's once held 8 GB of a laptop's memory.
    subprocess.run(["./gradlew", "--no-daemon", "-Pkotlin.compiler.execution.strategy=in-process",
                    ":uhabits-android:assembleRelease"], cwd=ANDROID, env=gradle_env(os.environ), check=True)
    with open(os.path.join(APK_DIR, "output-metadata.json"), encoding="utf-8") as f:
        built = json.load(f)["elements"][0]
    if built["versionCode"] != code:
        raise Refused(f"built versionCode {built['versionCode']}, expected {code}")
    apk_file = os.path.join(APK_DIR, built["outputFile"])
    tools = build_tools()
    check_signer(signer_of(run([os.path.join(tools, "apksigner"), "verify", "--print-certs", apk_file])), signer)
    badging = run([os.path.join(tools, "aapt2"), "dump", "badging", apk_file])
    if f"package: name='{PACKAGE}'" not in badging:
        raise Refused(f"the APK isn't {PACKAGE}")
    with open(apk_file, "rb") as f:
        apk = f.read()
    doc = release_doc(apk, code, built["versionName"])
    print(f"{doc['apk']}: {len(apk) / 1048576:.1f} MB, version {doc['versionName']} ({code}), signed by {signer}")
    if args.check:
        print("--check: nothing uploaded")
        return

    ssh(f"mkdir -p {remote}")
    name = shlex.quote(doc["apk"])
    ssh(f"cat > {remote}/{name}.part && mv {remote}/{name}.part {remote}/{name}", apk)
    ssh(f"cat > {remote}/app.json.part && mv {remote}/app.json.part {remote}/app.json",
        (json.dumps(doc, indent=2) + "\n").encode())
    ssh(f'cd {remote} && for f in xrnloop-*.apk; do [ "$f" = {name} ] || rm -f "$f"; done')

    # Without the login it must say 401: the route is there, and guarded.
    try:
        urllib.request.urlopen(server + UPDATE_PATH, timeout=20)
        status = 200
    except urllib.error.HTTPError as e:
        status = e.code
    if status != 401:
        raise Refused(f"uploaded, but {server}{UPDATE_PATH} answered {status} without the login, not 401: "
                      "is the server with the /update/ route deployed?")
    print(f"published {doc['versionName']} ({code}). The phone's Settings → Update finds it and installs it on a tap.")


if __name__ == "__main__":
    try:
        main()
    except Refused as e:
        sys.exit(f"Not released: {e}")
    except subprocess.CalledProcessError as e:
        said = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else e.stderr or ""
        sys.exit(f"Not released: {' '.join(map(str, e.cmd[:3]))} failed\n{said}".rstrip())
