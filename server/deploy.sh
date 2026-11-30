#!/bin/sh
# Updates xrnloop-sync and its web app on the home server, reached over ssh (Termux with runit and
# Tailscale Funnel). It tests the server and the web app, replaces the program and the web folder
# together, writes the service's run script, restarts it, waits for it to answer, and publishes
# /xrnloop. The data is left alone. Safe to run again.
#
#     server/deploy.sh [ssh-host]      (default: homeserver)
#
# Port 5234, Funnel path /xrnloop, data in ~/xrnloop-sync/data, login from the shared
# ~/.config/xrn-sync/users, auto-tick rules in ~/.config/xrnloop/auto.json.
#
# The web folder goes with the program on purpose. Copying only the program left the pages of
# 6 Nov 2026 on the server while three later fixes to them sat in the repo (found 11 Nov 2026).
set -eu

HOST=${1:-homeserver}
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
PORT=5234

echo "Testing the server code first..."
# test_deploy.py runs this script itself, so it isn't one of them.
if ! (cd "$REPO" && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest server/test_xrnloop_sync.py >/dev/null 2>&1); then
    echo "The server tests failed, so nothing was changed. Run them for details:" >&2
    echo "    python3 -m unittest server/test_xrnloop_sync.py" >&2
    exit 1
fi
if ! (cd "$REPO" && node --test web/test >/dev/null 2>&1); then
    echo "The web app's tests failed, so nothing was changed. Run them for details:" >&2
    echo "    node --test web/test" >&2
    exit 1
fi

# What it did, said again at the end.
did=""
# Shows the phone's lines as they come back and keeps them for the end.
report() {
    if [ -n "$1" ]; then
        printf '%s\n' "$1" | sed 's/^/  /'
        did="$did$1
"
    fi
}

echo "Checking $HOST..."
ssh "$HOST" '
    set -e
    GUARD=$HOME/.local/bin/sv-guard
    if [ ! -x "$GUARD" ]; then
        echo "$GUARD is missing, and the run script calls it before it starts the program, so nothing" >&2
        echo "was changed. Put it there with phone/install-sv-guard from the home-server repo, then run this again." >&2
        exit 1
    fi
    if [ ! -d "$HOME/xrnloop-sync/data" ]; then
        echo "No $HOME/xrnloop-sync/data on this host, so nothing was changed. On a new server, restore" >&2
        echo "the data first (home-server README) or make the folder, then run this again." >&2
        exit 1
    fi
'

echo "Copying it to $HOST..."
tar czf - --exclude=web/test -C "$HERE" xrnloop-sync.py -C "$REPO" web | ssh "$HOST" '
    set -e
    chmod 700 ~/xrnloop-sync ~/xrnloop-sync/data
    cd ~/xrnloop-sync
    # Unpacked beside the live files and moved in whole, so a copy cut short changes nothing
    # and a file the repo dropped does not stay behind.
    rm -rf .incoming
    mkdir .incoming
    tar xzf - -C .incoming
    test -s .incoming/xrnloop-sync.py
    test -s .incoming/web/index.html
    rm -rf web.old
    if [ -d web ]; then mv web web.old; fi
    mv .incoming/web web
    mv .incoming/xrnloop-sync.py xrnloop-sync.py
    chmod 755 xrnloop-sync.py
    rm -rf .incoming web.old
'

echo "Setting up the service..."
if ! set_up=$(ssh "$HOST" '
    set -e
    S=$PREFIX/var/service
    export SVDIR=$S
    # Written each time, so the service always runs as this script says.
    run() {
        cat <<EOS
#!$PREFIX/bin/sh
# xrnloop sync: the habits and their web app (see ~/xrnloop-sync and the home-server README).
# Login is ~/.config/xrn-sync/users, shared with the other xrn sync services.
$HOME/.local/bin/sv-guard '"$PORT"' $HOME/xrnloop-sync/xrnloop-sync.py || exit 1
exec python $HOME/xrnloop-sync/xrnloop-sync.py \\
  --port '"$PORT"' --data $HOME/xrnloop-sync/data --web $HOME/xrnloop-sync/web \\
  --users $HOME/.config/xrn-sync/users 2>&1
EOS
    }
    if [ -d "$S/xrnloop-sync" ]; then
        run > "$S/xrnloop-sync/run.new"
        chmod 755 "$S/xrnloop-sync/run.new"
        mv "$S/xrnloop-sync/run.new" "$S/xrnloop-sync/run"
        sv restart xrnloop-sync >/dev/null
        echo "restarted xrnloop-sync with this program"
        exit 0
    fi
    # Built under a dot name, which runit ignores, so it never starts half written.
    T=$S/.xrnloop-sync.new
    rm -rf "$T"
    mkdir -p "$T/log"
    run > "$T/run"
    # Written out, not copied from a sibling service: a fresh phone has none to copy.
    printf "#!%s/bin/sh\nmkdir -p \"%s/var/log/sv/xrnloop-sync\"\nexec svlogd -tt \"%s/var/log/sv/xrnloop-sync\"\n" \
        "$PREFIX" "$PREFIX" "$PREFIX" > "$T/log/run"
    chmod 755 "$T/run" "$T/log/run"
    chmod 700 "$T" "$T/log"
    mv "$T" "$S/xrnloop-sync"
    echo "installed the xrnloop-sync service, on port '"$PORT"'"
'); then
    report "$set_up"
    echo "The service could not be set up; the program and the web app are in place." >&2
    exit 1
fi
report "$set_up"

echo "Waiting for it to answer..."
tries=0
until [ "$(ssh "$HOST" "curl -s -m 3 http://127.0.0.1:$PORT/health" || true)" = ok ]; do
    tries=$((tries + 1))
    if [ "$tries" -ge 8 ]; then
        echo "It did not start. Its log:" >&2
        ssh "$HOST" 'tail -20 $PREFIX/var/log/sv/xrnloop-sync/current' >&2 || true
        exit 1
    fi
    sleep 2
done
report "it answers on 127.0.0.1:$PORT/health"

# `funnel`, never `serve`: serve rewrites the port as tailnet-only and takes the calendar offline.
echo "Publishing /xrnloop..."
if ! published=$(ssh "$HOST" '
    set -e
    tailscale funnel --bg --set-path /xrnloop http://127.0.0.1:'"$PORT"' >/dev/null
    echo "published /xrnloop, to port '"$PORT"'"
'); then
    report "$published"
    echo "Funnel could not be set; the service runs and answers on port $PORT." >&2
    exit 1
fi
report "$published"
ssh "$HOST" 'tailscale funnel status'

# The published path, the way the phone and the browsers reach it.
if ! name=$(ssh "$HOST" 'tailscale status --json' |
        python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))') || [ -z "$name" ]; then
    echo "Could not read this server's Funnel name from tailscale status, so /xrnloop was not checked." >&2
    exit 1
fi
echo "Waiting for /xrnloop through Funnel..."
tries=0
until [ "$(curl -s -m 5 "https://$name/xrnloop/health" || true)" = ok ]; do
    tries=$((tries + 1))
    if [ "$tries" -ge 8 ]; then
        echo "/xrnloop/health does not answer through Funnel, though the service answers on port $PORT." >&2
        echo "Check the paths above (tailscale funnel status on the phone)." >&2
        exit 1
    fi
    sleep 2
done
report "/xrnloop/health answers through Funnel"

echo
echo "Done. What it did:"
printf '%s' "$did" | sed 's/^/  - /'
