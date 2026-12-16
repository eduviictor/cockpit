import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest
from fakes import NOW, FakeAgent, InMemoryStore, next_event

from cockpit.app.background_command import BackgroundCommand
from cockpit.app.cancel_queued_message import CancelQueuedMessage
from cockpit.app.create_session import CreateSession
from cockpit.app.get_conversation import GetConversation
from cockpit.app.interrupt_session import InterruptSession
from cockpit.app.pause_session import PauseSession
from cockpit.app.read_queue_now import ReadQueueNow
from cockpit.app.registry import SessionRegistry
from cockpit.app.resolve_permission import ResolvePermission
from cockpit.app.resume_session import ResumeSession
from cockpit.app.send_message import SendMessage
from cockpit.core.errors import (
    DangerConfirmationRequiredError,
    InvalidFolderError,
    InvalidStateError,
    StalePermissionError,
)
from cockpit.core.models import Account, ChatEntry, EntryKind, Session, SessionStatus
from cockpit.core.ports import PermissionDecision


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


async def started(registry: SessionRegistry, folder: Path) -> Session:
    return await CreateSession(registry)(str(folder), Account.WORK, "Corrija o webhook")


async def asking(
    agent: FakeAgent, session: Session, command: str
) -> "asyncio.Task[PermissionDecision]":
    task = asyncio.create_task(agent.ask(session.id, "Bash", {"command": command}))
    await asyncio.sleep(0)
    return task


def saved(status: SessionStatus, sid: str = "s1", claude: str | None = "c1") -> Session:
    return Session(
        id=sid,
        title="Antiga",
        cwd="/srv/project",
        account=Account.PERSONAL,
        status=status,
        claude_session_id=claude,
        created_at=NOW,
        updated_at=NOW,
    )


class TestCreateSession:
    @pytest.fixture
    def sut(self, registry: SessionRegistry) -> CreateSession:
        return CreateSession(registry)

    def test_should_open_agent_with_account_and_send_prompt(
        self, sut: CreateSession, agent: FakeAgent, store: InMemoryStore, tmp_path: Path
    ) -> None:
        session = run(sut(str(tmp_path), Account.WORK, "Corrija o webhook"))

        assert session.status is SessionStatus.RUNNING
        assert agent.opened[0].account is Account.WORK
        assert agent.opened[0].cwd == str(tmp_path.resolve())
        assert agent.handles[0].sent == ["Corrija o webhook"]
        assert [s.id for s in store.sessions] == [session.id]

    def test_should_crash_when_agent_cannot_open(
        self, sut: CreateSession, agent: FakeAgent, tmp_path: Path
    ) -> None:
        agent.fail_open = True

        session = run(sut(str(tmp_path), Account.WORK, "Corrija o webhook"))

        assert session.status is SessionStatus.CRASHED
        assert session.error

    def test_should_reject_missing_folder_without_opening_agent(
        self, sut: CreateSession, agent: FakeAgent, store: InMemoryStore, tmp_path: Path
    ) -> None:
        with pytest.raises(InvalidFolderError):
            run(sut(str(tmp_path / "nope"), Account.WORK, "oi"))

        assert agent.opened == []
        assert store.sessions == []

    def test_should_reject_file_as_folder(self, sut: CreateSession, tmp_path: Path) -> None:
        file = tmp_path / "a.txt"
        file.write_text("x")

        with pytest.raises(InvalidFolderError):
            run(sut(str(file), Account.PERSONAL, "oi"))


class TestResolvePermission:
    @pytest.fixture
    def sut(self, registry: SessionRegistry) -> ResolvePermission:
        return ResolvePermission(registry)

    def test_should_wait_then_run_again_when_allowed(
        self, sut: ResolvePermission, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, PermissionDecision, Session]:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, "uv run pytest")
            waiting = registry.get(session.id).model_copy(deep=True)
            assert waiting.pending is not None
            after = await sut(session.id, waiting.pending.id, allow=True)
            return waiting, await task, after

        waiting, decision, after = run(scenario())

        assert waiting.status is SessionStatus.WAITING
        assert waiting.pending is not None
        assert waiting.pending.summary == "uv run pytest"
        assert waiting.pending.dangerous is False
        assert decision.allow is True
        assert after.status is SessionStatus.RUNNING
        assert after.pending is None

    def test_should_deliver_deny_and_keep_running(
        self, sut: ResolvePermission, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, "ls")
            pending = registry.get(session.id).pending
            assert pending is not None
            after = await sut(session.id, pending.id, allow=False)
            return await task, after

        decision, after = run(scenario())

        assert decision.allow is False
        assert after.status is SessionStatus.RUNNING

    def test_should_refuse_second_resolution(
        self, sut: ResolvePermission, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> None:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, "ls")
            pending = registry.get(session.id).pending
            assert pending is not None
            await sut(session.id, pending.id, allow=True)
            await task
            with pytest.raises(StalePermissionError):
                await sut(session.id, pending.id, allow=False)

        run(scenario())

    def test_should_refuse_stale_request_id(
        self, sut: ResolvePermission, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, "ls")
            with pytest.raises(StalePermissionError):
                await sut(session.id, "old-id", allow=True)
            current = registry.get(session.id)
            task.cancel()
            return current

        assert run(scenario()).status is SessionStatus.WAITING

    @pytest.mark.parametrize(
        "command",
        [
            "rm -rf build",
            "git push --force origin main",
            "psql -c 'DROP TABLE x'",
            "git reset --hard HEAD~1",
        ],
    )
    def test_should_require_confirmation_for_dangerous_command(
        self,
        sut: ResolvePermission,
        registry: SessionRegistry,
        agent: FakeAgent,
        tmp_path: Path,
        command: str,
    ) -> None:
        async def scenario() -> tuple[Session, PermissionDecision]:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, command)
            pending = registry.get(session.id).pending
            assert pending is not None
            assert pending.dangerous is True
            with pytest.raises(DangerConfirmationRequiredError):
                await sut(session.id, pending.id, allow=True)
            still = registry.get(session.id).model_copy(deep=True)
            await sut(session.id, pending.id, allow=True, confirm_dangerous=True)
            return still, await task

        still, decision = run(scenario())

        assert still.status is SessionStatus.WAITING
        assert decision.allow is True


class TestSendMessage:
    @pytest.fixture
    def sut(self, registry: SessionRegistry) -> SendMessage:
        return SendMessage(registry)

    def test_should_wait_after_turn_and_deliver_next_message(
        self, sut: SendMessage, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, Session, list[ChatEntry]]:
            session = await started(registry, tmp_path)
            await registry.on_turn_end(session.id, "claude-1", "Pronto")
            waiting = registry.get(session.id).model_copy(deep=True)
            after = await sut(session.id, "Agora os testes")
            return waiting, after, await GetConversation(registry)(session.id)

        waiting, after, entries = run(scenario())

        assert waiting.status is SessionStatus.WAITING
        assert waiting.claude_session_id == "claude-1"
        assert after.status is SessionStatus.RUNNING
        assert agent.handles[0].sent == ["Corrija o webhook", "Agora os testes"]
        assert [(e.kind, e.text) for e in entries] == [
            (EntryKind.USER, "Corrija o webhook"),
            (EntryKind.USER, "Agora os testes"),
        ]

    def test_should_crash_when_message_does_not_reach_agent(
        self, sut: SendMessage, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            await registry.on_turn_end(session.id, "c1", "Pronto")
            agent.handles[0].fail = True
            return await sut(session.id, "E os testes?")

        assert run(scenario()).status is SessionStatus.CRASHED

    def test_should_queue_while_running(
        self, sut: SendMessage, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            return await sut(session.id, "E os testes?")

        assert run(scenario()).status is SessionStatus.RUNNING
        assert agent.handles[0].sent == ["Corrija o webhook", "E os testes?"]

    def test_should_refuse_while_permission_pending(
        self, sut: SendMessage, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> None:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, "ls")
            with pytest.raises(InvalidStateError):
                await sut(session.id, "oi")
            task.cancel()

        run(scenario())

    def test_should_refuse_when_paused(
        self, sut: SendMessage, registry: SessionRegistry, tmp_path: Path
    ) -> None:
        async def scenario() -> None:
            session = await started(registry, tmp_path)
            await PauseSession(registry)(session.id)
            with pytest.raises(InvalidStateError):
                await sut(session.id, "oi")

        run(scenario())


class TestInterruptSession:
    def test_should_stop_the_turn_and_keep_the_session(
        self, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            return await InterruptSession(registry)(session.id)

        assert run(scenario()).status is SessionStatus.RUNNING
        assert agent.handles[0].interrupts == 1


class TestBackgroundCommand:
    def test_should_keep_the_turn_running(
        self, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            return await BackgroundCommand(registry)(session.id)

        assert run(scenario()).status is SessionStatus.RUNNING
        assert agent.handles[0].backgrounds == 1


class TestQueueActions:
    def test_should_read_the_queue_now_and_cancel_one(
        self, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, Session]:
            session = await started(registry, tmp_path)
            await registry.send(session.id, "primeira")
            await registry.send(session.id, "segunda")
            handle = agent.handles[0]
            read = await ReadQueueNow(registry)(session.id)
            return read, await CancelQueuedMessage(registry)(session.id, handle.ids[1])

        read, cancelled = run(scenario())
        assert read.status is SessionStatus.RUNNING
        assert agent.handles[0].queue_reads == 1
        assert [m.text for m in cancelled.queue] == ["segunda"]
        assert agent.handles[0].cancelled == [agent.handles[0].ids[1]]


class TestPauseSession:
    @pytest.fixture
    def sut(self, registry: SessionRegistry) -> PauseSession:
        return PauseSession(registry)

    def test_should_close_handle_and_deny_pending(
        self, sut: PauseSession, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, PermissionDecision]:
            session = await started(registry, tmp_path)
            task = await asking(agent, session, "ls")
            paused = await sut(session.id)
            return paused, await task

        paused, decision = run(scenario())

        assert paused.status is SessionStatus.PAUSED
        assert paused.pending is None
        assert agent.handles[0].closed is True
        assert decision.allow is False

    def test_should_be_noop_when_already_paused(
        self, sut: PauseSession, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            await sut(session.id)
            return await sut(session.id)

        assert run(scenario()).status is SessionStatus.PAUSED
        assert len(agent.handles) == 1


class TestResumeSession:
    @pytest.fixture
    def sut(self, registry: SessionRegistry) -> ResumeSession:
        return ResumeSession(registry)

    def test_should_reopen_with_same_claude_session(
        self, sut: ResumeSession, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            await registry.on_turn_end(session.id, "claude-1", "Pronto")
            await PauseSession(registry)(session.id)
            return await sut(session.id)

        resumed = run(scenario())

        assert resumed.status is SessionStatus.WAITING
        assert agent.opened[-1].claude_session_id == "claude-1"
        assert len(agent.opened) == 2

    def test_should_be_noop_when_not_paused(
        self, sut: ResumeSession, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(registry, tmp_path)
            return await sut(session.id)

        assert run(scenario()).status is SessionStatus.RUNNING
        assert len(agent.opened) == 1

    def test_should_resume_after_crash(
        self, sut: ResumeSession, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, Session]:
            session = await started(registry, tmp_path)
            await registry.on_crash(session.id, "processo saiu")
            crashed = registry.get(session.id).model_copy(deep=True)
            return crashed, await sut(session.id)

        crashed, resumed = run(scenario())

        assert crashed.status is SessionStatus.CRASHED
        assert crashed.error == "processo saiu"
        assert resumed.status is SessionStatus.WAITING
        assert resumed.error is None

    def test_should_load_history_of_resumed_session(self, agent: FakeAgent) -> None:
        agent.past = [ChatEntry(kind=EntryKind.ASSISTANT, text="Feito antes", at=NOW)]
        registry = SessionRegistry(agent, InMemoryStore([saved(SessionStatus.PAUSED)]), lambda: NOW)

        async def scenario() -> list[ChatEntry]:
            await ResumeSession(registry)("s1")
            return await GetConversation(registry)("s1")

        assert [e.text for e in run(scenario())] == ["Feito antes"]


class TestSessionRegistry:
    def test_should_pause_sessions_cut_by_previous_run(self, agent: FakeAgent) -> None:
        store = InMemoryStore(
            [
                saved(SessionStatus.RUNNING, "a"),
                saved(SessionStatus.WAITING, "b"),
                saved(SessionStatus.CRASHED, "c"),
                saved(SessionStatus.PAUSED, "d"),
            ]
        )

        registry = SessionRegistry(agent, store, lambda: NOW)

        # One waiting on the user stays so: the CLI reopens on the next message.
        expected = dict.fromkeys("acd", SessionStatus.PAUSED) | {"b": SessionStatus.WAITING}
        assert {s.id: s.status for s in registry.all()} == expected
        assert {s.id: s.status for s in store.sessions} == expected

    def test_should_publish_updates_to_subscribers(
        self, registry: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> list[SessionStatus]:
            queue = registry.subscribe()
            session = await started(registry, tmp_path)
            await registry.on_turn_end(session.id, "c", "ok")
            registry.unsubscribe(queue)
            return [next_event(queue).session.status for _ in range(queue.qsize())]

        assert run(scenario()) == [SessionStatus.RUNNING, SessionStatus.WAITING]


class TestSessionLifecycleRaces:
    @pytest.fixture
    def sut(self, registry: SessionRegistry) -> SessionRegistry:
        return registry

    def test_should_open_one_agent_when_resume_is_clicked_twice(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> None:
            session = await started(sut, tmp_path)
            await sut.pause(session.id)
            agent.gate = asyncio.Event()
            first = asyncio.create_task(sut.resume(session.id))
            second = asyncio.create_task(sut.resume(session.id))
            await asyncio.sleep(0)
            agent.gate.set()
            await asyncio.gather(first, second)

        run(scenario())

        assert len(agent.handles) == 2
        assert agent.handles[0].closed

    def test_should_stay_paused_when_paused_while_resuming(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            session = await started(sut, tmp_path)
            await sut.pause(session.id)
            agent.gate = asyncio.Event()
            resuming = asyncio.create_task(sut.resume(session.id))
            pausing = asyncio.create_task(sut.pause(session.id))
            await asyncio.sleep(0)
            agent.gate.set()
            await asyncio.gather(resuming, pausing)
            return sut.get(session.id)

        assert run(scenario()).status is SessionStatus.PAUSED
        assert agent.handles[-1].closed

    def test_should_stay_paused_when_pause_cuts_a_send(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            agent.next_send_gate = asyncio.Event()
            creating = asyncio.create_task(CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"))
            while not agent.handles:
                await asyncio.sleep(0)
            session_id = sut.all()[0].id
            await sut.pause(session_id)
            agent.next_send_gate.set()
            await creating
            return sut.get(session_id)

        assert run(scenario()).status is SessionStatus.PAUSED

    def test_should_close_the_agent_when_it_crashes(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> None:
            session = await started(sut, tmp_path)
            await agent.listeners[0].on_crash(session.id, "processo saiu")

        run(scenario())

        assert agent.handles[0].closed

    def test_should_ignore_events_from_the_process_before_resume(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, PermissionDecision]:
            session = await started(sut, tmp_path)
            old = agent.listeners[0]
            await old.on_crash(session.id, "processo saiu")
            await sut.resume(session.id)
            entry = ChatEntry(kind=EntryKind.ASSISTANT, text="fantasma", at=NOW)
            await old.on_entry(session.id, entry)
            await old.on_turn_end(session.id, "c-old", "fantasma")
            await old.on_crash(session.id, "fantasma")
            decision = await old.on_permission(session.id, "Bash", {"command": "ls"})
            return sut.get(session.id), decision

        session, decision = run(scenario())

        assert session.status is SessionStatus.WAITING
        assert session.pending is None
        assert session.claude_session_id != "c-old"
        assert "fantasma" not in session.last_activity
        assert decision.allow is False

    def test_should_show_parallel_permissions_one_at_a_time(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[str, str, list[bool]]:
            session = await started(sut, tmp_path)
            first = await asking(agent, session, "ls")
            second = await asking(agent, session, "pwd")
            pending = sut.get(session.id).pending
            assert pending is not None
            await sut.resolve(session.id, pending.id, True, False)
            for _ in range(5):
                await asyncio.sleep(0)
            next_pending = sut.get(session.id).pending
            assert next_pending is not None
            await sut.resolve(session.id, next_pending.id, False, False)
            results = await asyncio.gather(first, second)
            return pending.summary, next_pending.summary, [r.allow for r in results]

        assert run(scenario()) == ("ls", "pwd", [True, False])
