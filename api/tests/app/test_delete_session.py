import asyncio

import pytest
from fakes import NOW, FakeAgent, InMemoryStore

from cockpit.app.delete_session import DeleteSession
from cockpit.app.registry import SessionRegistry
from cockpit.core.errors import LiveInTerminalError
from cockpit.core.models import Account, Origin, Session, SessionStatus


def saved(sid: str, claude: str | None) -> Session:
    return Session(
        id=sid,
        title=sid,
        cwd="/srv/project",
        account=Account.WORK,
        status=SessionStatus.PAUSED,
        claude_session_id=claude,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeCatalog:
    def __init__(self) -> None:
        self.forgotten: list[str] = []

    def scan(self) -> list[Session]:
        return []

    def forget(self, session: Session) -> None:
        self.forgotten.append(session.id)


@pytest.fixture
def catalog() -> FakeCatalog:
    return FakeCatalog()


@pytest.fixture
def registry() -> SessionRegistry:
    store = InMemoryStore([saved("a", "c1"), saved("never-ran", None)])
    return SessionRegistry(FakeAgent(), store, lambda: NOW)


@pytest.fixture
def sut(registry: SessionRegistry, catalog: FakeCatalog) -> DeleteSession:
    return DeleteSession(registry, catalog)


class TestDeleteSession:
    def test_should_remove_the_session_and_forget_its_history(
        self, sut: DeleteSession, registry: SessionRegistry, catalog: FakeCatalog
    ) -> None:
        asyncio.run(sut("a"))
        assert catalog.forgotten == ["a"]
        assert [s.id for s in registry.all()] == ["never-ran"]

    def test_should_skip_the_history_of_a_session_that_never_ran(
        self, sut: DeleteSession, catalog: FakeCatalog
    ) -> None:
        asyncio.run(sut("never-ran"))
        assert catalog.forgotten == []

    def test_should_keep_the_history_of_a_session_open_in_the_terminal(
        self, sut: DeleteSession, registry: SessionRegistry, catalog: FakeCatalog
    ) -> None:
        live = saved("t", "c9").model_copy(
            update={"origin": Origin.TERMINAL, "live_in_terminal": True}
        )
        registry.merge_terminal([live])
        with pytest.raises(LiveInTerminalError):
            asyncio.run(sut("t"))
        assert catalog.forgotten == []
