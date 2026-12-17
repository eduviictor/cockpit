import asyncio
from collections.abc import Coroutine
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fakes import NOW, FakeAgent, InMemoryStore, next_event
from fastapi.testclient import TestClient

from cockpit.app.create_session import CreateSession
from cockpit.app.discover_sessions import DiscoverSessions
from cockpit.app.get_conversation import GetConversation
from cockpit.app.registry import SessionRegistry
from cockpit.app.resume_session import ResumeSession
from cockpit.core.errors import LiveInTerminalError
from cockpit.core.models import Account, ChatEntry, EntryKind, Origin, Session, SessionStatus
from cockpit.server.app import create_app


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def terminal(sid: str, live: bool = False, minutes: int = 0, title: str = "Do terminal") -> Session:
    at = NOW - timedelta(minutes=minutes)
    return Session(
        id=sid,
        title=title,
        cwd="/srv/project",
        account=Account.WORK,
        status=SessionStatus.PAUSED,
        claude_session_id=sid,
        created_at=at,
        updated_at=at,
        origin=Origin.TERMINAL,
        live_in_terminal=live,
    )


class FakeCatalog:
    def __init__(self, sessions: list[Session] | None = None) -> None:
        self.sessions = sessions or []

    def scan(self) -> list[Session]:
        return [s.model_copy(deep=True) for s in self.sessions]

    def forget(self, session: Session) -> None:
        self.sessions = [s for s in self.sessions if s.id != session.id]


@pytest.fixture
def catalog() -> FakeCatalog:
    return FakeCatalog([terminal("t1"), terminal("t2", live=True, minutes=1)])


@pytest.fixture
def sut(registry: SessionRegistry, catalog: FakeCatalog) -> DiscoverSessions:
    return DiscoverSessions(registry, catalog)


class TestDiscoverSessions:
    def test_should_list_terminal_sessions_as_paused(
        self, sut: DiscoverSessions, registry: SessionRegistry
    ) -> None:
        found = run(sut())

        assert [s.id for s in found] == ["t1", "t2"]
        listed = {s.id: s for s in registry.all()}
        assert listed["t1"].status is SessionStatus.PAUSED
        assert listed["t1"].origin is Origin.TERMINAL
        assert listed["t2"].live_in_terminal is True

    def test_should_not_duplicate_a_cockpit_session(
        self, sut: DiscoverSessions, registry: SessionRegistry, catalog: FakeCatalog, tmp_path: Path
    ) -> None:
        async def scenario() -> list[Session]:
            session = await CreateSession(registry)(str(tmp_path), Account.WORK, "Oi")
            await registry.on_turn_end(session.id, "t1", "ok")
            return await sut()

        assert [s.id for s in run(scenario())] == ["t2"]

    def test_should_publish_only_new_or_changed_sessions(
        self, sut: DiscoverSessions, registry: SessionRegistry, catalog: FakeCatalog
    ) -> None:
        async def scenario() -> list[list[str]]:
            queue = registry.subscribe()
            rounds = []
            for change in (None, None, "t2"):
                if change:
                    catalog.sessions[1] = terminal("t2", live=False, minutes=1)
                await sut()
                rounds.append([next_event(queue).session.id for _ in range(queue.qsize())])
            return rounds

        assert run(scenario()) == [["t1", "t2"], [], ["t2"]]

    def test_should_skip_the_session_whose_id_arrived_at_start(
        self,
        sut: DiscoverSessions,
        registry: SessionRegistry,
        agent: FakeAgent,
        catalog: FakeCatalog,
        tmp_path: Path,
    ) -> None:
        catalog.sessions = [terminal("c-x")]

        async def scenario() -> tuple[str | None, list[Session]]:
            session = await CreateSession(registry)(str(tmp_path), Account.WORK, "Oi")
            await agent.listeners[-1].on_session_id(session.id, "c-x")
            return registry.get(session.id).claude_session_id, await sut()

        claude_id, found = run(scenario())

        assert claude_id == "c-x"
        assert found == []


class TestResumeTerminalSession:
    def test_should_refuse_a_session_open_in_terminal(
        self, sut: DiscoverSessions, registry: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await sut()
            await ResumeSession(registry)("t2")

        with pytest.raises(LiveInTerminalError) as error:
            run(scenario())

        assert error.value.args == ("t2",)
        assert agent.opened == []
        assert registry.get("t2").origin is Origin.TERMINAL

    def test_should_answer_409_over_http(
        self, sut: DiscoverSessions, registry: SessionRegistry
    ) -> None:
        run(sut())
        client = TestClient(create_app(registry), base_url="http://127.0.0.1:8787")

        response = client.post("/api/sessions/t2/resume", json={})

        assert (response.status_code, response.json()) == (409, {"error": "live_in_terminal"})

    def test_should_adopt_a_closed_terminal_session(
        self,
        sut: DiscoverSessions,
        registry: SessionRegistry,
        agent: FakeAgent,
        store: InMemoryStore,
    ) -> None:
        async def scenario() -> tuple[Session, list[Session]]:
            await sut()
            resumed = await ResumeSession(registry)("t1")
            return resumed, await sut()

        resumed, again = run(scenario())

        assert resumed.status is SessionStatus.WAITING
        assert resumed.origin is Origin.COCKPIT
        assert agent.opened[0].claude_session_id == "t1"
        assert [s.id for s in store.sessions] == ["t1"]
        assert [s.id for s in again] == ["t2"]


class TestTerminalConversation:
    def test_should_read_history_fresh_each_time(
        self, sut: DiscoverSessions, registry: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[list[str]]:
            await sut()
            texts = []
            for text in ("primeiro", "segundo"):
                agent.past = [ChatEntry(kind=EntryKind.ASSISTANT, text=text, at=NOW)]
                texts.append([e.text for e in await GetConversation(registry)("t1")])
            return texts

        assert run(scenario()) == [["primeiro"], ["segundo"]]
        assert agent.history_for == ["t1", "t1"]
