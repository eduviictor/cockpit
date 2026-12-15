from cockpit.app.registry import SessionRegistry
from cockpit.core.models import ChatEntry


class GetConversation:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str) -> list[ChatEntry]:
        return self._registry.conversation(session_id)
