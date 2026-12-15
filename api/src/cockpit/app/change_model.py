from cockpit.app.registry import SessionRegistry
from cockpit.core.models import ModelChoice, Session


class ChangeModel:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, model: ModelChoice | None) -> Session:
        return await self._registry.change_model(session_id, model)
