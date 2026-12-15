from collections.abc import Sequence

from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Image, Session, Upload


class SendMessage:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(
        self,
        session_id: str,
        text: str,
        images: Sequence[Image] = (),
        now: bool = False,
        files: Sequence[Upload] = (),
    ) -> Session:
        return await self._registry.send(session_id, text, images, now, files)
