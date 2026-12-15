from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session
from cockpit.core.ports import SessionCatalog


class DiscoverSessions:
    def __init__(self, registry: SessionRegistry, catalog: SessionCatalog) -> None:
        self._registry = registry
        self._catalog = catalog

    async def __call__(self) -> list[Session]:
        # shortcut: scans on the event loop (~0.1 s); the SDK reads the account from os.environ,
        # so a thread would race the history reads. Move off-loop if the scan grows.
        return self._registry.merge_terminal(self._catalog.scan())
