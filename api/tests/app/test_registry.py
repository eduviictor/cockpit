import asyncio
import logging
import uuid
from collections.abc import Callable, Coroutine
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fakes import NOW, FakeAgent, FakeHandle, FakeNotifier, FakeWorkspace, InMemoryStore, next_event

from cockpit.app.create_session import CreateSession, slug
from cockpit.app.registry import SessionEvent, SessionRegistry, TextEvent
from cockpit.core.errors import (
    DangerConfirmationRequiredError,
    InvalidFolderError,
    InvalidStateError,
    LiveInTerminalError,
    NotARepoError,
    SessionNotFoundError,
    SettingUnavailableError,
    StalePermissionError,
    WorktreeUnavailableError,
)
from cockpit.core.handoff import Handoff
from cockpit.core.models import (
    Account,
    BackgroundTask,
    ChatEntry,
    Effort,
    EntryKind,
    Image,
    McpServer,
    McpStatus,
    ModelChoice,
    Notification,
    Origin,
    PermissionMode,
    PermissionRequest,
    Session,
    SessionStatus,
    TaskKind,
)
from cockpit.core.ports import PermissionDecision
from cockpit.storage.attachments import FolderAttachments

LATER = NOW + timedelta(minutes=1)
CLOSED = PermissionDecision(allow=False, message="Sessão encerrada.")


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def saved(sid: str, minutes: int = 0, claude: str | None = "c1") -> Session:
    at = NOW + timedelta(minutes=minutes)
    return Session(
        id=sid,
        title=sid,
        cwd="/srv/project",
        account=Account.PERSONAL,
        status=SessionStatus.PAUSED,
        claude_session_id=claude,
        created_at=at,
        updated_at=at,
    )


def entry(text: str) -> ChatEntry:
    return ChatEntry(kind=EntryKind.ASSISTANT, text=text, at=NOW)


@pytest.fixture
def agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def sut(agent: FakeAgent) -> SessionRegistry:
    return SessionRegistry(agent, InMemoryStore([saved("a"), saved("b", 1)]), lambda: NOW)


async def waiting(sut: SessionRegistry, sid: str) -> Session:
    return await sut.resume(sid)


async def asking(agent: FakeAgent, sid: str, command: str) -> "asyncio.Task[PermissionDecision]":
    listener = agent.listeners[-1]
    task = asyncio.create_task(listener.on_permission(sid, "Bash", {"command": command}))
    for _ in range(3):
        await asyncio.sleep(0)
    return task


class TestLookup:
    def test_should_raise_with_the_missing_id(self, sut: SessionRegistry) -> None:
        with pytest.raises(SessionNotFoundError) as error:
            sut.get("zz")

        assert error.value.args == ("zz",)

    def test_should_list_most_recent_first(self, agent: FakeAgent) -> None:
        store = InMemoryStore([saved("old"), saved("new", 5), saved("mid", 2)])
        sut = SessionRegistry(agent, store, lambda: NOW)

        assert [s.id for s in sut.all()] == ["new", "mid", "old"]


class TestConversation:
    def test_should_skip_history_without_claude_session(self, agent: FakeAgent) -> None:
        agent.past = [entry("não deveria")]
        sut = SessionRegistry(agent, InMemoryStore([saved("a", claude=None)]), lambda: NOW)

        assert sut.conversation("a") == []
        assert agent.history_for == []

    def test_should_load_history_once_for_that_session(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        agent.past = [entry("antes")]

        sut.conversation("b")
        assert [e.text for e in sut.conversation("b")] == ["antes"]
        assert agent.history_for == ["b"]

    def test_should_keep_entries_that_arrive_before_history(self, sut: SessionRegistry) -> None:
        run(sut.on_entry("a", entry("chegou")))

        assert [e.text for e in sut.conversation("a")] == ["chegou"]


class TestSubscribers:
    def test_should_stop_delivering_after_unsubscribe(self, sut: SessionRegistry) -> None:
        async def scenario() -> int:
            queue = sut.subscribe()
            sut.unsubscribe(queue)
            sut.unsubscribe(queue)
            await waiting(sut, "a")
            return queue.qsize()

        assert run(scenario()) == 0

    def test_should_publish_entry_with_session(self, sut: SessionRegistry) -> None:
        async def scenario() -> list[str | None]:
            queue = sut.subscribe()
            await waiting(sut, "a")
            await sut.on_entry("a", entry("oi"))
            return [
                e.entry.text if e.entry else None for e in [next_event(queue), next_event(queue)]
            ]

        assert run(scenario()) == [None, "oi"]


class TestInterrupt:
    def test_should_refuse_without_agent(self, sut: SessionRegistry) -> None:
        with pytest.raises(InvalidStateError) as error:
            run(sut.interrupt("a"))

        assert error.value.args == (SessionStatus.PAUSED,)

    def test_should_stop_the_turn(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.send("a", "oi")
            return await sut.interrupt("a")

        assert run(scenario()).status is SessionStatus.RUNNING
        assert agent.handles[0].interrupts == 1

    def test_should_deny_the_pending_permission(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> tuple[Session, PermissionDecision]:
            await waiting(sut, "a")
            ask = await asking(agent, "a", "ls")
            session = await sut.interrupt("a")
            return session, await ask

        session, decision = run(scenario())

        assert (session.pending, session.status, session.updated_at) == (
            None,
            SessionStatus.RUNNING,
            NOW,
        )
        assert decision == PermissionDecision(allow=False, message="Interrompido.")
        assert agent.handles[0].interrupts == 1


class TestSend:
    def test_should_queue_while_running(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            return await sut.send("a", "segunda")

        assert run(scenario()).status is SessionStatus.RUNNING
        assert agent.handles[0].sent == ["primeira", "segunda"]

    def test_should_deliver_images_and_keep_them_in_the_conversation(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        image = Image(media_type="image/png", data="aGk=")

        async def scenario() -> list[ChatEntry]:
            await waiting(sut, "a")
            await sut.send("a", "veja", [image])
            return sut.conversation("a")

        entries = run(scenario())
        assert agent.handles[0].images == [[image]]
        assert (entries[-1].text, entries[-1].images) == ("veja", [image])

    def test_should_note_queued_images_and_keep_them_when_picked_up(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        image = Image(media_type="image/png", data="aGk=")

        async def scenario() -> tuple[list[str], ChatEntry]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "", [image, image])
            await sut.send("a", "veja", [image])
            queued = [m.text for m in sut.get("a").queue]
            await agent.listeners[-1].on_message_taken("a", agent.handles[0].ids[1])
            return queued, sut.conversation("a")[-1]

        queued, entry = run(scenario())
        assert queued == ["(2 imagens anexadas)", "veja\n(1 imagem anexada)"]
        assert (entry.text, entry.images) == ("", [image, image])

    def test_should_stamp_output_while_running(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.on_entry("a", ChatEntry(kind=EntryKind.ASSISTANT, text="Lendo", at=LATER))
            return sut.get("a")

        session = run(scenario())
        assert (session.last_activity, session.updated_at) == ("Lendo", LATER)

    def test_should_run_again_when_output_follows_a_result(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.on_turn_end("a", "c1", "Pronto")
            await sut.on_entry("a", ChatEntry(kind=EntryKind.ASSISTANT, text="Segunda", at=LATER))
            return sut.get("a")

        session = run(scenario())
        assert (session.status, session.last_activity, session.updated_at) == (
            SessionStatus.RUNNING,
            "Segunda",
            LATER,
        )

    def test_should_refuse_without_agent_with_status(self, sut: SessionRegistry) -> None:
        with pytest.raises(InvalidStateError) as error:
            run(sut.send("a", "oi"))

        assert error.value.args == (SessionStatus.PAUSED,)

    def test_should_stamp_the_turn(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            return await sut.send("a", "oi")

        session = run(scenario())

        assert (session.status, session.updated_at) == (SessionStatus.RUNNING, NOW)

    def test_should_crash_with_reason_and_log_when_send_fails(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            agent.handles[-1].fail = True
            return await sut.send("a", "oi")

        with caplog.at_level(logging.INFO):
            session = run(scenario())

        assert session.error == "A mensagem não chegou ao Claude Code."
        assert ("ERROR", "could not send to session a") in [
            (r.levelname, r.getMessage()) for r in caplog.records if r.exc_info
        ]
        assert ("ERROR", "session a crashed: A mensagem não chegou ao Claude Code.") in [
            (r.levelname, r.getMessage()) for r in caplog.records
        ]

    def test_should_log_a_send_cut_by_pause(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            gate = asyncio.Event()
            agent.handles[-1].gate = gate
            sending = asyncio.create_task(sut.send("a", "oi"))
            await asyncio.sleep(0)
            await sut.pause("a")
            gate.set()
            await sending

        with caplog.at_level(logging.INFO):
            run(scenario())

        assert ("INFO", "send to session a cut by pause") in [
            (r.levelname, r.getMessage()) for r in caplog.records
        ]


class TestResolve:
    @pytest.mark.parametrize(
        ("allow", "expected"),
        [
            (True, PermissionDecision(allow=True, message="")),
            (False, PermissionDecision(allow=False, message="O usuário negou.")),
        ],
    )
    def test_should_deliver_the_exact_decision(
        self, sut: SessionRegistry, agent: FakeAgent, allow: bool, expected: PermissionDecision
    ) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            await waiting(sut, "a")
            task = await asking(agent, "a", "ls")
            pending = sut.get("a").pending
            assert pending is not None
            session = await sut.resolve("a", pending.id, allow, False)
            return await task, session

        decision, session = run(scenario())

        assert decision == expected
        assert session.updated_at == NOW

    def test_should_name_the_stale_request(self, sut: SessionRegistry) -> None:
        with pytest.raises(StalePermissionError) as error:
            run(sut.resolve("a", "r9", True, False))

        assert error.value.args == ("r9",)

    def test_should_name_the_request_needing_confirmation(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> str:
            await waiting(sut, "a")
            await asking(agent, "a", "rm -rf /")
            pending = sut.get("a").pending
            assert pending is not None
            with pytest.raises(DangerConfirmationRequiredError) as error:
                await sut.resolve("a", pending.id, True, False)
            assert error.value.args == (pending.id,)
            return pending.id

        run(scenario())


async def asking_with_rules(
    agent: FakeAgent, sid: str, command: str
) -> "asyncio.Task[PermissionDecision]":
    listener = agent.listeners[-1]
    task = asyncio.create_task(
        listener.on_permission(sid, "Bash", {"command": command}, ["uv run pytest:*"])
    )
    for _ in range(3):
        await asyncio.sleep(0)
    return task


class TestRemember:
    def test_should_offer_the_suggested_rules(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            (await asking_with_rules(agent, "a", "uv run pytest")).cancel()
            return sut.get("a")

        pending = run(scenario()).pending
        assert pending is not None
        assert pending.rules == ["uv run pytest:*"]

    def test_should_never_offer_rules_for_a_dangerous_command(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            (await asking_with_rules(agent, "a", "rm -rf /")).cancel()
            return sut.get("a")

        pending = run(scenario()).pending
        assert pending is not None
        assert pending.rules == []

    @pytest.mark.parametrize(("allow", "remember"), [(True, True), (False, False)])
    def test_should_remember_only_an_allow(
        self, sut: SessionRegistry, agent: FakeAgent, allow: bool, remember: bool
    ) -> None:
        async def scenario() -> PermissionDecision:
            await waiting(sut, "a")
            task = await asking_with_rules(agent, "a", "uv run pytest")
            pending = sut.get("a").pending
            assert pending is not None
            await sut.resolve("a", pending.id, allow, False, remember=True)
            return await task

        assert run(scenario()).remember is remember

    def test_should_not_remember_without_rules(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> PermissionDecision:
            await waiting(sut, "a")
            task = await asking(agent, "a", "ls")
            pending = sut.get("a").pending
            assert pending is not None
            await sut.resolve("a", pending.id, True, False, remember=True)
            return await task

        assert run(scenario()).remember is False


async def planning(agent: FakeAgent, sid: str) -> "asyncio.Task[PermissionDecision]":
    listener = agent.listeners[-1]
    task = asyncio.create_task(listener.on_permission(sid, "ExitPlanMode", {"plan": "1. a"}))
    for _ in range(3):
        await asyncio.sleep(0)
    return task


class TestApprovePlan:
    def test_should_leave_plan_mode_when_the_plan_is_approved(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            await waiting(sut, "a")
            await sut.change_mode("a", PermissionMode.PLAN)
            task = await planning(agent, "a")
            pending = sut.get("a").pending
            assert pending is not None
            assert pending.summary == "1. a"
            session = await sut.resolve("a", pending.id, True, False)
            return await task, session

        decision, session = run(scenario())

        assert decision.allow is True
        assert session.permission_mode is PermissionMode.AUTO
        assert session.pending is None
        assert agent.handles[0].settings == [PermissionMode.PLAN, PermissionMode.AUTO]

    def test_should_keep_planning_when_changes_are_asked(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.change_mode("a", PermissionMode.PLAN)
            await planning(agent, "a")
            pending = sut.get("a").pending
            assert pending is not None
            return await sut.resolve("a", pending.id, False, False)

        assert run(scenario()).permission_mode is PermissionMode.PLAN

    def test_should_keep_the_approval_when_the_cli_refuses_to_leave_plan_mode(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            await waiting(sut, "a")
            await sut.change_mode("a", PermissionMode.PLAN)
            task = await planning(agent, "a")
            agent.handles[0].refuse_settings = True
            pending = sut.get("a").pending
            assert pending is not None
            session = await sut.resolve("a", pending.id, True, False)
            return await task, session

        decision, session = run(scenario())

        assert decision.allow is True
        assert session.pending is None
        assert session.permission_mode is PermissionMode.PLAN


ASK = {"questions": [{"question": "Qual banco?", "options": [{"label": "Postgres"}]}]}


async def questioning(agent: FakeAgent, sid: str) -> "asyncio.Task[PermissionDecision]":
    listener = agent.listeners[-1]
    task = asyncio.create_task(listener.on_permission(sid, "AskUserQuestion", ASK))
    for _ in range(3):
        await asyncio.sleep(0)
    return task


class TestAnswer:
    def test_should_hold_the_questions_on_the_pending_request(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            task = await questioning(agent, "a")
            task.cancel()
            return sut.get("a")

        pending = run(scenario()).pending
        assert pending is not None
        assert pending.summary == "Qual banco?"
        assert [q.question for q in pending.questions] == ["Qual banco?"]

    def test_should_not_read_questions_of_other_tools(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            listener = agent.listeners[-1]
            task = asyncio.create_task(listener.on_permission("a", "Bash", ASK))
            for _ in range(3):
                await asyncio.sleep(0)
            task.cancel()
            return sut.get("a")

        pending = run(scenario()).pending
        assert pending is not None
        assert pending.questions == []

    def test_should_deliver_the_answers(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            await waiting(sut, "a")
            task = await questioning(agent, "a")
            pending = sut.get("a").pending
            assert pending is not None
            session = await sut.answer("a", pending.id, {"Qual banco?": "Postgres"})
            return await task, session

        decision, session = run(scenario())

        assert decision == PermissionDecision(allow=True, answers={"Qual banco?": "Postgres"})
        assert session.pending is None
        assert session.updated_at == NOW

    def test_should_refuse_answers_to_a_plain_permission(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            task = await asking(agent, "a", "ls")
            pending = sut.get("a").pending
            assert pending is not None
            with pytest.raises(StalePermissionError) as error:
                await sut.answer("a", pending.id, {})
            assert error.value.args == (pending.id,)
            assert sut.get("a").pending is not None
            task.cancel()

        run(scenario())

    def test_should_name_the_stale_request(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            task = await questioning(agent, "a")
            with pytest.raises(StalePermissionError) as error:
                await sut.answer("a", "r9", {})
            assert error.value.args == ("r9",)
            task.cancel()

        run(scenario())

    def test_should_refuse_without_pending(self, sut: SessionRegistry) -> None:
        with pytest.raises(StalePermissionError):
            run(sut.answer("a", "r1", {}))


class TestSettings:
    def test_should_apply_mode_to_the_open_session(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            return await sut.change_mode("a", PermissionMode.AUTO)

        session = run(scenario())

        assert session.permission_mode is PermissionMode.AUTO
        assert agent.handles[0].settings == [PermissionMode.AUTO]

    def test_should_apply_model_to_the_open_session(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            return await sut.change_model("a", ModelChoice.SONNET)

        assert run(scenario()).model is ModelChoice.SONNET
        assert agent.handles[0].settings == [ModelChoice.SONNET]

    def test_should_apply_the_effort_to_an_open_session(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            return await sut.change_effort("a", Effort.XHIGH)

        assert run(scenario()).effort is Effort.XHIGH
        assert agent.handles[0].settings == [Effort.XHIGH]

    def test_should_keep_settings_of_a_paused_session_for_its_next_start(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await sut.change_mode("a", PermissionMode.ACCEPT_EDITS)
            await sut.change_model("a", ModelChoice.HAIKU)
            await sut.change_effort("a", Effort.LOW)
            return await sut.resume("a")

        run(scenario())

        assert agent.opened[0].permission_mode is PermissionMode.ACCEPT_EDITS
        assert agent.opened[0].model is ModelChoice.HAIKU
        assert agent.opened[0].effort is Effort.LOW

    def test_should_stream_the_text_and_catch_up_a_page_that_opens_midway(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> tuple[list[TextEvent | SessionEvent], int, int]:
            await waiting(sut, "a")
            events = sut.subscribe()
            link = agent.listeners[-1]
            # The start was lost with a restart: nothing to show until the next message.
            await link.on_text("a", "perdido", False)
            await link.on_text("a", "", True)
            await link.on_text("a", "Oi, ", False)
            await link.on_text("a", "tudo", False)
            await sut.on_text("zz", "oi", True)
            late = sut.subscribe()
            await link.on_entry("a", entry("Oi, tudo bem?"))
            after_entry = sut.subscribe().qsize()
            await link.on_text("a", "outro", True)
            await sut.pause("a")
            after_pause = sut.subscribe().qsize()
            got = [events.get_nowait() for _ in range(3)]
            return [*got, late.get_nowait()], after_entry, after_pause

        def piece(text: str, start: bool) -> TextEvent:
            return TextEvent(session_id="a", text=text, start=start)

        assert run(scenario()) == (
            [piece("", True), piece("Oi, ", False), piece("tudo", False), piece("Oi, tudo", True)],
            0,
            0,
        )

    def test_should_forget_the_text_when_the_turn_ends(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> int:
            await waiting(sut, "a")
            await agent.listeners[-1].on_text("a", "cortado", True)
            await agent.listeners[-1].on_turn_end("a", "c1", "")
            return sut.subscribe().qsize()

        assert run(scenario()) == 0

    def test_should_persist_and_publish_the_change(self, sut: SessionRegistry) -> None:
        async def scenario() -> list[Session]:
            queue = sut.subscribe()
            await sut.change_model("a", ModelChoice.OPUS)
            return [next_event(queue).session]

        [published] = run(scenario())

        assert published.model is ModelChoice.OPUS

    @pytest.mark.parametrize(
        "change",
        [
            lambda sut: sut.change_mode("a", PermissionMode.PLAN),
            lambda sut: sut.change_model("a", ModelChoice.SONNET),
            lambda sut: sut.change_effort("a", Effort.MAX),
        ],
    )
    def test_should_refuse_and_keep_the_old_value_when_the_cli_refuses(
        self,
        sut: SessionRegistry,
        agent: FakeAgent,
        change: Callable[[SessionRegistry], Coroutine[Any, Any, Session]],
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            agent.handles[0].refuse_settings = True
            with pytest.raises(SettingUnavailableError) as error:
                await change(sut)
            assert error.value.args == ("a",)

        run(scenario())

        session = sut.get("a")
        assert session.permission_mode is PermissionMode.AUTO
        assert session.model is ModelChoice.OPUS
        assert session.effort is None

    def test_should_show_the_queue_and_the_turn_tokens(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> tuple[list[str], list[str], list[str], int]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            await sut.send("a", "terceira")
            await sut.send("a", "agora", now=True)
            handle = agent.handles[0]
            queued = [m.text for m in sut.get("a").queue]
            # The CLI takes the urgent one first, then whatever it echoes, by id.
            await agent.listeners[-1].on_message_taken("a", handle.ids[3])
            await agent.listeners[-1].on_message_taken("a", handle.ids[0])
            await sut.on_message_taken("zz", handle.ids[1])
            await agent.listeners[-1].on_tokens("a", 42)
            await sut.on_tokens("zz", 42)
            said = [e.text for e in sut.conversation("a") if e.kind is EntryKind.USER]
            return queued, [m.text for m in sut.get("a").queue], said, sut.get("a").turn_tokens

        assert run(scenario()) == (
            ["agora", "segunda", "terceira"],
            ["segunda", "terceira"],
            ["primeira", "agora"],
            42,
        )

    @pytest.mark.parametrize(
        ("cancels", "left"), [(True, ["terceira"]), (False, ["segunda", "terceira"])]
    )
    def test_should_cancel_a_queued_message_the_cli_still_holds(
        self, sut: SessionRegistry, agent: FakeAgent, cancels: bool, left: list[str]
    ) -> None:
        async def scenario() -> list[str]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            await sut.send("a", "terceira")
            handle = agent.handles[0]
            handle.cancels = cancels
            events = sut.subscribe()
            await sut.cancel("a", handle.ids[1])
            assert handle.cancelled == [handle.ids[1]]
            assert events.qsize() == (1 if cancels else 0)
            return [m.text for m in sut.get("a").queue]

        assert run(scenario()) == left

    def test_should_publish_a_picked_up_message_as_a_conversation_entry(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str | None]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            await sut.send("a", "terceira")
            events = sut.subscribe()
            await agent.listeners[-1].on_message_taken("a", agent.handles[0].ids[1])
            await sut.pause("a")
            texts = []
            while not events.empty():
                event = next_event(events)
                texts.append(event.entry.text if event.entry else None)
            return texts

        # The picked one, then the unread one kept by the pause, then the paused session.
        assert run(scenario()) == ["segunda", "terceira", None]

    def test_should_give_every_message_its_own_id(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> FakeHandle:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            return agent.handles[0]

        handle = run(scenario())
        assert len(set(handle.ids)) == len(handle.ids) == 2
        assert all(len(i) == 36 and i != "None" for i in handle.ids)
        assert handle.nows == [False, False]

    def test_should_read_the_whole_queue_now(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> tuple[int, int, list[str]]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            session = await sut.read_queue("a")
            handle = agent.handles[0]
            return handle.queue_reads, handle.interrupts, [m.text for m in session.queue]

        # The queue stays until the CLI echoes what it picked up.
        assert run(scenario()) == (1, 0, ["segunda"])

    def test_should_show_as_read_what_the_cli_had_already_taken(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> tuple[list[str], list[str]]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            agent.handles[0].queue_waiting = False
            session = await sut.read_queue("a")
            said = [e.text for e in sut.conversation("a") if e.kind is EntryKind.USER]
            return [m.text for m in session.queue], said

        assert run(scenario()) == ([], ["primeira", "segunda"])
        assert [r.getMessage() for r in caplog.records] == [
            "queued messages the CLI had already read: 1"
        ]

    def test_should_leave_an_empty_queue_alone_when_nothing_was_waiting(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> list[str]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            agent.handles[0].queue_waiting = False
            await sut.read_queue("a")
            return [e.text for e in sut.conversation("a") if e.kind is EntryKind.USER]

        assert run(scenario()) == ["primeira"]
        assert caplog.records == []

    @pytest.mark.parametrize("action", ["read_queue", "cancel"])
    def test_should_refuse_queue_actions_without_a_live_cli(
        self, sut: SessionRegistry, action: str
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.pause("a")
            if action == "read_queue":
                await sut.read_queue("a")
            else:
                await sut.cancel("a", "m1")

        with pytest.raises(InvalidStateError) as error:
            run(scenario())

        assert error.value.args == (SessionStatus.PAUSED,)

    @pytest.mark.parametrize("stop", ["pause", "crash", "turn_end"])
    def test_should_keep_unread_queued_messages_in_the_conversation(
        self, sut: SessionRegistry, stop: str
    ) -> None:
        async def scenario() -> list[str]:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            if stop == "pause":
                await sut.pause("a")
            elif stop == "crash":
                await sut.on_crash("a", "boom")
            else:
                await sut.on_turn_end("a", "c1", "ok")
            assert sut.get("a").queue == []
            return [e.text for e in sut.conversation("a") if e.kind is EntryKind.USER]

        assert run(scenario()) == ["primeira", "segunda"]

    def test_should_send_the_running_command_to_the_background(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> int:
            await waiting(sut, "a")
            await sut.background("a")
            return agent.handles[0].backgrounds

        assert run(scenario()) == 1

    @pytest.mark.parametrize(
        ("age", "tool", "result", "agent_task", "expected"),
        [
            (6, "Bash", False, False, 1),
            (4, "Bash", False, False, 0),
            (6, "Read", False, False, 0),
            (6, "Bash", True, False, 0),
            # Its own commands would die with it.
            (6, "Bash", False, True, 0),
        ],
    )
    def test_should_free_the_turn_for_a_queued_message_held_by_a_long_command(
        self,
        agent: FakeAgent,
        monkeypatch: pytest.MonkeyPatch,
        age: int,
        tool: str,
        result: bool,
        agent_task: bool,
        expected: int,
    ) -> None:
        monkeypatch.setattr("cockpit.app.registry._HOLD_CHECK_SECONDS", 0.001)
        clock = [NOW]
        sut = SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: clock[0])

        async def scenario() -> tuple[int, int]:
            await waiting(sut, "a")
            await sut.send("a", "roda")
            link = agent.listeners[-1]
            use = ChatEntry(kind=EntryKind.TOOL_USE, text="x", at=NOW, tool=tool, tool_use_id="t1")
            await link.on_entry("a", use)
            if result:
                done = ChatEntry(kind=EntryKind.TOOL_RESULT, text="", at=NOW, tool_use_id="t1")
                await link.on_entry("a", done)
            if agent_task:
                task = BackgroundTask(id="k", kind=TaskKind.AGENT, description="", started_at=NOW)
                await link.on_task_started("a", task)
            clock[0] = NOW + timedelta(seconds=age)
            await sut.send("a", "tudo bem?")
            await asyncio.sleep(0.02)
            handle = agent.handles[0]
            freed = handle.backgrounds
            await link.on_message_taken("a", handle.ids[1])
            await asyncio.sleep(0.01)
            return freed, len(sut._making_room)

        assert run(scenario()) == (expected, 0)

    def test_should_time_the_first_turn_too(self, agent: FakeAgent) -> None:
        sut = SessionRegistry(agent, InMemoryStore(), lambda: NOW)
        assert run(sut.start(saved("a", claude=None), "oi")).turn_started_at == NOW

    def test_should_wait_for_a_command_to_become_long_before_freeing_the_turn(
        self, agent: FakeAgent, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("cockpit.app.registry._HOLD_CHECK_SECONDS", 0.001)
        clock = [NOW]
        sut = SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: clock[0])

        async def scenario() -> tuple[int, int]:
            await waiting(sut, "a")
            await sut.send("a", "roda")
            use = ChatEntry(
                kind=EntryKind.TOOL_USE, text="x", at=NOW, tool="Bash", tool_use_id="t1"
            )
            await agent.listeners[-1].on_entry("a", use)
            await sut.send("a", "tudo bem?")
            await asyncio.sleep(0.02)
            early = agent.handles[0].backgrounds
            clock[0] = NOW + timedelta(seconds=5)
            await asyncio.sleep(0.02)
            return early, agent.handles[0].backgrounds

        assert run(scenario()) == (0, 1)

    @pytest.mark.parametrize("case", ["urgent", "asking", "paused"])
    def test_should_keep_the_command_in_front_when_freeing_it_would_not_help(
        self, agent: FakeAgent, monkeypatch: pytest.MonkeyPatch, case: str
    ) -> None:
        monkeypatch.setattr("cockpit.app.registry._HOLD_CHECK_SECONDS", 0.001)
        monkeypatch.setattr("cockpit.app.registry._HOLD_LIMIT", timedelta(0))
        sut = SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: NOW)

        async def scenario() -> tuple[int, int]:
            await waiting(sut, "a")
            await sut.send("a", "roda")
            use = ChatEntry(
                kind=EntryKind.TOOL_USE, text="x", at=NOW, tool="Bash", tool_use_id="t1"
            )
            await agent.listeners[-1].on_entry("a", use)
            await sut.send("a", "tudo bem?", now=case == "urgent")
            question = await asking(agent, "a", "ls") if case == "asking" else None
            if case == "paused":
                await sut.pause("a")
            await asyncio.sleep(0.02)
            backgrounds = agent.handles[0].backgrounds
            if question is not None:
                await sut.pause("a")
                await question
                await asyncio.sleep(0.01)
            return backgrounds, len(sut._making_room)

        assert run(scenario()) == (0, 0)

    def test_should_leave_the_message_queued_when_the_cli_refuses_the_background(
        self,
        agent: FakeAgent,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setattr("cockpit.app.registry._HOLD_CHECK_SECONDS", 0.001)
        monkeypatch.setattr("cockpit.app.registry._HOLD_LIMIT", timedelta(0))
        sut = SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: NOW)

        async def refuse() -> None:
            raise ConnectionError("cli gone")

        async def scenario() -> tuple[list[str], int]:
            await waiting(sut, "a")
            await sut.send("a", "roda")
            monkeypatch.setattr(agent.handles[0], "background", refuse)
            use = ChatEntry(
                kind=EntryKind.TOOL_USE, text="x", at=NOW, tool="Bash", tool_use_id="t1"
            )
            await agent.listeners[-1].on_entry("a", use)
            await sut.send("a", "tudo bem?")
            await asyncio.sleep(0.02)
            return [m.text for m in sut.get("a").queue], len(sut._making_room)

        assert run(scenario()) == (["tudo bem?"], 0)
        [record] = [r for r in caplog.records if "in front" in r.message]
        assert record.message == "session a kept its command in front"
        assert record.exc_info

    def test_should_refuse_the_background_without_a_live_cli(self, sut: SessionRegistry) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.pause("a")
            await sut.background("a")

        with pytest.raises(InvalidStateError) as error:
            run(scenario())

        assert error.value.args == (SessionStatus.PAUSED,)

    def test_should_list_the_mcp_servers_of_an_open_session(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        servers = [McpServer(name="jira", status=McpStatus.FAILED, error="401")]

        async def scenario() -> list[McpServer]:
            await waiting(sut, "a")
            agent.handles[0].servers = servers
            return await sut.mcp_servers("a")

        assert run(scenario()) == servers

    def test_should_list_no_mcp_servers_while_closed(self, sut: SessionRegistry) -> None:
        assert run(sut.mcp_servers("a")) == []

    def test_should_fail_to_list_mcp_servers_when_the_cli_refuses(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            agent.handles[0].refuse_settings = True
            with pytest.raises(SettingUnavailableError) as error:
                await sut.mcp_servers("a")
            assert error.value.args == ("a",)

        with caplog.at_level(logging.ERROR, logger="cockpit.app.registry"):
            run(scenario())

        assert [r.getMessage() for r in caplog.records] == [
            "session a could not list its MCP servers"
        ]

    def test_should_restart_an_open_session_on_a_new_cli(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            return await sut.restart("a")

        session = run(scenario())
        assert (session.status, session.last_activity) == (
            SessionStatus.WAITING,
            "Retomada. Sua vez.",
        )
        assert [h.closed for h in agent.handles] == [True, False]

    def test_should_log_which_session_refused(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            agent.handles[0].refuse_settings = True
            with pytest.raises(SettingUnavailableError):
                await sut.change_mode("a", PermissionMode.AUTO)

        with caplog.at_level(logging.ERROR, logger="cockpit.app.registry"):
            run(scenario())

        [record] = caplog.records
        assert record.getMessage() == "session a refused a setting"
        assert record.exc_info is not None

    def test_should_fail_for_unknown_session(self, sut: SessionRegistry) -> None:
        with pytest.raises(SessionNotFoundError):
            run(sut.change_mode("zz", PermissionMode.AUTO))


class TestCommands:
    def test_should_store_and_publish_new_commands(self, sut: SessionRegistry) -> None:
        async def scenario() -> int:
            queue = sut.subscribe()
            await sut.on_commands("a", ["compact", "review"])
            await sut.on_commands("a", ["compact", "review"])
            return queue.qsize()

        assert run(scenario()) == 1
        assert sut.get("a").commands == ["compact", "review"]

    def test_should_ignore_commands_of_unknown_session(self, sut: SessionRegistry) -> None:
        run(sut.on_commands("zz", ["compact"]))
        assert sut.get("a").commands == []

    def test_should_take_commands_from_the_live_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await agent.listeners[-1].on_commands("a", ["compact"])

        run(scenario())

        assert sut.get("a").commands == ["compact"]

    def test_should_drop_commands_from_a_stale_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            old = agent.listeners[-1]
            await sut.pause("a")
            await sut.resume("a")
            await old.on_commands("a", ["compact"])

        run(scenario())

        assert sut.get("a").commands == []


class TestContext:
    def test_should_store_and_publish_a_new_percent(self, sut: SessionRegistry) -> None:
        async def scenario() -> int:
            queue = sut.subscribe()
            await sut.on_context("a", 42)
            await sut.on_context("a", 42)
            return queue.qsize()

        assert run(scenario()) == 1
        assert sut.get("a").context_percent == 42

    def test_should_ignore_context_of_unknown_session(self, sut: SessionRegistry) -> None:
        run(sut.on_context("zz", 42))
        assert sut.get("a").context_percent is None

    def test_should_take_context_from_the_live_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await agent.listeners[-1].on_context("a", 7)

        run(scenario())

        assert sut.get("a").context_percent == 7

    def test_should_drop_context_from_a_stale_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            old = agent.listeners[-1]
            await sut.pause("a")
            await sut.resume("a")
            await old.on_context("a", 7)

        run(scenario())

        assert sut.get("a").context_percent is None


SHELL = BackgroundTask(id="t1", kind=TaskKind.SHELL, description="Testes", started_at=NOW)
AGENT = BackgroundTask(id="t2", kind=TaskKind.AGENT, description="Revisão", started_at=NOW)


class TestTasks:
    def test_should_list_tasks_as_they_start_and_publish_each(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> int:
            await waiting(sut, "a")
            queue = sut.subscribe()
            await agent.listeners[-1].on_task_started("a", SHELL)
            await agent.listeners[-1].on_task_started("a", AGENT)
            return queue.qsize()

        assert run(scenario()) == 2
        assert sut.get("a").tasks == [SHELL, AGENT]

    def test_should_not_list_a_task_twice(self, sut: SessionRegistry) -> None:
        async def scenario() -> None:
            await sut.on_task_started("a", SHELL)
            await sut.on_task_started("a", SHELL.model_copy(update={"description": "De novo"}))

        run(scenario())

        assert [t.description for t in sut.get("a").tasks] == ["De novo"]

    def test_should_drop_a_finished_task_and_publish(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> int:
            await waiting(sut, "a")
            await sut.on_task_started("a", SHELL)
            await sut.on_task_started("a", AGENT)
            queue = sut.subscribe()
            await agent.listeners[-1].on_task_done("a", "t1")
            await sut.on_task_done("a", "t1")
            return queue.qsize()

        assert run(scenario()) == 1
        assert sut.get("a").tasks == [AGENT]

    def test_should_ignore_tasks_of_unknown_session(self, sut: SessionRegistry) -> None:
        async def scenario() -> None:
            await sut.on_task_started("zz", SHELL)
            await sut.on_task_done("zz", "t1")

        run(scenario())

        assert sut.get("a").tasks == []

    def test_should_drop_tasks_from_a_stale_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            old = agent.listeners[-1]
            await sut.pause("a")
            await sut.resume("a")
            await sut.on_task_started("a", AGENT)
            await old.on_task_started("a", SHELL)
            await old.on_task_done("a", "t2")

        run(scenario())

        assert sut.get("a").tasks == [AGENT]

    def test_should_clear_tasks_when_paused(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.on_task_started("a", SHELL)
            return await sut.pause("a")

        assert run(scenario()).tasks == []

    def test_should_clear_tasks_when_the_session_crashes(self, sut: SessionRegistry) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.on_task_started("a", SHELL)
            await sut.on_crash("a", "caiu")

        run(scenario())

        assert sut.get("a").tasks == []

    def test_should_clear_tasks_left_by_a_previous_run(self, agent: FakeAgent) -> None:
        idle = saved("a").model_copy(
            update={"status": SessionStatus.WAITING, "tasks": [SHELL], "waiting_since": NOW}
        )

        sut = SessionRegistry(agent, InMemoryStore([idle, saved("b")]), lambda: NOW)

        assert (sut.get("a").status, sut.get("a").tasks) == (SessionStatus.WAITING, [])


class TestPauseResume:
    def test_should_deny_pending_with_pause_reason(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            await waiting(sut, "a")
            task = await asking(agent, "a", "ls")
            session = await sut.pause("a")
            return await task, session

        decision, session = run(scenario())

        assert decision == PermissionDecision(allow=False, message="Sessão pausada pelo usuário.")
        assert session.updated_at == NOW

    def test_should_stamp_resume(self, sut: SessionRegistry) -> None:
        session = run(waiting(sut, "a"))

        assert (session.waiting_since, session.updated_at) == (NOW, NOW)

    def test_should_drop_events_of_paused_process(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[ChatEntry]:
            await waiting(sut, "a")
            old = agent.listeners[-1]
            await sut.pause("a")
            await old.on_entry("a", entry("fantasma"))
            return sut.conversation("a")

        assert run(scenario()) == []

    def test_should_not_block_other_sessions_while_one_opens(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "b")
            agent.gate = asyncio.Event()
            opening = asyncio.create_task(sut.resume("a"))
            await asyncio.sleep(0)
            paused = await asyncio.wait_for(sut.pause("b"), 1)
            agent.gate.set()
            await opening
            return paused

        assert run(scenario()).status is SessionStatus.PAUSED

    def test_should_not_block_new_sessions_while_one_opens(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            agent.gate = asyncio.Event()
            opening = asyncio.create_task(sut.resume("a"))
            await asyncio.sleep(0)
            agent.gate = None
            created = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            assert opening.done() is False
            return created

        assert run(scenario()).status is SessionStatus.RUNNING


def terminal(sid: str, live: bool = False) -> Session:
    return saved(sid, claude=f"t-{sid}").model_copy(
        update={"origin": Origin.TERMINAL, "live_in_terminal": live}
    )


class TestArchiveAndRename:
    def test_should_pause_and_hide_an_open_session(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            return await sut.archive("a", archived=True)

        session = run(scenario())
        assert (session.archived, session.status) == (True, SessionStatus.PAUSED)
        assert sut.get("a").archived is True

    def test_should_bring_an_archived_session_back(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await sut.archive("a", archived=True)
            return await sut.archive("a", archived=False)

        assert run(scenario()).archived is False

    def test_should_unarchive_when_resumed(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await sut.archive("a", archived=True)
            return await sut.resume("a")

        assert run(scenario()).archived is False

    def test_should_rename_and_keep_the_name(self, agent: FakeAgent) -> None:
        store = InMemoryStore([saved("a")])
        sut = SessionRegistry(agent, store, lambda: NOW)
        assert sut.rename("a", "Webhook novo").title == "Webhook novo"
        assert store.load()[0].title == "Webhook novo"

    def test_should_pin_keep_it_and_publish(self, agent: FakeAgent) -> None:
        store = InMemoryStore([saved("a")])
        sut = SessionRegistry(agent, store, lambda: NOW)
        queue = sut.subscribe()
        assert sut.pin("a", pinned=True).pinned is True
        assert next_event(queue).session.pinned is True
        assert store.load()[0].pinned is True
        assert sut.pin("a", pinned=False).pinned is False

    def test_should_mark_seen_keep_it_and_publish(self, agent: FakeAgent) -> None:
        store = InMemoryStore([saved("a")])
        sut = SessionRegistry(agent, store, lambda: NOW)
        queue = sut.subscribe()
        assert sut.see("a").seen_at == NOW
        assert next_event(queue).session.seen_at == NOW
        assert store.load()[0].seen_at == NOW

    def test_should_adopt_a_terminal_session_to_rename_it(self, sut: SessionRegistry) -> None:
        sut.merge_terminal([terminal("t")])
        session = sut.rename("t", "Do terminal")
        assert session.origin is Origin.COCKPIT
        assert sut.merge_terminal([terminal("t")]) == []
        assert sut.get("t").title == "Do terminal"

    def test_should_adopt_a_terminal_session_to_pin_it(self, sut: SessionRegistry) -> None:
        sut.merge_terminal([terminal("t")])
        assert sut.pin("t", pinned=True).origin is Origin.COCKPIT
        assert sut.merge_terminal([terminal("t")]) == []

    def test_should_adopt_a_terminal_session_to_archive_it(self, sut: SessionRegistry) -> None:
        sut.merge_terminal([terminal("t")])
        assert run(sut.archive("t", archived=True)).archived is True
        assert sut.merge_terminal([terminal("t")]) == []

    def test_should_refuse_a_session_still_open_in_the_terminal(self, sut: SessionRegistry) -> None:
        sut.merge_terminal([terminal("t", live=True)])
        with pytest.raises(LiveInTerminalError):
            sut.rename("t", "x")
        with pytest.raises(LiveInTerminalError):
            run(sut.archive("t", archived=True))

    def test_should_refuse_an_unknown_session(self, sut: SessionRegistry) -> None:
        with pytest.raises(SessionNotFoundError):
            sut.rename("nope", "x")


class TestAgentEvents:
    def test_should_forward_turn_end_through_the_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.send("a", "oi")
            await agent.listeners[-1].on_turn_end("a", "c9", "Pronto")
            return sut.get("a")

        session = run(scenario())

        assert (session.claude_session_id, session.last_activity, session.updated_at) == (
            "c9",
            "Pronto",
            NOW,
        )

    def test_should_cut_long_summary_and_default_empty_one(self, sut: SessionRegistry) -> None:
        async def scenario() -> list[str]:
            out = []
            await waiting(sut, "a")
            for summary in ["x" * 200, ""]:
                await sut.send("a", "oi")
                await sut.on_turn_end("a", "c1", summary)
                out.append(sut.get("a").last_activity)
            return out

        assert run(scenario()) == ["x" * 120, "Terminou. Sua vez."]

    def test_should_forward_entry_through_the_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str]:
            await waiting(sut, "a")
            await agent.listeners[-1].on_entry("a", entry("via link"))
            return [e.text for e in sut.conversation("a")]

        assert run(scenario()) == ["via link"]

    def test_should_forward_crash_reason_and_log_it(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> tuple[PermissionDecision, Session]:
            await waiting(sut, "a")
            task = await asking(agent, "a", "ls")
            await agent.listeners[-1].on_crash("a", "boom")
            return await task, sut.get("a")

        with caplog.at_level(logging.INFO):
            decision, session = run(scenario())

        assert decision == PermissionDecision(allow=False, message="A sessão caiu.")
        assert (session.error, session.updated_at) == ("boom", NOW)
        assert ("ERROR", "session a crashed: boom") in [
            (r.levelname, r.getMessage()) for r in caplog.records
        ]

    def test_should_refuse_permission_for_closed_or_unknown_session(
        self, sut: SessionRegistry
    ) -> None:
        async def scenario() -> list[PermissionDecision]:
            return [
                await sut.on_permission("a", "Bash", {"command": "ls"}),
                await sut.on_permission("zz", "Bash", {"command": "ls"}),
            ]

        assert run(scenario()) == [CLOSED, CLOSED]

    def test_should_refuse_queued_permission_once_paused(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> PermissionDecision:
            await waiting(sut, "a")
            await asking(agent, "a", "ls")
            queued = await asking(agent, "a", "pwd")
            await sut.pause("a")
            return await queued

        assert run(scenario()) == CLOSED

    def test_should_refuse_permission_from_stale_link(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> PermissionDecision:
            await waiting(sut, "a")
            old = agent.listeners[-1]
            await sut.pause("a")
            await waiting(sut, "a")
            return await old.on_permission("a", "Bash", {"command": "ls"})

        assert run(scenario()) == CLOSED

    def test_should_ask_in_parallel_across_sessions(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str | None]:
            await waiting(sut, "a")
            await asking(agent, "a", "ls")
            await waiting(sut, "b")
            await asking(agent, "b", "pwd")
            return [p.summary if (p := sut.get(s).pending) else None for s in ("a", "b")]

        assert run(scenario()) == ["ls", "pwd"]

    def test_should_stamp_permission_request(self, sut: SessionRegistry, agent: FakeAgent) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await asking(agent, "a", "ls")
            return sut.get("a")

        session = run(scenario())

        assert (session.waiting_since, session.updated_at) == (NOW, NOW)


class TestSessionId:
    def test_should_ignore_unknown_session(self, sut: SessionRegistry) -> None:
        run(sut.on_session_id("zz", "c-x"))

        assert [s.claude_session_id for s in sut.all()] == ["c1", "c1"]


ASKING = PermissionRequest(id="r1", tool="Bash", summary="ls", dangerous=False)


class TestRestart:
    @pytest.fixture
    def store(self) -> InMemoryStore:
        def left(
            sid: str, status: SessionStatus, pending: PermissionRequest | None = None
        ) -> Session:
            at = NOW - timedelta(minutes=5)
            update = {"status": status, "waiting_since": at, "last_activity": "Pronto"}
            return saved(sid).model_copy(update=update | {"pending": pending})

        return InMemoryStore(
            [
                left("idle", SessionStatus.WAITING),
                left("asking", SessionStatus.WAITING, ASKING),
                left("busy", SessionStatus.RUNNING),
                left("broken", SessionStatus.CRASHED),
            ]
        )

    @pytest.fixture
    def sut(self, agent: FakeAgent, store: InMemoryStore) -> SessionRegistry:
        return SessionRegistry(agent, store, lambda: LATER)

    def test_should_keep_waiting_on_the_user(
        self, sut: SessionRegistry, store: InMemoryStore
    ) -> None:
        session = sut.get("idle")

        assert (session.status, session.last_activity, session.waiting_since) == (
            SessionStatus.WAITING,
            "Pronto",
            NOW - timedelta(minutes=5),
        )
        assert store.load()[0].status is SessionStatus.WAITING

    @pytest.mark.parametrize("sid", ["asking", "busy", "broken"])
    def test_should_pause_what_the_restart_cut(
        self, sut: SessionRegistry, store: InMemoryStore, sid: str
    ) -> None:
        session = sut.get(sid)

        assert (session.status, session.pending, session.updated_at) == (
            SessionStatus.PAUSED,
            None,
            LATER,
        )
        assert next(s for s in store.load() if s.id == sid).status is SessionStatus.PAUSED

    def test_should_reopen_the_cli_on_the_next_message(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await sut.send("idle", "segue")
            return await sut.send("idle", "e mais")

        session = run(scenario())

        assert session.status is SessionStatus.RUNNING
        assert [s.id for s in agent.opened] == ["idle"]
        assert agent.handles[0].sent == ["segue", "e mais"]

    def test_should_open_once_for_messages_sent_together(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await asyncio.gather(sut.send("idle", "um"), sut.send("idle", "dois"))

        run(scenario())

        assert [s.id for s in agent.opened] == ["idle"]
        assert sorted(agent.handles[0].sent) == ["dois", "um"]

    def test_should_crash_with_reason_when_the_cli_cannot_reopen(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        agent.fail_open = True

        with pytest.raises(InvalidStateError) as error:
            run(sut.send("idle", "segue"))

        assert error.value.args == (SessionStatus.CRASHED,)
        assert sut.get("idle").error == "Não deu para abrir o Claude Code."

    def test_should_not_retry_the_open_for_a_message_queued_behind_a_failed_one(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        tries: list[str] = []
        real = agent.open

        async def counting(session: Session, listener: Any) -> Any:  # noqa: ANN401
            tries.append(session.id)
            return await real(session, listener)

        agent.open = counting  # type: ignore[method-assign]
        agent.fail_open = True
        agent.gate = asyncio.Event()

        async def scenario() -> tuple[Session | BaseException, Session | BaseException]:
            first = asyncio.create_task(sut.send("idle", "um"))
            second = asyncio.create_task(sut.send("idle", "dois"))
            await asyncio.sleep(0)
            assert agent.gate is not None
            agent.gate.set()
            return await asyncio.gather(first, second, return_exceptions=True)

        results = run(scenario())

        assert tries == ["idle"]
        assert all(isinstance(r, InvalidStateError) for r in results)
        assert sut.get("idle").status is SessionStatus.CRASHED

    @pytest.mark.parametrize("sid", ["asking", "busy"])
    def test_should_not_reopen_a_paused_one(
        self, sut: SessionRegistry, agent: FakeAgent, sid: str
    ) -> None:
        with pytest.raises(InvalidStateError):
            run(sut.send(sid, "oi"))

        assert agent.opened == []


class TestReattach:
    TASK = BackgroundTask(id="t1", kind=TaskKind.SHELL, description="npm run dev", started_at=NOW)

    @pytest.fixture
    def store(self) -> InMemoryStore:
        def left(sid: str, status: SessionStatus, **over: object) -> Session:
            at = NOW - timedelta(minutes=5)
            update = {"status": status, "waiting_since": at, "tasks": [self.TASK]}
            return saved(sid).model_copy(update=update | over)

        return InMemoryStore(
            [
                left("idle", SessionStatus.WAITING),
                left("asking", SessionStatus.WAITING, pending=ASKING),
                left("busy", SessionStatus.RUNNING),
                left("gone", SessionStatus.RUNNING),
                left("stopped", SessionStatus.PAUSED),
            ]
        )

    @pytest.fixture
    def sut(self, agent: FakeAgent, store: InMemoryStore) -> SessionRegistry:
        alive = {"idle", "asking", "busy", "stopped", "unknown"}
        return SessionRegistry(agent, store, lambda: LATER, alive=alive)

    def test_should_keep_a_session_whose_cli_outlived_the_restart(
        self, sut: SessionRegistry
    ) -> None:
        busy = sut.get("busy")
        assert (busy.status, busy.tasks) == (SessionStatus.RUNNING, [self.TASK])
        assert sut.get("idle").status is SessionStatus.WAITING

    def test_should_drop_a_question_the_cli_will_ask_again(
        self, sut: SessionRegistry, store: InMemoryStore
    ) -> None:
        asking = sut.get("asking")
        assert (asking.status, asking.pending, asking.waiting_since) == (
            SessionStatus.RUNNING,
            None,
            None,
        )
        assert next(s for s in store.load() if s.id == "asking").pending is None

    def test_should_pause_one_whose_cli_died(self, sut: SessionRegistry) -> None:
        gone = sut.get("gone")
        assert (gone.status, gone.tasks) == (SessionStatus.PAUSED, [])

    def test_should_connect_again_once_to_each_live_cli(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await sut.reattach()
            await sut.reattach()

        run(scenario())

        assert sorted(s.id for s in agent.opened) == ["asking", "busy", "idle"]

    def test_should_still_reconnect_the_rest_after_one_already_open(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            sut._handles["asking"] = FakeHandle()
            await sut.reattach()

        run(scenario())

        assert sorted(s.id for s in agent.opened) == ["busy", "idle"]

    def test_should_not_reconnect_one_paused_meanwhile(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> None:
            await sut.pause("busy")
            await sut.reattach()

        run(scenario())

        assert "busy" not in [s.id for s in agent.opened]

    def test_should_crash_one_that_cannot_reconnect(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        agent.fail_open = True
        run(sut.reattach())
        assert sut.get("busy").status is SessionStatus.CRASHED


class TestOpenFailures:
    def test_should_crash_with_reason_and_log_when_open_fails(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        agent.fail_open = True

        with caplog.at_level(logging.INFO):
            session = run(sut.resume("a"))

        assert session.error == "Não deu para abrir o Claude Code."
        assert ("ERROR", "could not open session a") in [
            (r.levelname, r.getMessage()) for r in caplog.records if r.exc_info
        ]

    def test_should_log_a_failed_close_and_still_pause(
        self, sut: SessionRegistry, agent: FakeAgent, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")

            async def broken() -> None:
                raise ConnectionError("gone")

            agent.handles[-1].close = broken  # type: ignore[method-assign]
            return await sut.pause("a")

        with caplog.at_level(logging.INFO):
            session = run(scenario())

        assert session.status is SessionStatus.PAUSED
        assert ("WARNING", "closing an agent handle failed") in [
            (r.levelname, r.getMessage()) for r in caplog.records if r.exc_info
        ]


class TestCreateSessionDetails:
    def test_should_name_the_missing_folder(self, sut: SessionRegistry) -> None:
        with pytest.raises(InvalidFolderError) as error:
            run(CreateSession(sut)("/nao/existe", Account.WORK, "Oi"))

        assert error.value.args == ("/nao/existe",)

    def test_should_use_short_id_and_folder_name_for_blank_prompt(
        self, sut: SessionRegistry, tmp_path: Path
    ) -> None:
        session = run(CreateSession(sut)(str(tmp_path), Account.WORK, "   "))

        assert len(session.id) == 12
        assert session.title == tmp_path.name

    def test_should_return_the_same_session_for_a_repeated_request(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        create = CreateSession(sut)

        async def scenario() -> list[Session]:
            agent.gate = asyncio.Event()
            # Both arrive while the CLI starts: a double click, or a retry after a cut connection.
            both = asyncio.gather(
                create(str(tmp_path), Account.WORK, "Oi", request_id="r1"),
                create(str(tmp_path), Account.WORK, "Oi", request_id="r1"),
            )
            await asyncio.sleep(0)
            agent.gate.set()
            return [*await both, await create(str(tmp_path), Account.WORK, "Oi", request_id="r1")]

        sessions = run(scenario())

        assert len({s.id for s in sessions}) == 1
        assert len(agent.opened) == 1
        assert agent.handles[0].sent == ["Oi"]


class TestSlowStart:
    @pytest.fixture(autouse=True)
    def short_wait(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("cockpit.app.registry._START_WAIT_SECONDS", 0.01)

    def test_should_show_the_session_before_the_cli_starts(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> tuple[Session, bool]:
            agent.gate = asyncio.Event()
            queue = sut.subscribe()
            session = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            announced = not queue.empty()
            agent.gate.set()
            while not agent.handles or not agent.handles[0].sent:
                await asyncio.sleep(0)
            return session, announced

        session, announced = run(scenario())

        assert announced
        assert sut.get(session.id).status is SessionStatus.RUNNING
        assert agent.handles[0].sent == ["Oi"]
        assert uuid.UUID(agent.handles[0].ids[0])
        assert agent.handles[0].settings == []

    def test_should_give_the_cli_the_settings_changed_while_it_starts(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> None:
            agent.gate = asyncio.Event()
            session = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            await sut.change_mode(session.id, PermissionMode.PLAN)
            await sut.change_model(session.id, ModelChoice.HAIKU)
            await sut.change_effort(session.id, Effort.MAX)
            agent.gate.set()
            while not agent.handles or not agent.handles[0].sent:
                await asyncio.sleep(0)

        run(scenario())

        assert agent.handles[0].settings == [PermissionMode.PLAN, ModelChoice.HAIKU, Effort.MAX]
        assert agent.handles[0].sent == ["Oi"]

    def test_should_still_send_the_first_message_when_the_cli_refuses_a_setting(
        self,
        sut: SessionRegistry,
        agent: FakeAgent,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def refuse(*_: object) -> None:
            raise ConnectionError("cli gone")

        monkeypatch.setattr(FakeHandle, "set_model", refuse)

        async def scenario() -> str:
            agent.gate = asyncio.Event()
            session = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            await sut.change_model(session.id, ModelChoice.HAIKU)
            await sut.change_effort(session.id, Effort.MAX)
            agent.gate.set()
            while not agent.handles or not agent.handles[0].sent:
                await asyncio.sleep(0)
            return session.id

        with caplog.at_level(logging.ERROR, logger="cockpit.app.registry"):
            session_id = run(scenario())

        assert agent.handles[0].settings == [Effort.MAX]
        assert agent.handles[0].sent == ["Oi"]
        assert [r.getMessage() for r in caplog.records] == [
            f"session {session_id} refused a setting"
        ]

    def test_should_log_a_start_that_fails_after_answering(
        self,
        sut: SessionRegistry,
        agent: FakeAgent,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def broken(*_: object) -> bool:
            raise RuntimeError("boom")

        monkeypatch.setattr(sut, "_deliver", broken)

        async def scenario() -> str:
            agent.gate = asyncio.Event()
            session = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            agent.gate.set()
            while not caplog.records:
                await asyncio.sleep(0)
            return session.id

        with caplog.at_level(logging.ERROR, logger="cockpit.app.registry"):
            session_id = run(asyncio.wait_for(scenario(), 1))

        [record] = caplog.records
        assert record.getMessage() == f"session {session_id} did not start"
        assert record.exc_info is not None
        assert isinstance(record.exc_info[1], RuntimeError)

    def test_should_send_the_first_message_before_one_sent_while_starting(
        self,
        sut: SessionRegistry,
        agent: FakeAgent,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        real = FakeHandle.set_model

        async def round_trip(handle: FakeHandle, model: ModelChoice | None) -> None:
            # A real CLI answers a setting later, which gives a waiting message room to slip in.
            await asyncio.sleep(0)
            await real(handle, model)

        monkeypatch.setattr(FakeHandle, "set_model", round_trip)

        async def scenario() -> None:
            agent.gate = asyncio.Event()
            session = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            await sut.change_model(session.id, ModelChoice.HAIKU)
            sending = asyncio.create_task(sut.send(session.id, "E mais isto"))
            await asyncio.sleep(0)
            agent.gate.set()
            await sending

        run(scenario())

        assert len(agent.opened) == 1
        assert agent.handles[0].sent == ["Oi", "E mais isto"]

    def test_should_close_the_cli_of_a_session_paused_while_it_starts(
        self, sut: SessionRegistry, agent: FakeAgent, tmp_path: Path
    ) -> None:
        async def scenario() -> Session:
            agent.gate = asyncio.Event()
            session = await asyncio.wait_for(
                CreateSession(sut)(str(tmp_path), Account.WORK, "Oi"), 1
            )
            pausing = asyncio.create_task(sut.pause(session.id))
            await asyncio.sleep(0)
            agent.gate.set()
            return await pausing

        assert run(scenario()).status is SessionStatus.PAUSED
        assert agent.handles[0].closed


class TestCreateIsolated:
    def test_should_start_in_a_new_worktree_named_after_the_task(
        self, sut: SessionRegistry, tmp_path: Path
    ) -> None:
        workspace = FakeWorkspace()
        session = run(
            CreateSession(sut, workspace)(
                str(tmp_path), Account.WORK, "Corrige o Webhook de pagamentos!", isolated=True
            )
        )
        [(cwd, name)] = workspace.worktrees
        assert cwd == str(tmp_path.resolve())
        assert name == f"corrige-o-webhook-de-pagamentos-{session.id[:6]}"
        assert session.cwd == f"{tmp_path.resolve()}/.claude/worktrees/{name}"

    def test_should_name_a_worktree_with_no_usable_text(
        self, sut: SessionRegistry, tmp_path: Path
    ) -> None:
        workspace = FakeWorkspace()
        session = run(
            CreateSession(sut, workspace)(
                str(tmp_path), Account.WORK, "Oi", title="!!!", isolated=True
            )
        )
        assert workspace.worktrees[0][1] == f"sessao-{session.id[:6]}"

    def test_should_not_touch_git_without_isolation(
        self, sut: SessionRegistry, tmp_path: Path
    ) -> None:
        workspace = FakeWorkspace()
        run(CreateSession(sut, workspace)(str(tmp_path), Account.WORK, "Oi"))
        assert workspace.worktrees == []

    def test_should_refuse_isolation_without_git(
        self, sut: SessionRegistry, tmp_path: Path
    ) -> None:
        with pytest.raises(NotARepoError, match=str(tmp_path.resolve())):
            run(CreateSession(sut)(str(tmp_path), Account.WORK, "Oi", isolated=True))
        assert sut.all() == [s for s in sut.all() if s.cwd != str(tmp_path)]

    def test_should_create_no_session_when_the_worktree_fails(
        self, sut: SessionRegistry, tmp_path: Path
    ) -> None:
        before = len(sut.all())
        workspace = FakeWorkspace(worktree_error=WorktreeUnavailableError("x"))
        with pytest.raises(WorktreeUnavailableError):
            run(CreateSession(sut, workspace)(str(tmp_path), Account.WORK, "Oi", isolated=True))
        assert len(sut.all()) == before


class TestSlug:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Corrige o Webhook!", "corrige-o-webhook"),
            ("Ação de cobrança — São Paulo", "acao-de-cobranca-sao-paulo"),
            ("--já--", "ja"),
            ("x" * 39 + " y", "x" * 39),
            ("🤖", ""),
            ("!" + "x" * 40, "x" * 40),
        ],
    )
    def test_should_make_a_branch_safe_name(self, text: str, expected: str) -> None:
        assert slug(text) == expected


class TestNotifications:
    @pytest.fixture
    def notifier(self) -> FakeNotifier:
        return FakeNotifier()

    @pytest.fixture
    def sut(self, agent: FakeAgent, notifier: FakeNotifier) -> SessionRegistry:
        return SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: NOW, notifier)

    @staticmethod
    async def settle() -> None:
        for _ in range(3):
            await asyncio.sleep(0)

    def test_should_tell_when_the_turn_ends(
        self, sut: SessionRegistry, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.send("a", "oi")
            await sut.on_turn_end("a", "c1", "Pronto, testes verdes")
            await self.settle()

        run(scenario())

        title = sut.get("a").title
        assert notifier.sent == [
            Notification(title=title, body="Pronto, testes verdes", url="/sessoes/a", tag="a")
        ]

    def test_should_not_repeat_when_the_turn_was_not_running(
        self, sut: SessionRegistry, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.on_turn_end("a", "c1", "de novo")
            await self.settle()

        run(scenario())

        assert notifier.sent == []

    def test_should_tell_when_it_asks_permission(
        self, sut: SessionRegistry, agent: FakeAgent, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            ask = await asking(agent, "a", "rm -rf build")
            await self.settle()
            ask.cancel()

        run(scenario())

        assert [n.body for n in notifier.sent] == ["Pede permissão: rm -rf build"]

    def test_should_tell_when_it_crashes(
        self, sut: SessionRegistry, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.on_crash("a", "boom")
            await self.settle()

        run(scenario())

        assert [(n.body, n.tag) for n in notifier.sent] == [("A sessão caiu.", "a")]

    def test_should_tell_when_a_plan_is_ready(
        self, sut: SessionRegistry, agent: FakeAgent, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            ask = await planning(agent, "a")
            await self.settle()
            ask.cancel()

        run(scenario())

        assert [n.body for n in notifier.sent] == ["Plano pronto para aprovar"]

    def test_should_tell_when_it_asks_a_question(
        self, sut: SessionRegistry, agent: FakeAgent, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            ask = await questioning(agent, "a")
            await self.settle()
            ask.cancel()

        run(scenario())

        assert [n.body for n in notifier.sent] == ["Pergunta: Qual banco?"]


class TestHandoff:
    def test_should_keep_the_verdict_that_closed_the_turn(self, sut: SessionRegistry) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.send("a", "oi")
            await sut.on_turn_end("a", "c1", "Feito.\n**Pronto?** Sim.\n**Você precisa:** mergear")

        run(scenario())

        assert sut.get("a").handoff == Handoff(ready=True, note="", todo=["mergear"])

    def test_should_drop_an_old_verdict_when_the_next_turn_has_none(
        self, sut: SessionRegistry
    ) -> None:
        async def scenario() -> None:
            await waiting(sut, "a")
            await sut.on_turn_end("a", "c1", "**Pronto?** Sim.")
            await sut.on_turn_end("a", "c1", "Só uma resposta curta.")

        run(scenario())

        assert sut.get("a").handoff is None


class TestQueuedTurns:
    """The real CLI answers a message sent mid-turn as a turn of its own, with its own result."""

    @pytest.fixture
    def notifier(self) -> FakeNotifier:
        return FakeNotifier()

    @pytest.fixture
    def sut(self, agent: FakeAgent, notifier: FakeNotifier) -> SessionRegistry:
        return SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: NOW, notifier)

    def test_should_hand_back_on_turn_end_even_with_messages_sent_while_running(
        self, sut: SessionRegistry, notifier: FakeNotifier
    ) -> None:
        async def scenario() -> SessionStatus:
            await waiting(sut, "a")
            await sut.send("a", "texto sobre café")
            await sut.send("a", "depois diga BANANA")
            await sut.on_turn_end("a", "c1", "BANANA")
            await TestNotifications.settle()
            return sut.get("a").status

        assert run(scenario()) is SessionStatus.WAITING
        assert [n.body for n in notifier.sent] == ["BANANA"]

    def test_should_hand_back_after_an_interrupt_with_messages_sent(
        self, sut: SessionRegistry
    ) -> None:
        async def scenario() -> Session:
            await waiting(sut, "a")
            await sut.send("a", "primeira")
            await sut.send("a", "segunda")
            await sut.interrupt("a")
            await sut.on_turn_end("a", "c1", "Interrompido")
            return sut.get("a")

        assert run(scenario()).status is SessionStatus.WAITING


def drain(queue: "asyncio.Queue[SessionEvent | TextEvent]") -> list[SessionEvent]:
    events: list[SessionEvent] = []
    while not queue.empty():
        if isinstance(event := queue.get_nowait(), SessionEvent):
            events.append(event)
    return events


class TestRemove:
    def test_should_remove_a_paused_session_for_good_and_publish_it(
        self, agent: FakeAgent, tmp_path: Path
    ) -> None:
        store = InMemoryStore([saved("a"), saved("b")])
        attachments = FolderAttachments(tmp_path / "anexos")
        attachments.save("a", "nota.txt", b"oi")
        attachments.save("b", "nota.txt", b"oi")
        sut = SessionRegistry(agent, store, lambda: NOW, attachments=attachments)
        queue = sut.subscribe()

        assert run(sut.remove("a")).id == "a"

        event = next_event(queue)
        assert (event.session.id, event.removed) == ("a", True)
        assert [s.id for s in store.load()] == ["b"]
        assert [s.id for s in sut.all()] == ["b"]
        assert not (tmp_path / "anexos" / "a").exists()
        assert (tmp_path / "anexos" / "b").is_dir()
        with pytest.raises(SessionNotFoundError):
            sut.get("a")

    def test_should_close_an_open_session_and_then_remove_it(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[SessionEvent]:
            await waiting(sut, "a")
            queue = sut.subscribe()
            await sut.remove("a")
            return drain(queue)

        events = run(scenario())
        assert agent.handles[0].closed is True
        assert [(e.session.status, e.removed) for e in events] == [
            (SessionStatus.PAUSED, False),
            (SessionStatus.PAUSED, True),
        ]
        with pytest.raises(SessionNotFoundError):
            sut.get("a")

    def test_should_refuse_a_session_still_open_in_the_terminal(self, sut: SessionRegistry) -> None:
        sut.merge_terminal([terminal("t", live=True)])
        with pytest.raises(LiveInTerminalError) as error:
            run(sut.remove("t"))
        assert error.value.args == ("t",)
        assert sut.get("t").id == "t"

    def test_should_let_a_resume_in_flight_finish_and_then_close_it(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        agent.gate = asyncio.Event()

        async def scenario() -> None:
            resuming = asyncio.create_task(sut.resume("a"))
            await asyncio.sleep(0)
            removing = asyncio.create_task(sut.remove("a"))
            await asyncio.sleep(0)
            agent.gate.set()  # type: ignore[union-attr]
            await resuming
            await removing

        run(scenario())
        assert agent.handles[0].closed is True
        with pytest.raises(SessionNotFoundError):
            sut.get("a")

    def test_should_remove_a_closed_terminal_session(self, sut: SessionRegistry) -> None:
        sut.merge_terminal([terminal("t")])
        assert run(sut.remove("t")).id == "t"
        with pytest.raises(SessionNotFoundError):
            sut.get("t")

    def test_should_say_an_unknown_session_is_gone(self, sut: SessionRegistry) -> None:
        with pytest.raises(SessionNotFoundError):
            run(sut.remove("nope"))
