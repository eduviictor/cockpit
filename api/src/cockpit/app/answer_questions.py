from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Session


class AnswerQuestions:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    async def __call__(self, session_id: str, request_id: str, answers: dict[str, str]) -> Session:
        return await self._registry.answer(session_id, request_id, answers)
