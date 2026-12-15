#!/usr/bin/env bash
# Builds origin/main in its own folder, switches the service to it and rolls back if it does not answer.
# The running version is never touched until the new one is fully built.
set -euo pipefail

# shellcheck source=scripts/service.sh
source "$(dirname "$0")/service.sh"

repo=${COCKPIT_REPO:?set COCKPIT_REPO to the git checkout}
live=${XDG_DATA_HOME:-$HOME/.local/share}/cockpit
mkdir -p "$live/releases"

# Waits out the watchdog's check (seconds); a second tap is refused earlier by the API (409).
exec 9>"$live/deploy.lock"
if ! lock_wait 120; then
  echo "deploy lock still held after 120s" >&2
  exit 1
fi

# The app reads this to show "updating", "failed" or nothing.
state() { echo "$1 ${2:-}" > "$live/deploy-state"; }
state updating
trap 'state failed "${sha:-}"' ERR

# COCKPIT_REF exists to rehearse a deploy (or a rollback) with a local commit.
ref=${COCKPIT_REF:-origin/main}
git -C "$repo" fetch -q origin main
sha=$(git -C "$repo" rev-parse --short=12 "$ref")
release="$live/releases/$sha"

if [ ! -f "$release/.built" ]; then
  echo "building $sha"
  rm -rf "$release"
  mkdir -p "$release"
  git -C "$repo" archive "$sha" | tar -x -C "$release"
  (cd "$release/api" && env -u VIRTUAL_ENV uv sync --frozen --no-dev -q)
  (cd "$release/web" && npm ci --silent && npm run build --silent)
  touch "$release/.built"
fi

previous=$(readlink "$live/current" || true)

# Units come from the release too, so a deploy alone brings in a new one, and a rollback the old.
svc_install "$release"
svc_enable_host

# True once no cockpit session is mid-turn, asking, or running a shell or subagent (or the API is
# down, so none can be).
idle() {
  python3 - <<'PY'
import json, sys, urllib.request
try:
    sessions = json.load(urllib.request.urlopen("http://127.0.0.1:8787/api/sessions", timeout=5))
except OSError:
    sys.exit(0)
sys.exit(any(
    s["origin"] != "terminal" and (s["status"] == "running" or s.get("pending") or s.get("tasks"))
    for s in sessions
))
PY
}

# The host holds every session: it restarts only when its own code changed, and only between turns.
host_code="$release/api/src/cockpit/host/server.py"
if ! cmp -s "$host_code" "$live/bin/cockpit_host.py" || ! svc_active host; then
  waited=0
  until idle; do
    if [ "$waited" -ge 1800 ]; then
      echo "sessions still running after 30 min; the sessions host was not updated" >&2
      state failed "$sha"
      exit 1
    fi
    state updating  # rewritten so the app does not take a long wait for a stuck deploy
    sleep 10
    waited=$((waited + 10))
  done
  mkdir -p "$live/bin"
  cp "$host_code" "$live/bin/cockpit_host.py"
  # Stopped first: an API watching its sessions die would mark each one as crashed.
  svc_stop api
  svc_restart host
  # The API asks the host which sessions survived as it starts: the socket must be there.
  for _ in $(seq 50); do
    [ -S "$(host_socket)" ] && break
    sleep 0.2
  done
fi

switch_to() {
  svc_install "$1"
  swap_link "$1" "$live/current"
  svc_restart api web
}

switch_to "$release"
if ! python3 "$release/scripts/health.py" 45; then
  echo "version $sha did not answer, going back to $previous" >&2
  if [ -n "$previous" ] && [ "$previous" != "$release" ]; then
    switch_to "$previous"
  fi
  state failed "$sha"
  exit 1
fi
echo "running $sha"
state ok "$sha"
# The watchdog falls back to this one, and runs its own copy so a bad release cannot break it.
swap_link "$release" "$live/good"
mkdir -p "$live/bin"
# service.sh first: a watchdog that sources it must never land without it. Older releases have none.
[ ! -f "$release/scripts/service.sh" ] || cp "$release/scripts/service.sh" "$live/bin/"
cp "$release/scripts/watchdog.sh" "$release/scripts/health.py" "$live/bin/"

# Keep the three newest releases; the one running is always among them.
releases_by_age "$live/releases" | tail -n +4 |
  while read -r old; do
    [ "$old" = "$(readlink "$live/current")" ] || [ "$old" = "$(readlink "$live/good")" ] || rm -rf "$old"
  done
