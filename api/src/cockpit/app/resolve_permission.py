from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class ResolvePermission:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(
        self,
        session_id: str,
        request_id: str,
        allow: bool,
        confirm_dangerous: bool = False,
        remember: bool = False,
    ) -> Session:
        return await self._registry.resolve(
            session_id, request_id, allow, confirm_dangerous, remember
        )
