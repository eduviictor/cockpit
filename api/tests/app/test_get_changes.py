import asyncio
from datetime import UTC, datetime

import pytest
from fakes import FakeAgent, FakeWorkspace, InMemoryStore

from cockpit.app.get_changes import GetChanges
from cockpit.app.registry import SessionRegistry
from cockpit.core.models import Account, Session, SessionStatus

AT = datetime(2026, 12, 6, tzinfo=UTC)


class TestGetChanges:
    @pytest.fixture
    def workspace(self) -> FakeWorkspace:
        return FakeWorkspace()

    @pytest.fixture
    def sut(self, workspace: FakeWorkspace) -> GetChanges:
        session = Session(
            id="a",
            title="a",
            cwd="/srv/repo",
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            created_at=AT,
            updated_at=AT,
        )
        registry = SessionRegistry(FakeAgent(), InMemoryStore([session]), lambda: AT)
        return GetChanges(registry, workspace)

    def test_should_look_at_the_session_folder(
        self, sut: GetChanges, workspace: FakeWorkspace
    ) -> None:
        assert asyncio.run(sut("a")).branch == "main"
        assert workspace.asked == ["/srv/repo"]
