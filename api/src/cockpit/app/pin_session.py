from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class PinSession:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    def __call__(self, session_id: str, pinned: bool) -> Session:
        return self._registry.pin(session_id, pinned)
