import asyncio

from cockpit.core.models import Account, PlanUsage
from cockpit.core.ports import UsageSource


class GetPlanUsage:
    def __init__(self, source: UsageSource) -> None:
        self._source = source

    async def __call__(self) -> list[PlanUsage]:
        personal, work = await asyncio.gather(
            self._source.read(Account.PERSONAL), self._source.read(Account.WORK)
        )
        return [*personal, *work]
