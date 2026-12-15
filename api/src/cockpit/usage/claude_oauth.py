import asyncio
import hashlib
import json
import logging
import platform
import subprocess
import time
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from cockpit.core.models import Account, PlanUsage, UsageWindow

logger = logging.getLogger(__name__)

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CACHE_SECONDS = 300
_TIMEOUT_SECONDS = 3

_SECURITY_TIMEOUT_SECONDS = 5


def keychain_service(config_dir: str | None) -> str:
    """Where Claude Code keeps the login on macOS: one Keychain item per config folder."""
    if config_dir is None:
        return "Claude Code-credentials"
    return f"Claude Code-credentials-{hashlib.sha256(config_dir.encode()).hexdigest()[:8]}"


type Fetch = Callable[[str], Mapping[str, Any]]
type Run = Callable[..., subprocess.CompletedProcess[str]]


def read_token(path: Path, now: float) -> str | None:
    try:
        raw = path.expanduser().read_bytes()
    except OSError:
        return None
    return _valid_token(raw, now)


def read_keychain_token(service: str, now: float, run: Run = subprocess.run) -> str | None:
    try:
        result = run(  # nosec B603
            ["/usr/bin/security", "find-generic-password", "-s", service, "-w"],
            capture_output=True,
            text=True,
            check=False,
            timeout=_SECURITY_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        # The Keychain is asking the owner for access; the panel just goes without the number.
        return None
    if result.returncode != 0:
        return None
    return _valid_token(result.stdout, now)


def _valid_token(raw: bytes | str, now: float) -> str | None:
    """Only a still-valid token is used: refreshing it would touch the refresh token,
    which belongs to Claude Code alone."""
    try:
        oauth = json.loads(raw).get("claudeAiOauth")
    except (ValueError, AttributeError):
        return None
    if not isinstance(oauth, dict):
        return None
    token, expires_at = oauth.get("accessToken"), oauth.get("expiresAt")
    if not isinstance(token, str) or not token:
        return None
    if isinstance(expires_at, int | float) and expires_at / 1000 <= now:
        return None
    return token


def fetch_usage(token: str) -> Mapping[str, Any]:
    # A fixed https URL, never one built from input.
    request = urllib.request.Request(  # nosec B310
        USAGE_URL,
        headers={"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20"},
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310  # nosec B310
        data = json.load(response)
    return data if isinstance(data, dict) else {}


def parse_usage(account: Account, data: Mapping[str, Any]) -> list[PlanUsage]:
    usage = []
    for window in UsageWindow:
        section = data.get(window.value)
        if not isinstance(section, dict):
            continue
        used = section.get("utilization")
        if not isinstance(used, int | float):
            continue
        usage.append(
            PlanUsage(
                account=account,
                window=window,
                used_pct=float(used),
                resets_at=_datetime(section.get("resets_at")),
            )
        )
    return usage


def _datetime(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


class ClaudeOAuthUsage:
    """Asks claude.ai at most once per CACHE_SECONDS per account; a failure keeps the last answer."""

    def __init__(
        self,
        fetch: Fetch = fetch_usage,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        credentials: Mapping[Account, Path] | None = None,
        keychain: Mapping[Account, str] | None = None,
        run: Run = subprocess.run,
    ) -> None:
        self._fetch = fetch
        self._clock = clock
        self._wall = wall
        self._credentials = credentials or {}
        self._keychain = keychain
        self._run = run
        self._cache: dict[Account, tuple[float, list[PlanUsage]]] = {}

    async def read(self, account: Account) -> list[PlanUsage]:
        cached = self._cache.get(account)
        if cached is not None and self._clock() - cached[0] < CACHE_SECONDS:
            return cached[1]
        usage = await self._ask(account, cached[1] if cached else [])
        self._cache[account] = (self._clock(), usage)
        return usage

    async def _ask(self, account: Account, last: list[PlanUsage]) -> list[PlanUsage]:
        token = await asyncio.to_thread(self._token, account)
        if token is None:
            return last
        try:
            data = await asyncio.to_thread(self._fetch, token)
        except Exception:
            # The panel only loses a number; never the token in the log.
            logger.warning("plan usage of %s unavailable", account.value, exc_info=True)
            return last
        return parse_usage(account, data)

    @classmethod
    def for_folders(cls, folders: Mapping[Account, str | None]) -> "ClaudeOAuthUsage":
        """Each account's login, by config folder (None is the CLI's own ~/.claude): a file on
        Linux, a Keychain item on macOS, which has no .credentials.json."""
        expanded = {a: str(Path(f).expanduser()) if f else None for a, f in folders.items()}
        if platform.system() == "Darwin":
            return cls(keychain={a: keychain_service(f) for a, f in expanded.items()})
        return cls(
            credentials={
                a: Path(f or "~/.claude").expanduser() / ".credentials.json"
                for a, f in expanded.items()
            }
        )

    def _token(self, account: Account) -> str | None:
        if self._keychain is not None:
            service = self._keychain.get(account)
            return read_keychain_token(service, self._wall(), self._run) if service else None
        path = self._credentials.get(account)
        return read_token(path, self._wall()) if path else None
