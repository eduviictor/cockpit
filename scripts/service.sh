# Service manager glue for deploy.sh and watchdog.sh: systemd user units on Linux, launchd agents on
# macOS. Sourced, never run. On Linux every function runs exactly the command the scripts ran before.
# Names (host, api, web, watchdog) map to cockpit-<name> units or com.eduviictor.cockpit-<name> agents.
# Stays bash 3.2 compatible: that is the bash macOS ships.

COCKPIT_OS=${COCKPIT_OS:-$(uname -s)}

_agent() { echo "com.eduviictor.cockpit-$1"; }
_domain() { echo "gui/$(id -u)"; }
_plist() { echo "$HOME/Library/LaunchAgents/$(_agent "$1").plist"; }

# flock(1) is Linux only. flock(2) on the inherited fd 9 holds the lock for the calling shell too,
# because the lock belongs to the open file, which the shell keeps open.
_flock_fd9() {
  python3 -c '
import fcntl, sys, time
deadline = time.monotonic() + float(sys.argv[1])
while True:
    try:
        fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
    except BlockingIOError:
        if time.monotonic() >= deadline:
            sys.exit(1)
        time.sleep(0.5)
' "$1"
}

# Writes the release's units (or agents) with this machine's paths. $repo and $live come from the caller.
svc_install() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    local agents="$HOME/Library/LaunchAgents" plist account
    # Deploys and rollbacks run without the installing shell: the installed agent keeps the choice.
    account=${COCKPIT_DEFAULT_ACCOUNT:-$(plutil -extract EnvironmentVariables.COCKPIT_DEFAULT_ACCOUNT raw \
      "$(_plist api)" 2>/dev/null || echo personal)}
    # Anything else crash-loops the API; failing here stops the deploy before it switches.
    case $account in
      work | personal) ;;
      *)
        echo "COCKPIT_DEFAULT_ACCOUNT must be work or personal, got: $account" >&2
        return 1
        ;;
    esac
    mkdir -p "$agents" "$HOME/Library/Logs/cockpit"
    for plist in "$1"/deploy/launchd/*.plist; do
      [ -e "$plist" ] || continue
      sed -e "s|@ROOT@|$repo|g" -e "s|@LIVE@|$live|g" -e "s|@PATH@|$PATH|g" -e "s|@HOME@|$HOME|g" \
        -e "s|@DEFAULT_ACCOUNT@|$account|g" "$plist" > "$agents/$(basename "$plist")"
    done
    # launchd reads an agent when it is bootstrapped: svc_restart picks the new one up.
    return 0
  fi
  local units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user unit
  mkdir -p "$units"
  for unit in "$1"/deploy/*.service "$1"/deploy/*.timer; do
    sed -e "s|@ROOT@|$repo|g" -e "s|@LIVE@|$live|g" -e "s|@PATH@|$PATH|g" "$unit" > "$units/$(basename "$unit")"
  done
  systemctl --user daemon-reload
}

# Starts with the login session. A launchd agent in ~/Library/LaunchAgents already does.
svc_enable_host() {
  [ "$COCKPIT_OS" = Darwin ] && return 0
  systemctl --user enable -q cockpit-host
}

svc_active() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    launchctl print "$(_domain)/$(_agent "$1")" 2>/dev/null | grep -q "state = running"
    return
  fi
  systemctl --user is-active -q "cockpit-$1"
}

svc_stop() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    launchctl bootout "$(_domain)/$(_agent "$1")" 2>/dev/null || true
    return 0
  fi
  systemctl --user stop "cockpit-$1"
}

svc_restart() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    local name tries
    for name in "$@"; do
      launchctl bootout "$(_domain)/$(_agent "$name")" 2>/dev/null || true
      # Right after a bootout launchd may still be tearing the job down and refuse it for a moment.
      tries=0
      until launchctl bootstrap "$(_domain)" "$(_plist "$name")"; do
        tries=$((tries + 1))
        [ "$tries" -lt 20 ] || return 1
        sleep 0.5
      done
    done
    return 0
  fi
  local units=() name
  for name in "$@"; do units+=("cockpit-$name"); done
  systemctl --user restart "${units[@]}"
}

lock_wait() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    _flock_fd9 "$1"
    return
  fi
  flock -w "$1" 9
}

lock_try() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    _flock_fd9 0
    return
  fi
  flock -n 9
}

# Points the symlink $2 at $1 in one rename, never leaving it missing.
swap_link() {
  ln -sfn "$1" "$2.tmp"
  if [ "$COCKPIT_OS" = Darwin ]; then
    mv -fh "$2.tmp" "$2"
    return
  fi
  mv -Tf "$2.tmp" "$2"
}

host_socket() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    echo "${XDG_DATA_HOME:-$HOME/.local/share}/cockpit/host.sock"
    return
  fi
  echo "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/cockpit-host.sock"
}

# Release folders, newest first.
releases_by_age() {
  if [ "$COCKPIT_OS" = Darwin ]; then
    find "$1" -mindepth 1 -maxdepth 1 -type d -exec stat -f '%m %N' {} + | sort -rn | cut -d' ' -f2-
    return
  fi
  find "$1" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -rn | cut -d' ' -f2-
}
