from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class SeeSession:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    def __call__(self, session_id: str) -> Session:
        return self._registry.see(session_id)
