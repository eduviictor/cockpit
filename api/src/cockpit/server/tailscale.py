import json
import logging
import os
import subprocess
from collections.abc import Callable
from typing import Any

from cockpit.server.app import Remote

logger = logging.getLogger(__name__)

# The CLI answers in milliseconds; a hung tailscaled must not hold a request forever.
_TIMEOUT_SECONDS = 5

# Absolute paths: the service runs with a minimal PATH. Linux first, then the macOS app's CLI.
_TAILSCALE = (
    "/usr/bin/tailscale",
    "/usr/local/bin/tailscale",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
)


def tailscale_binary(exists: Callable[[str], bool] = os.path.exists) -> str:
    return next((path for path in _TAILSCALE if exists(path)), _TAILSCALE[0])


def remote_from_status(status: dict[str, Any], port: int) -> Remote | None:
    # Stopped or logged out, `User` is null: there is no owner to trust yet.
    if status.get("BackendState") != "Running":
        return None
    me = status["Self"]
    host = me["DNSName"].removesuffix(".")
    login = status["User"][str(me["UserID"])]["LoginName"]
    return Remote(host=host, origin=f"https://{host}:{port}", login=login)


def read_remote(port: int) -> Remote | None:
    try:
        result = subprocess.run(  # noqa: S603
            [tailscale_binary(), "status", "--json"],
            capture_output=True,
            check=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        logger.warning("tailscale is not answering, remote access stays off for now")
        return None
    return remote_from_status(json.loads(result.stdout), port)


class TailscaleRemote:
    # Asked on the first request from outside, not at startup: on boot Tailscale may still be off.
    # Kept once found, as before: a login change on Tailscale still needs a restart.
    def __init__(self, port: int) -> None:
        self._port = port
        self._remote: Remote | None = None

    def __call__(self) -> Remote | None:
        if self._remote is None:
            self._remote = read_remote(self._port)
        return self._remote
