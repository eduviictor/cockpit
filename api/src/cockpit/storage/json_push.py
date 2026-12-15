from pathlib import Path

from pydantic import TypeAdapter

from cockpit.core.models import PushSubscription
from cockpit.storage.atomic import write_atomic

_SUBSCRIPTIONS = TypeAdapter(list[PushSubscription])


class JsonPushSubscriptions:
    """One entry per device endpoint: subscribing twice replaces, never duplicates."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def all(self) -> list[PushSubscription]:
        if not self._path.exists():
            return []
        return _SUBSCRIPTIONS.validate_json(self._path.read_bytes())

    def add(self, subscription: PushSubscription) -> None:
        rest = [s for s in self.all() if s.endpoint != subscription.endpoint]
        self._write([*rest, subscription])

    def remove(self, endpoint: str) -> None:
        self._write([s for s in self.all() if s.endpoint != endpoint])

    def _write(self, subscriptions: list[PushSubscription]) -> None:
        write_atomic(self._path, _SUBSCRIPTIONS.dump_json(subscriptions))
