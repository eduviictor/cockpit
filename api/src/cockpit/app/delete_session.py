from cockpit.app.registry import SessionRegistry
from cockpit.core.ports import SessionCatalog


class DeleteSession:
    def __init__(self, registry: SessionRegistry, catalog: SessionCatalog) -> None:
        self._registry = registry
        self._catalog = catalog

    async def __call__(self, session_id: str) -> None:
        session = await self._registry.remove(session_id)
        # Its CLI history too, or the next scan would bring it back as a terminal session.
        if session.claude_session_id:
            self._catalog.forget(session)
