from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class ListSessions:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self) -> list[Session]:
        return self._registry.all()
