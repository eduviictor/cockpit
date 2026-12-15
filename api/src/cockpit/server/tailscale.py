import json
import os
import subprocess
from collections.abc import Callable
from typing import Any

from cockpit.server.app import Remote

# Absolute paths: the service runs with a minimal PATH. Linux first, then the macOS app's CLI.
_TAILSCALE = (
    "/usr/bin/tailscale",
    "/usr/local/bin/tailscale",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
)


def tailscale_binary(exists: Callable[[str], bool] = os.path.exists) -> str:
    return next((path for path in _TAILSCALE if exists(path)), _TAILSCALE[0])


def remote_from_status(status: dict[str, Any], port: int) -> Remote:
    me = status["Self"]
    host = me["DNSName"].removesuffix(".")
    login = status["User"][str(me["UserID"])]["LoginName"]
    return Remote(host=host, origin=f"https://{host}:{port}", login=login)


def read_remote(port: int) -> Remote:
    result = subprocess.run(  # noqa: S603
        [tailscale_binary(), "status", "--json"], capture_output=True, check=True, text=True
    )
    return remote_from_status(json.loads(result.stdout), port)
