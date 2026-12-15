#!/usr/bin/env bash
# Runs every minute (cockpit-watchdog.timer, or its launchd agent on macOS): if the cockpit stops
# answering, go back to the last release that passed a deploy, or at least restart it. Nobody has to
# come to the PC.
set -euo pipefail

live=${XDG_DATA_HOME:-$HOME/.local/share}/cockpit
here=$(dirname "$(readlink -f "$0")")
# Its own copy; until a deploy has made one (deploys before service.sh did not), the running release's.
if [ -f "$here/service.sh" ]; then
  # shellcheck source=scripts/service.sh
  source "$here/service.sh"
else
  # shellcheck source=scripts/service.sh
  source "$live/current/scripts/service.sh"
fi

# A deploy in progress checks its own release and rolls back on its own.
exec 9>"$live/deploy.lock"
lock_try || exit 0

# About a minute of failures before acting: a restart in progress is not an outage.
python3 "$here/health.py" "${COCKPIT_HEALTH_TRIES:-20}" && exit 0

good=$(readlink "$live/good" || true)
current=$(readlink "$live/current" || true)
if [ -n "$good" ] && [ "$good" != "$current" ]; then
  echo "cockpit not answering on $current, going back to $good" >&2
  swap_link "$good" "$live/current"
else
  echo "cockpit not answering on $current, restarting" >&2
fi
svc_restart api web
