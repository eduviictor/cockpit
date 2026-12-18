import asyncio
import logging
import os
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import uvicorn

from cockpit.agents.claude_catalog import ClaudeTerminalCatalog
from cockpit.agents.claude_sdk import ACCOUNTS, CONFIG_DIRS, ClaudeSdkAgent
from cockpit.agents.host_transport import alive, kill
from cockpit.app.discover_sessions import DiscoverSessions
from cockpit.app.registry import SessionRegistry
from cockpit.push.web_push import WebPushNotifier, load_or_create_key, public_key
from cockpit.server.app import create_app
from cockpit.server.release import Releases, running_release
from cockpit.server.tailscale import TailscaleRemote
from cockpit.storage.attachments import FolderAttachments
from cockpit.storage.json_push import JsonPushSubscriptions
from cockpit.storage.json_store import JsonSessionStore, default_path
from cockpit.usage.claude_oauth import ClaudeOAuthUsage
from cockpit.workspace.git import GitWorkspace
from cockpit.workspace.shell import BashShell

HOST = "127.0.0.1"
PORT = 8787


def agents_dir_from_env() -> Path | None:
    folder = os.environ.get("COCKPIT_AGENTS_DIR")
    return Path(folder).expanduser() if folder else None


def now() -> datetime:
    return datetime.now(UTC)


def remote_from_env() -> TailscaleRemote | None:
    port = os.environ.get("COCKPIT_REMOTE_PORT")
    return TailscaleRemote(int(port)) if port else None


def update_from_env() -> Callable[[], None] | None:
    # Only the service (systemd sets INVOCATION_ID, the launchd agent COCKPIT_SERVICE) knows where
    # the deploy script is.
    script = os.environ.get("COCKPIT_DEPLOY")
    if not script:
        return None
    if "INVOCATION_ID" not in os.environ:
        return _launchd_update(script) if os.environ.get("COCKPIT_SERVICE") == "launchd" else None
    # Its own transient unit: the deploy restarts this process and must outlive it.
    command = [
        "/usr/bin/systemd-run",
        "--user",
        "--collect",
        "--quiet",
        "--setenv=PATH",
        "--setenv=COCKPIT_REPO",
        script,
    ]

    def deploy() -> None:
        subprocess.Popen(command)  # noqa: S603

    return deploy


def _launchd_update(script: str) -> Callable[[], None]:
    # A session of its own: the agent abandons its process group, so the restart spares the deploy.
    def deploy() -> None:
        subprocess.Popen([script], start_new_session=True)  # noqa: S603

    return deploy


def releases_from_env() -> Releases | None:
    running = running_release(Path.cwd())
    repo = os.environ.get("COCKPIT_REPO")
    if running is None or not repo:
        return None
    return Releases(live=Path.cwd().parent.parent.parent, repo=Path(repo), running=running)


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "cockpit"


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # Each session picks its own account; inherited values would leak into all of them.
    for name in ("CLAUDE_CONFIG_DIR", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        os.environ.pop(name, None)
    subscriptions = JsonPushSubscriptions(default_path().parent / "push.json")
    key = load_or_create_key(config_dir() / "vapid.pem")
    # The service runs the CLIs in the sessions host, so a restart here does not end them.
    host = Path(socket) if (socket := os.environ.get("COCKPIT_HOST_SOCKET")) else None
    found = asyncio.run(alive(host)) if host else set()
    attachments = FolderAttachments(default_path().parent / "anexos")
    registry = SessionRegistry(
        ClaudeSdkAgent(now, host=host, readable=[attachments.root]),
        JsonSessionStore(default_path()),
        now,
        notifier=WebPushNotifier(subscriptions, key),
        alive=found,
        shell=BashShell(),  # nosec B604 - a port named shell, not shell=True
        attachments=attachments,
    )
    # A CLI whose session will not be reattached (paused, gone) would run unseen until reboot.
    if host is not None:
        for stray in sorted(found - registry.reattaching):
            asyncio.run(kill(host, stray))
    catalog = ClaudeTerminalCatalog(now)
    discover = DiscoverSessions(registry, catalog)
    app = create_app(
        registry,
        discover,
        remote=remote_from_env(),
        update=update_from_env(),
        releases=releases_from_env(),
        push_key=public_key(key),
        subscriptions=subscriptions,
        usage=ClaudeOAuthUsage.for_folders({a: CONFIG_DIRS.get(a) for a in ACCOUNTS}),
        accounts=ACCOUNTS,
        workspace=GitWorkspace(),
        catalog=catalog,
        agents_dir=agents_dir_from_env(),
    )
    # Open event streams never end on their own; without a cap a deploy would hang.
    uvicorn.run(app, host=HOST, port=PORT, log_level="info", timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
