from cockpit.app.registry import SessionRegistry
from cockpit.core.models import PermissionMode, Session


class ChangePermissionMode:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, mode: PermissionMode) -> Session:
        return await self._registry.change_mode(session_id, mode)
