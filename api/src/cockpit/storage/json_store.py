import os
from pathlib import Path

from pydantic import TypeAdapter

from cockpit.core.models import Session
from cockpit.storage.atomic import write_atomic

_SESSIONS = TypeAdapter(list[Session])


def default_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "cockpit" / "sessions.json"


class JsonSessionStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> list[Session]:
        if not self._path.exists():
            return []
        return _SESSIONS.validate_json(self._path.read_bytes())

    def save(self, sessions: list[Session]) -> None:
        write_atomic(self._path, _SESSIONS.dump_json(sessions, indent=2))
