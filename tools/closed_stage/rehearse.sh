#!/bin/sh
# Rehearse with a new synthetic database and an empty private object root.
set -eu
cd "$(dirname "$0")/../.."
umask 077
if curl -sS --max-time 2 -o /dev/null http://127.0.0.1:5197/ 2>/dev/null; then
  echo "Port 5197 already in use. Stop the previous local stage before rehearsing." >&2; exit 1
fi
case "$(uname -s)" in
  Darwin) cache="$HOME/Library/Caches/ms-playwright" ;;
  *) cache="${XDG_CACHE_HOME:-$HOME/.cache}/ms-playwright" ;;
esac
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$cache}"
lab="$(mktemp -d /tmp/sc-stage.XXXXXXXX)"
HOME="$(cd "$lab" && pwd -P)"
export HOME
echo "Private rehearsal $HOME"
stage(){ .venv/bin/python tools/closed_stage/stage.py "$@"; }
cleanup(){
  if [ -n "${server:-}" ]; then kill "$server" 2>/dev/null || true; wait "$server" || true; fi
  stage stop
}
stage start >"$HOME/installation.log"
trap cleanup EXIT
stage migrations
stage check
if [ "${SC_CHAT_LOAD:-0}" = 1 ]; then .venv/bin/python tools/closed_stage/chat_load.py; fi
if [ "${SC_COHORT:-0}" = 1 ]; then .venv/bin/python tools/closed_stage/cohort.py; fi
if [ "${SC_LOCAL_SOURCE_LOAD:-0}" = 1 ]; then .venv/bin/python tools/closed_stage/local_source_load.py; fi
.venv/bin/python tools/closed_stage/stage.py serve >"$HOME/server.log" 2>&1 &
server=$!
curl --retry 8 --retry-connrefused --retry-delay 1 --silent --fail -o /dev/null http://127.0.0.1:5197/
kill -0 "$server"
node frontend/http-tests/closed-stage.mjs
