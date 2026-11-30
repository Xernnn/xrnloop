"""deploy.sh against a made-up server: ssh, sv, curl, tailscale and sv-guard are stand-ins that run here.

    python3 -m unittest server/test_deploy.py

It updates a server it set up before, sets one up where only the data is, and refuses where
going on would lose something, reading back what it wrote on the "phone".
The server's and the web app's own tests, which deploy.sh runs first, are left to
test_xrnloop_sync.py and web/test: here they pass, or fail when a test says so.
"""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(HERE, "deploy.sh")
PYTHON3 = shutil.which("python3")

FAKES = {
    # ssh HOST SCRIPT: the script runs here, in the made-up home, as it would on the phone.
    "ssh": '#!/bin/sh\nshift\nexec sh -c "$*"\n',
    # runit's sv: a service it is told about must be there.
    "sv": """#!/bin/sh
echo "sv $*" >> "$HOME/calls"
while [ "${1#-}" != "$1" ]; do
    if [ "$1" = -w ]; then shift; fi
    shift
done
shift
for service; do
    case $service in
        /*) [ -d "$service" ] || exit 1 ;;
        *) [ -d "$SVDIR/$service" ] || exit 1 ;;
    esac
done
exit 0
""",
    # The port answers, and so does every Funnel path published to it.
    "curl": """#!/bin/sh
echo "curl $*" >> "$HOME/calls"
for url; do :; done
case $url in
    http://127.0.0.1:*) printf ok ;;
    https://phone.example.ts.net/*/health)
        path=${url#https://phone.example.ts.net}
        grep -q "^${path%/health} http://127.0.0.1:5234\\$" "$HOME/funnel" && printf ok ;;
esac
exit 0
""",
    # Funnel's paths, one "<path> <target>" a line in $HOME/funnel.
    "tailscale": """#!/bin/sh
echo "tailscale $*" >> "$HOME/calls"
paths=$HOME/funnel
touch "$paths"
case "$*" in
    "status --json") echo '{"Self": {"DNSName": "phone.example.ts.net."}}' ;;
    "funnel status") echo "Funnel on"; cat "$paths" ;;
    "funnel --bg --set-path "*)
        grep -v "^$4 " "$paths" > "$paths.new" || true
        echo "$4 $5" >> "$paths.new"
        mv "$paths.new" "$paths" ;;
    *) exit 1 ;;
esac
""",
    "python": '#!/bin/sh\nexec python3 "$@"\n',
    # The server tests deploy.sh runs first pass, unless the test has made them fail.
    "python3": f"""#!/bin/sh
if [ "$*" = "-m unittest server/test_xrnloop_sync.py" ]; then
    [ -e "$HOME/tests-fail" ] && exit 1
    exit 0
fi
exec {PYTHON3} "$@"
""",
    "node": '#!/bin/sh\n[ "$*" = "--test web/test" ] || exit 2\n[ -e "$HOME/web-tests-fail" ] && exit 1\nexit 0\n',
}

# The home-server's sv-guard, which only the run script calls: deploy.sh checks it is there.
GUARD = '#!/bin/sh\nexit 0\n'

HABITS = "the habits database"


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def read(path):
    with open(path) as f:
        return f.read()


@unittest.skipUnless(shutil.which("sh") and shutil.which("tar") and PYTHON3, "needs sh, tar and python3")
class Deploy(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="xrnloop-deploy-")
        self.home = os.path.join(self.root, "home")
        self.prefix = os.path.join(self.root, "usr")
        self.bin = os.path.join(self.root, "bin")
        self.services = os.path.join(self.prefix, "var", "service")
        self.logs = os.path.join(self.prefix, "var", "log", "sv")
        for d in (self.home, self.services, self.bin):
            os.makedirs(d)
        for name, body in FAKES.items():
            write(os.path.join(self.bin, name), body, stat.S_IRWXU)
        write(self.guard, GUARD, stat.S_IRWXU)

    def tearDown(self):
        shutil.rmtree(self.root)

    guard = property(lambda self: os.path.join(self.home, ".local", "bin", "sv-guard"))
    server = property(lambda self: os.path.join(self.home, "xrnloop-sync"))
    config = property(lambda self: os.path.join(self.home, ".config", "xrnloop"))
    habits = property(lambda self: os.path.join(self.server, "data", "users", "alex", "loop.sqlite"))

    def deploy(self):
        open(os.path.join(self.home, "calls"), "w").close()
        env = {**os.environ, "HOME": self.home, "PREFIX": self.prefix, "PATH": f"{self.bin}:{os.environ['PATH']}",
               "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run(["sh", DEPLOY, "phone"], env=env, capture_output=True, text=True, timeout=180)

    def calls(self):
        return read(os.path.join(self.home, "calls")).splitlines()

    def funnel(self):
        path = os.path.join(self.home, "funnel")
        return read(path).splitlines() if os.path.exists(path) else []

    def data_only(self):
        """A new server: the data restored, nothing else yet."""
        write(self.habits, HABITS)
        write(self.habits + "-wal", "its last writes")

    def a_server(self):
        """A phone as an earlier run left it: the service, its data, its web app, its rules, its log
        and its Funnel path."""
        self.data_only()
        write(os.path.join(self.server, "xrnloop-sync.py"), "# an earlier program\n", 0o755)
        write(os.path.join(self.server, "web", "index.html"), "the old page\n")
        write(os.path.join(self.server, "web", "dropped.js"), "a file the repo no longer has\n")
        write(os.path.join(self.config, "auto.json"), '{"user": "alex", "rules": []}', 0o600)
        write(os.path.join(self.services, "xrnloop-sync", "run"), "#!/bin/sh\nexec python an-old-run-script.py\n", 0o755)
        write(os.path.join(self.services, "xrnloop-sync", "log", "run"), "#!/bin/sh\nexec svlogd .\n", 0o755)
        write(os.path.join(self.logs, "xrnloop-sync", "current"), "the log\n")
        write(os.path.join(self.home, "funnel"), "/ http://127.0.0.1:5232\n/xrnloop http://127.0.0.1:5234\n")

    def assert_no_half_built_service(self):
        self.assertEqual([n for n in os.listdir(self.services) if n.startswith(".")], [])

    def assert_runs_this_program(self):
        service = os.path.join(self.services, "xrnloop-sync")
        run = read(os.path.join(service, "run"))
        self.assertTrue(run.startswith(f"#!{self.prefix}/bin/sh\n"))
        self.assertIn(f"\n{self.home}/.local/bin/sv-guard 5234 {self.home}/xrnloop-sync/xrnloop-sync.py || exit 1\n"
                      f"exec python {self.home}/xrnloop-sync/xrnloop-sync.py \\\n  --port 5234 "
                      f"--data {self.home}/xrnloop-sync/data --web {self.home}/xrnloop-sync/web \\\n"
                      f"  --users {self.home}/.config/xrn-sync/users 2>&1\n", run)

    def assert_this_web_app(self):
        """The web app is this repo's, whole: nothing of the one before stays behind."""
        repo_web = os.path.join(HERE, "..", "web")
        self.assertEqual(read(os.path.join(self.server, "web", "index.html")), read(os.path.join(repo_web, "index.html")))
        self.assertFalse(os.path.exists(os.path.join(self.server, "web", "dropped.js")))
        self.assertFalse(os.path.exists(os.path.join(self.server, "web", "test")))
        self.assertEqual(sorted(os.listdir(self.server)), ["data", "web", "xrnloop-sync.py"])

    def test_an_update_replaces_the_program_and_the_web_app_and_keeps_the_data(self):
        self.a_server()
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(read(self.habits), HABITS)
        self.assertEqual(read(self.habits + "-wal"), "its last writes")
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.server, "data")).st_mode), 0o700)
        self.assert_this_web_app()
        self.assertEqual(read(os.path.join(self.config, "auto.json")), '{"user": "alex", "rules": []}')
        self.assertEqual(read(os.path.join(self.logs, "xrnloop-sync", "current")), "the log\n")
        # The run script is written again, and the service restarted on it.
        self.assert_runs_this_program()
        self.assert_no_half_built_service()
        calls = self.calls()
        self.assertLess(calls.index("sv restart xrnloop-sync"),
                        calls.index("tailscale funnel --bg --set-path /xrnloop http://127.0.0.1:5234"))
        # Its path, answered through Funnel before it was done.
        self.assertEqual(sorted(self.funnel()), ["/ http://127.0.0.1:5232", "/xrnloop http://127.0.0.1:5234"])
        self.assertNotIn("serve", " ".join(c for c in calls if c.startswith("tailscale")))
        self.assertIn("curl -s -m 5 https://phone.example.ts.net/xrnloop/health", calls)
        said = done.stdout.split("What it did:")[1]
        for line in ("restarted xrnloop-sync with this program", "published /xrnloop",
                     "/xrnloop/health answers through Funnel"):
            self.assertIn(line, said)

    def test_running_it_again_keeps_the_data(self):
        self.a_server()
        self.assertEqual(self.deploy().returncode, 0)
        write(self.habits, HABITS + ", ticked since")
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(read(self.habits), HABITS + ", ticked since")
        self.assertIn("sv restart xrnloop-sync", self.calls())
        self.assert_runs_this_program()
        self.assert_no_half_built_service()

    def test_a_new_server_gets_the_service(self):
        self.data_only()
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(read(self.habits), HABITS)
        self.assert_this_web_app()
        self.assertEqual(os.listdir(self.services), ["xrnloop-sync"])
        self.assert_runs_this_program()
        self.assertEqual(read(os.path.join(self.services, "xrnloop-sync", "log", "run")),
                         f'#!{self.prefix}/bin/sh\nmkdir -p "{self.prefix}/var/log/sv/xrnloop-sync"\n'
                         f'exec svlogd -tt "{self.prefix}/var/log/sv/xrnloop-sync"\n')
        self.assert_no_half_built_service()
        self.assertNotIn("sv restart xrnloop-sync", self.calls())
        self.assertIn("/xrnloop http://127.0.0.1:5234", self.funnel())
        self.assertIn("installed the xrnloop-sync service, on port 5234", done.stdout)

    def test_a_path_that_doesnt_answer_through_funnel_fails_the_run(self):
        self.a_server()
        # Funnel stand-in that takes the path but sends it nowhere.
        tailscale = os.path.join(self.bin, "tailscale")
        write(tailscale, read(tailscale).replace('echo "$4 $5" >> "$paths.new"', 'echo "$4 http://127.0.0.1:1" >> "$paths.new"'))
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("/xrnloop/health does not answer through Funnel", done.stderr)
        # The update is done all the same: running it again carries on.
        self.assertEqual(read(self.habits), HABITS)
        self.assert_runs_this_program()

    def assert_nothing_changed(self):
        self.assertEqual(read(self.habits), HABITS)
        self.assertEqual(read(os.path.join(self.server, "web", "index.html")), "the old page\n")
        self.assertEqual(read(os.path.join(self.server, "xrnloop-sync.py")), "# an earlier program\n")
        self.assertIn("an-old-run-script.py", read(os.path.join(self.services, "xrnloop-sync", "run")))
        self.assertEqual(self.funnel(), ["/ http://127.0.0.1:5232", "/xrnloop http://127.0.0.1:5234"])
        self.assertFalse([c for c in self.calls() if c.startswith(("sv ", "tailscale "))])

    def test_no_data_changes_nothing(self):
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("xrnloop-sync/data on this host, so nothing was changed", done.stderr)
        self.assertEqual(os.listdir(self.services), [])
        self.assertFalse(os.path.exists(self.server))
        self.assertFalse([c for c in self.calls() if c.startswith(("sv ", "tailscale "))])

    def test_without_sv_guard_nothing_changes(self):
        self.a_server()
        os.remove(self.guard)
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("sv-guard is missing", done.stderr)
        self.assert_nothing_changed()

    def test_failing_tests_change_nothing(self):
        for marker, said in (("tests-fail", "The server tests failed"), ("web-tests-fail", "The web app's tests failed")):
            with self.subTest(marker):
                self.a_server()
                write(os.path.join(self.home, marker), "")
                done = self.deploy()
                self.assertEqual(done.returncode, 1)
                self.assertIn(said, done.stderr)
                self.assert_nothing_changed()
                os.remove(os.path.join(self.home, marker))


if __name__ == "__main__":
    unittest.main()
