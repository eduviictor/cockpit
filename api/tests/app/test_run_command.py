import asyncio
import uuid
from collections.abc import Coroutine
from typing import Any

import pytest
from fakes import NOW, FakeAgent, FakeNotifier, FakeShell, InMemoryStore, next_event

from cockpit.app.registry import SessionEvent, SessionRegistry
from cockpit.core.errors import InvalidStateError, SessionNotFoundError
from cockpit.core.models import (
    COMMAND_REVIEW,
    Account,
    ChatEntry,
    EntryKind,
    Session,
    SessionStatus,
)

LS = "<bash-input>ls</bash-input>\n<bash-stdout>ok\n\n[código de saída: 0]</bash-stdout>"


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def saved(sid: str) -> Session:
    return Session(
        id=sid,
        title=sid,
        cwd="/srv/project",
        account=Account.PERSONAL,
        status=SessionStatus.PAUSED,
        claude_session_id="c1",
        created_at=NOW,
        updated_at=NOW,
    )


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


def last(sut: SessionRegistry, sid: str = "a") -> ChatEntry:
    return sut.conversation(sid)[-1]


@pytest.fixture
def agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def shell() -> FakeShell:
    return FakeShell()


@pytest.fixture
def sut(agent: FakeAgent, shell: FakeShell) -> SessionRegistry:
    return SessionRegistry(agent, InMemoryStore([saved("a"), saved("b")]), lambda: NOW, shell=shell)


class TestRunCommand:
    def test_should_run_in_the_session_folder_and_show_what_it_printed(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.prints = ["um\n", "dois\n"]
        shell.code = 3

        async def scenario() -> ChatEntry:
            await sut.resume("a")
            await sut.run_command("a", "  npm test  ")
            await settle()
            return last(sut)

        shown = run(scenario())
        assert shell.ran == [("npm test", "/srv/project")]
        assert (shown.kind, shown.text, shown.detail) == (
            EntryKind.COMMAND,
            "npm test",
            "um\ndois\n",
        )
        assert shown.run is not None
        assert (shown.run.running, shown.run.exit_code, shown.run.stopped) == (False, 3, False)

    def test_should_hand_a_finished_command_to_claude_right_away(
        self, sut: SessionRegistry, agent: FakeAgent, shell: FakeShell
    ) -> None:
        shell.prints = ["ok\n"]

        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.run_command("a", "ls")
            await settle()
            await sut.on_turn_end("a", "c1", "pronto")
            await sut.send("a", "de novo")
            return agent.handles[0].sent

        assert run(scenario()) == [f"{LS}\n\n{COMMAND_REVIEW}", "de novo"]
        said = [e.text for e in sut.conversation("a") if e.kind is EntryKind.USER]
        assert said == ["de novo"]

    def test_should_start_claude_s_turn_to_look_at_it(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> Session:
            await sut.resume("a")
            await sut.run_command("a", "ls")
            await settle()
            return sut.get("a")

        session = run(scenario())
        assert (session.status, session.turn_started_at) == (SessionStatus.RUNNING, NOW)
        assert uuid.UUID(agent.handles[0].ids[0])

    def test_should_hand_over_even_when_paused_while_sending(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str]:
            await sut.resume("a")
            agent.handles[0].gate = asyncio.Event()
            await sut.run_command("a", "ls")
            await settle()
            await sut.pause("a")
            # The CLI is closed by now: the send in flight fails instead of hanging.
            agent.handles[0].gate.set()
            await settle()
            await sut.resume("a")
            await sut.send("a", "de novo")
            return agent.handles[-1].sent

        assert run(scenario())[-1].endswith("[código de saída: 0]</bash-stdout>\n\nde novo")

    def test_should_say_its_your_turn_only_after_looking_at_a_command(
        self, agent: FakeAgent, shell: FakeShell
    ) -> None:
        notifier = FakeNotifier()
        sut = SessionRegistry(
            agent, InMemoryStore([saved("a")]), lambda: NOW, notifier, shell=shell
        )

        async def scenario() -> list[int]:
            await sut.resume("a")
            await sut.send("a", "trabalha")
            await sut.run_command("a", "ls")
            await settle()
            await sut.on_turn_end("a", "c1", "pronto")
            during = len(notifier.sent)
            await sut.on_turn_end("a", "c1", "analisei")
            await settle()
            return [during, len(notifier.sent)]

        assert run(scenario()) == [0, 1]

    def test_should_hand_over_at_the_end_of_a_busy_turn(
        self, sut: SessionRegistry, agent: FakeAgent, shell: FakeShell
    ) -> None:
        shell.prints = ["ok\n"]

        async def scenario() -> tuple[list[str], SessionStatus]:
            await sut.resume("a")
            await sut.send("a", "trabalha")
            await sut.run_command("a", "ls")
            await settle()
            before = list(agent.handles[0].sent)
            await sut.on_turn_end("a", "c1", "pronto")
            return [*before, "|", *agent.handles[0].sent[len(before) :]], sut.get("a").status

        sent, status = run(scenario())
        assert sent == ["trabalha", "|", f"{LS}\n\n{COMMAND_REVIEW}"]
        assert status is SessionStatus.RUNNING

    @pytest.mark.parametrize(
        ("code", "outcome"), [(0, "[código de saída: 0]"), (2, "[código de saída: 2]")]
    )
    def test_should_say_how_the_command_ended(
        self, sut: SessionRegistry, agent: FakeAgent, shell: FakeShell, code: int, outcome: str
    ) -> None:
        shell.code = code

        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.run_command("a", "true")
            await settle()
            return agent.handles[0].sent

        assert run(scenario()) == [
            f"<bash-input>true</bash-input>\n<bash-stdout>\n{outcome}</bash-stdout>\n\n{COMMAND_REVIEW}"
        ]

    def test_should_say_it_was_cut_short(
        self, sut: SessionRegistry, agent: FakeAgent, shell: FakeShell
    ) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            await sut.stop_command("a", last(sut).run.id)  # type: ignore[union-attr]
            await settle()
            return agent.handles[0].sent

        assert run(scenario()) == [
            "<bash-input>npm run dev</bash-input>\n<bash-stdout>\n[interrompido]</bash-stdout>"
            f"\n\n{COMMAND_REVIEW}"
        ]

    def test_should_keep_a_running_command_out_of_the_next_message(
        self, sut: SessionRegistry, agent: FakeAgent, shell: FakeShell
    ) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            await sut.send("a", "olha")
            return agent.handles[0].sent

        assert run(scenario()) == ["olha"]

    def test_should_stop_a_running_command(self, sut: SessionRegistry, shell: FakeShell) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> ChatEntry:
            await sut.resume("a")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            run_id = last(sut).run.id  # type: ignore[union-attr]
            await sut.stop_command("a", run_id)
            await settle()
            return last(sut).model_copy(deep=True)

        stopped = run(scenario()).run
        assert stopped is not None
        assert (stopped.running, stopped.stopped, stopped.exit_code) == (False, True, None)

    def test_should_ignore_stopping_what_is_not_running(self, sut: SessionRegistry) -> None:
        async def scenario() -> Session:
            await sut.resume("a")
            return await sut.stop_command("a", "nope")

        assert run(scenario()).id == "a"

    def test_should_say_when_the_command_cannot_start(
        self, sut: SessionRegistry, shell: FakeShell, caplog: pytest.LogCaptureFixture
    ) -> None:
        shell.error = FileNotFoundError("/srv/project")

        async def scenario() -> ChatEntry:
            await sut.resume("a")
            await sut.run_command("a", "ls")
            await settle()
            return last(sut)

        shown = run(scenario())
        assert shown.detail == "Não deu para rodar o comando nesta pasta."
        assert shown.run is not None
        assert (shown.run.running, shown.run.exit_code) == (False, 127)
        assert [r.getMessage() for r in caplog.records] == [
            "could not run a command in /srv/project"
        ]

    def test_should_keep_only_the_end_of_a_long_output(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.prints = ["a" * 20_000, "b" * 20_000]

        async def scenario() -> str | None:
            await sut.resume("a")
            await sut.run_command("a", "cat big")
            await settle()
            return last(sut).detail

        assert run(scenario()) == "a" * 10_000 + "b" * 20_000

    def test_should_send_a_chatty_output_out_in_few_updates(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.prints = [f"linha {n}\n" for n in range(50)]

        async def scenario() -> list[SessionEvent]:
            await sut.resume("a")
            events = sut.subscribe()
            await sut.run_command("a", "yes")
            await settle()
            return [next_event(events) for _ in range(events.qsize())]

        updates = [e.entry for e in run(scenario()) if e.entry is not None]
        assert len(updates) == 3
        assert [u.run.running for u in updates if u.run] == [True, True, False]
        assert updates[-1].detail == "".join(shell.prints)
        # Each update is what was printed then, not a view of what came later.
        assert [u.detail for u in updates[:2]] == ["", "linha 0\n"]

    def test_should_show_output_that_comes_before_a_silence(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.prints = ["compilando\n", "pronto\n"]
        shell.gate = asyncio.Event()

        async def scenario() -> list[str | None]:
            await sut.resume("a")
            events = sut.subscribe()
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            await asyncio.sleep(0.4)
            updates = [next_event(events).entry for _ in range(events.qsize())]
            shell.gate.set()  # type: ignore[union-attr]
            return [u.detail for u in updates if u is not None]

        assert run(scenario()) == ["", "compilando\n", "compilando\npronto\n"]

    def test_should_not_stop_a_command_of_another_session(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> bool:
            await sut.resume("a")
            await sut.resume("b")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            await sut.stop_command("b", last(sut).run.id)  # type: ignore[union-attr]
            await settle()
            running = last(sut).run.running  # type: ignore[union-attr]
            shell.gate.set()  # type: ignore[union-attr]
            return running

        assert run(scenario()) is True

    def test_should_stop_the_commands_when_the_session_pauses(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> tuple[bool, bool]:
            await sut.resume("a")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            await sut.pause("a")
            await settle()
            # Read before asyncio.run ends: it cancels whatever is left.
            stopped = last(sut).run
            return stopped.running, stopped.stopped  # type: ignore[union-attr]

        assert run(scenario()) == (False, True)

    def test_should_stop_the_commands_when_the_session_crashes(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> bool:
            await sut.resume("a")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            await sut.on_crash("a", "caiu")
            await settle()
            return last(sut).run.stopped  # type: ignore[union-attr]

        assert run(scenario()) is True

    def test_should_keep_the_output_when_it_does_not_reach_claude(
        self, sut: SessionRegistry, agent: FakeAgent, shell: FakeShell
    ) -> None:
        shell.prints = ["ok\n"]

        async def scenario() -> list[str]:
            await sut.resume("a")
            agent.handles[0].fail = True
            await sut.run_command("a", "ls")
            await settle()
            await sut.resume("a")
            await sut.send("a", "de novo")
            return agent.handles[1].sent

        assert run(scenario()) == [f"{LS}\n\nde novo"]

    def test_should_keep_the_output_of_a_queued_message_taken_back(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.send("a", "primeira")
            await sut.run_command("a", "ls")
            await settle()
            await sut.run_command("a", "pwd")
            await settle()
            await sut.send("a", "na fila")
            await sut.cancel("a", agent.handles[0].ids[-1])
            await sut.on_turn_end("a", "c1", "pronto")
            return agent.handles[0].sent

        runs = "<bash-input>ls</bash-input>\n<bash-stdout>\n[código de saída: 0]</bash-stdout>\n\n"
        runs += (
            "<bash-input>pwd</bash-input>\n<bash-stdout>\n[código de saída: 0]</bash-stdout>\n\n"
        )
        assert run(scenario())[-1] == runs + COMMAND_REVIEW

    def test_should_hand_over_a_queued_message_s_output_once(
        self, sut: SessionRegistry, agent: FakeAgent
    ) -> None:
        async def scenario() -> list[str]:
            await sut.resume("a")
            await sut.send("a", "primeira")
            await sut.run_command("a", "ls")
            await settle()
            await sut.send("a", "na fila")
            await sut.on_message_taken("a", agent.handles[0].ids[-1])
            await sut.cancel("a", agent.handles[0].ids[-1])
            await sut.on_turn_end("a", "c1", "pronto")
            await sut.send("a", "agora")
            return agent.handles[0].sent

        assert run(scenario())[-1] == "agora"

    @pytest.mark.parametrize("sid", ["b", "zz"])
    def test_should_refuse_a_session_that_is_not_open(
        self, sut: SessionRegistry, shell: FakeShell, sid: str
    ) -> None:
        with pytest.raises((InvalidStateError, SessionNotFoundError)):
            run(sut.run_command(sid, "ls"))
        assert shell.ran == []

    def test_should_refuse_without_a_shell(self, agent: FakeAgent) -> None:
        sut = SessionRegistry(agent, InMemoryStore([saved("a")]), lambda: NOW)

        async def scenario() -> None:
            await sut.resume("a")
            await sut.run_command("a", "ls")

        with pytest.raises(InvalidStateError):
            run(scenario())


class TestRemoveWhileACommandRuns:
    def test_should_stop_the_command_and_announce_the_removal_last(
        self, sut: SessionRegistry, shell: FakeShell
    ) -> None:
        shell.gate = asyncio.Event()

        async def scenario() -> list[bool]:
            await sut.resume("a")
            await sut.run_command("a", "npm run dev")
            await shell.started.wait()
            queue = sut.subscribe()
            await sut.remove("a")
            await settle()
            removed: list[bool] = []
            while not queue.empty():
                event = queue.get_nowait()
                if isinstance(event, SessionEvent) and event.session.id == "a":
                    removed.append(event.removed)
            return removed

        removed = run(scenario())
        # The cut-short command reports before the removal, so nothing brings the session back.
        assert removed[-1] is True
        assert removed.count(True) == 1
        with pytest.raises(SessionNotFoundError):
            sut.get("a")
