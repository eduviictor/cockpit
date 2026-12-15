from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class RenameSession:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    def __call__(self, session_id: str, title: str) -> Session:
        return self._registry.rename(session_id, title)
