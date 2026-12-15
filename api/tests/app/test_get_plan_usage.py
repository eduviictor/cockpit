import asyncio

import pytest

from cockpit.app.get_plan_usage import GetPlanUsage
from cockpit.core.models import Account, PlanUsage, UsageWindow


class FakeUsage:
    async def read(self, account: Account) -> list[PlanUsage]:
        return [PlanUsage(account=account, window=UsageWindow.FIVE_HOUR, used_pct=10)]


class TestGetPlanUsage:
    @pytest.fixture
    def sut(self) -> GetPlanUsage:
        return GetPlanUsage(FakeUsage())

    def test_should_list_personal_then_work(self, sut: GetPlanUsage) -> None:
        assert [u.account for u in asyncio.run(sut())] == [Account.PERSONAL, Account.WORK]
