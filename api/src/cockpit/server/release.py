import logging
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

logger = logging.getLogger(__name__)

SHA_LENGTH = 12
# A deploy that never wrote its end was killed; past this it no longer counts as running.
STALE_SECONDS = 15 * 60


class Version(BaseModel):
    running: str
    latest: str | None
    updating: bool
    last_failed: bool


class Releases:
    """What the deploy script left on disk, plus main on GitHub (asked at most once per ttl)."""

    def __init__(
        self,
        live: Path,
        repo: Path,
        running: str,
        clock: Callable[[], float] = time.time,
        ttl: float = 60,
    ) -> None:
        self._live = live
        self._repo = repo
        self._running = running
        self._clock = clock
        self._ttl = ttl
        self._latest: str | None = None
        self._asked_at: float | None = None

    def version(self) -> Version:
        state = self._state()
        return Version(
            running=self._running,
            latest=self._main(),
            updating=state == "updating",
            last_failed=state == "failed",
        )

    def _state(self) -> str | None:
        path = self._live / "deploy-state"
        if not path.exists():
            return None
        state = path.read_text().partition(" ")[0].strip()
        if state == "updating" and self._clock() - path.stat().st_mtime > STALE_SECONDS:
            return None
        return state

    def _main(self) -> str | None:
        now = self._clock()
        if self._asked_at is not None and now - self._asked_at < self._ttl:
            return self._latest
        self._asked_at = now
        try:
            result = subprocess.run(  # noqa: S603
                ["/usr/bin/git", "-C", str(self._repo), "ls-remote", "origin", "refs/heads/main"],
                capture_output=True,
                check=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError):
            logger.warning("could not ask GitHub for main", exc_info=True)
            return self._latest
        self._latest = result.stdout[:SHA_LENGTH] or None
        return self._latest


def running_release(cwd: Path) -> str | None:
    """The deployed release a service runs from: .../releases/<sha>/api."""
    release = cwd.parent
    return release.name if release.parent.name == "releases" else None
