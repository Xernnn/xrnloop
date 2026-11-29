"""deploy.sh against a made-up server: ssh, sv, curl, tailscale and sv-guard are stand-ins that run here.

    python3 -m unittest server/test_deploy.py

It moves a server still running as xrnloops-sync over to xrnloop-sync, is run again on top of
that, and refuses where moving would lose something, reading back what it wrote on the "phone".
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
    # runit's sv, with no runsv running: `status` fails as it does once one has exited, and a
    # service it is told about must be there.
    "sv": """#!/bin/sh
echo "sv $*" >> "$HOME/calls"
while [ "${1#-}" != "$1" ]; do
    if [ "$1" = -w ]; then shift; fi
    shift
done
command=$1
shift
[ "$command" = status ] && exit 1
for service; do
    case $service in
        /*) [ -d "$service" ] || exit 1 ;;
        *) [ -d "$SVDIR/$service" ] || exit 1 ;;
    esac
done
exit 0
""",
    # The port answers, and so does every Funnel path published to it; one taken off doesn't.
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
    "funnel status --json")
        echo '{"Web": {"host.example:443": {"Handlers": {'
        sed 's/^\\([^ ]*\\) \\(.*\\)$/  "\\1": {"Proxy": "\\2"},/' "$paths"
        echo '}}}}' ;;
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

# The home-server's sv-guard: says what it was asked, and fails as one that found the port taken
# when $HOME/port-taken is there.
GUARD = '#!/bin/sh\necho "sv-guard $*" >> "$HOME/calls"\n[ -e "$HOME/port-taken" ] && exit 1\nexit 0\n'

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
    # The names it had until 30 Nov 2026, which only the move still uses.
    old = property(lambda self: os.path.join(self.home, "xrnloops-sync"))
    old_config = property(lambda self: os.path.join(self.home, ".config", "xrnloops"))
    new = property(lambda self: os.path.join(self.home, "xrnloop-sync"))
    new_config = property(lambda self: os.path.join(self.home, ".config", "xrnloop"))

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

    def old_server(self):
        """A phone as xrnloops' deploy.sh left it: the service, its data, its web app, its rules, its
        log and its Funnel path."""
        write(os.path.join(self.old, "xrnloops-sync.py"), "# the old program\n", 0o755)
        write(os.path.join(self.old, "web", "index.html"), "the old page\n")
        write(os.path.join(self.old, "web", "dropped.js"), "a file the repo no longer has\n")
        write(os.path.join(self.old, "data", "users", "alex", "loop.sqlite"), HABITS)
        write(os.path.join(self.old, "data", "users", "alex", "loop.sqlite-wal"), "its last writes")
        write(os.path.join(self.old_config, "auto.json"), '{"user": "alex", "rules": []}', 0o600)
        write(os.path.join(self.services, "xrnloops-sync", "run"), "#!/bin/sh\nexec python xrnloops-sync.py\n", 0o755)
        write(os.path.join(self.services, "xrnloops-sync", "log", "run"), "#!/bin/sh\nexec svlogd .\n", 0o755)
        write(os.path.join(self.logs, "xrnloops-sync", "current"), "the old log\n")
        write(os.path.join(self.home, "funnel"), "/ http://127.0.0.1:5232\n/xrnloops http://127.0.0.1:5234\n")

    def assert_no_half_built_service(self):
        self.assertEqual([n for n in os.listdir(self.services) if n.startswith(".")], [])

    def assert_runs_the_new_program(self):
        service = os.path.join(self.services, "xrnloop-sync")
        run = read(os.path.join(service, "run"))
        self.assertTrue(run.startswith(f"#!{self.prefix}/bin/sh\n"))
        self.assertIn(f"\n{self.home}/.local/bin/sv-guard 5234 {self.home}/xrnloop-sync/xrnloop-sync.py || exit 1\n"
                      f"exec python {self.home}/xrnloop-sync/xrnloop-sync.py \\\n  --port 5234 "
                      f"--data {self.home}/xrnloop-sync/data --web {self.home}/xrnloop-sync/web \\\n"
                      f"  --users {self.home}/.config/xrn-sync/users 2>&1\n", run)
        self.assertEqual(read(os.path.join(service, "log", "run")),
                         f'#!{self.prefix}/bin/sh\nmkdir -p "{self.prefix}/var/log/sv/xrnloop-sync"\n'
                         f'exec svlogd -tt "{self.prefix}/var/log/sv/xrnloop-sync"\n')

    def test_the_old_service_moves_over_with_its_data_its_rules_and_its_path(self):
        self.old_server()
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(os.path.exists(self.old))
        alex = os.path.join(self.new, "data", "users", "alex")
        self.assertEqual(read(os.path.join(alex, "loop.sqlite")), HABITS)
        self.assertEqual(read(os.path.join(alex, "loop.sqlite-wal")), "its last writes")
        self.assertEqual(sorted(os.listdir(self.new)), ["data", "web", "xrnloop-sync.py"])
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.new, "data")).st_mode), 0o700)
        # The web app is this repo's, whole: nothing of the old one stays behind.
        repo_web = os.path.join(HERE, "..", "web")
        self.assertEqual(read(os.path.join(self.new, "web", "index.html")), read(os.path.join(repo_web, "index.html")))
        self.assertFalse(os.path.exists(os.path.join(self.new, "web", "dropped.js")))
        self.assertFalse(os.path.exists(os.path.join(self.new, "web", "test")))
        # The rules went with it, to where the server now looks for them.
        self.assertFalse(os.path.exists(self.old_config))
        self.assertEqual(read(os.path.join(self.new_config, "auto.json")), '{"user": "alex", "rules": []}')
        # The old service is gone from runit's sight and stopped before anything moved.
        self.assertEqual(sorted(os.listdir(self.services)), ["xrnloop-sync"])
        self.assert_runs_the_new_program()
        self.assert_no_half_built_service()
        calls = self.calls()
        down = calls.index("sv -v -w 15 down xrnloops-sync")
        retired = calls.index(f"sv exit {self.services}/.xrnloops-sync.old")
        guarded = calls.index(f"sv-guard 5234 {self.home}/xrnloops-sync/xrnloops-sync.py")
        self.assertLess(down, retired)
        self.assertLess(retired, guarded)
        self.assertLess(guarded, calls.index("tailscale funnel --bg --set-path /xrnloop http://127.0.0.1:5234"))
        self.assertEqual(read(os.path.join(self.logs, "xrnloop-sync", "current")), "the old log\n")
        self.assertFalse(os.path.exists(os.path.join(self.logs, "xrnloops-sync")))
        # Both paths, to the same port, and each answered through Funnel before it was done.
        self.assertEqual(sorted(self.funnel()),
                         ["/ http://127.0.0.1:5232", "/xrnloop http://127.0.0.1:5234", "/xrnloops http://127.0.0.1:5234"])
        self.assertNotIn("serve", " ".join(c for c in calls if c.startswith("tailscale")))
        for path in ("/xrnloop", "/xrnloops"):
            self.assertIn(f"curl -s -m 5 https://phone.example.ts.net{path}/health", calls)
        said = done.stdout.split("What it did:")[1]
        for line in ("stopped the xrnloops-sync service and removed it", f"moved {self.old} to {self.new}, data and all",
                     f"moved {self.old_config} to {self.new_config}", "installed the xrnloop-sync service",
                     "published /xrnloop", "kept /xrnloops on the same port", "/xrnloop/health answers through Funnel",
                     "/xrnloops/health answers through Funnel"):
            self.assertIn(line, said)

    def test_running_it_again_moves_nothing_and_keeps_the_data(self):
        self.old_server()
        self.assertEqual(self.deploy().returncode, 0)
        write(os.path.join(self.new, "data", "users", "alex", "loop.sqlite"), HABITS + ", ticked since")
        run = os.path.join(self.services, "xrnloop-sync", "run")
        write(run, "#!/bin/sh\nexec python an-old-run-script.py\n", 0o755)
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(read(os.path.join(self.new, "data", "users", "alex", "loop.sqlite")), HABITS + ", ticked since")
        self.assertEqual(read(os.path.join(self.new_config, "auto.json")), '{"user": "alex", "rules": []}')
        self.assertIn("sv restart xrnloop-sync", self.calls())
        self.assertFalse([c for c in self.calls() if "xrnloops-sync" in c])
        self.assert_runs_the_new_program()
        self.assert_no_half_built_service()
        self.assertIn("/xrnloops http://127.0.0.1:5234", self.funnel())
        self.assertIn("nothing to move", done.stdout)
        self.assertNotIn("data and all", done.stdout)

    def test_a_server_that_never_had_rules_gets_none(self):
        self.old_server()
        shutil.rmtree(self.old_config)
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(os.path.exists(self.new_config))
        self.assertFalse(os.path.exists(self.old_config))

    def test_the_old_path_taken_off_by_hand_stays_off_and_isnt_checked(self):
        self.old_server()
        self.assertEqual(self.deploy().returncode, 0)
        write(os.path.join(self.home, "funnel"), "/ http://127.0.0.1:5232\n/xrnloop http://127.0.0.1:5234\n")
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(self.funnel()), ["/ http://127.0.0.1:5232", "/xrnloop http://127.0.0.1:5234"])
        self.assertFalse([c for c in self.calls() if c.startswith("curl") and "/xrnloops/" in c])

    def test_a_path_that_doesnt_answer_through_funnel_fails_the_run(self):
        self.old_server()
        # Funnel stand-in that takes the path but sends it nowhere.
        tailscale = os.path.join(self.bin, "tailscale")
        write(tailscale, read(tailscale).replace('echo "$4 $5" >> "$paths.new"', 'echo "$4 http://127.0.0.1:1" >> "$paths.new"'))
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("/xrnloop/health does not answer through Funnel", done.stderr)
        # The move and the service are done all the same: running it again carries on.
        self.assertEqual(read(os.path.join(self.new, "data", "users", "alex", "loop.sqlite")), HABITS)

    def assert_nothing_changed(self):
        self.assertEqual(read(os.path.join(self.old, "data", "users", "alex", "loop.sqlite")), HABITS)
        self.assertEqual(read(os.path.join(self.old, "web", "index.html")), "the old page\n")
        self.assertTrue(os.path.isfile(os.path.join(self.old_config, "auto.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.services, "xrnloops-sync", "run")))
        self.assertFalse(os.path.exists(os.path.join(self.services, "xrnloop-sync")))
        self.assertEqual(self.funnel(), ["/ http://127.0.0.1:5232", "/xrnloops http://127.0.0.1:5234"])
        self.assertFalse([c for c in self.calls() if c.startswith(("sv ", "tailscale "))])

    def test_both_folders_there_changes_nothing(self):
        self.old_server()
        write(os.path.join(self.new, "data", "users", "alex", "loop.sqlite"), "another")
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("so nothing was changed", done.stderr)
        self.assert_nothing_changed()
        self.assertEqual(read(os.path.join(self.new, "data", "users", "alex", "loop.sqlite")), "another")

    def test_both_config_folders_there_changes_nothing(self):
        self.old_server()
        write(os.path.join(self.new_config, "auto.json"), "{}")
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("auto.json is in use", done.stderr)
        self.assert_nothing_changed()
        self.assertFalse(os.path.exists(self.new))
        self.assertEqual(read(os.path.join(self.new_config, "auto.json")), "{}")

    def test_no_data_anywhere_changes_nothing(self):
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("nor the old", done.stderr)
        self.assertEqual(os.listdir(self.services), [])
        self.assertFalse(os.path.exists(self.new))
        self.assertFalse([c for c in self.calls() if c.startswith(("sv ", "tailscale "))])

    def test_without_sv_guard_nothing_changes(self):
        self.old_server()
        os.remove(self.guard)
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("sv-guard is missing", done.stderr)
        self.assert_nothing_changed()
        self.assertFalse(os.path.exists(self.new))

    def test_failing_tests_change_nothing(self):
        for marker, said in (("tests-fail", "The server tests failed"), ("web-tests-fail", "The web app's tests failed")):
            with self.subTest(marker):
                self.old_server()
                write(os.path.join(self.home, marker), "")
                done = self.deploy()
                self.assertEqual(done.returncode, 1)
                self.assertIn(said, done.stderr)
                self.assert_nothing_changed()
                self.assertFalse(os.path.exists(self.new))
                os.remove(os.path.join(self.home, marker))

    def test_a_port_still_taken_leaves_the_data_where_it_was_until_run_again(self):
        self.old_server()
        write(os.path.join(self.home, "port-taken"), "")
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("the data was not moved", done.stderr)
        self.assertEqual(read(os.path.join(self.old, "data", "users", "alex", "loop.sqlite")), HABITS)
        self.assertTrue(os.path.isfile(os.path.join(self.old_config, "auto.json")))
        self.assertFalse(os.path.exists(self.new))
        self.assertFalse(os.path.exists(self.new_config))
        self.assertFalse(os.path.exists(os.path.join(self.services, "xrnloop-sync")))
        # Whatever held it has gone: the same command carries on from where it stopped.
        os.remove(os.path.join(self.home, "port-taken"))
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(read(os.path.join(self.new, "data", "users", "alex", "loop.sqlite")), HABITS)
        self.assertTrue(os.path.isfile(os.path.join(self.new_config, "auto.json")))
        self.assertFalse(os.path.exists(self.old))
        self.assertEqual(sorted(os.listdir(self.services)), ["xrnloop-sync"])


if __name__ == "__main__":
    unittest.main()
