from collections.abc import Callable
from datetime import timedelta

import pytest
from fakes import NOW

from cockpit.core.errors import InvalidStateError, StalePermissionError
from cockpit.core.models import Account, PermissionRequest, QueuedMessage, Session, SessionStatus

LATER = NOW + timedelta(minutes=5)
REQUEST = PermissionRequest(id="r1", tool="Bash", summary="ls", dangerous=False)


def make(status: SessionStatus, **over: object) -> Session:
    base: dict[str, object] = {
        "id": "s1",
        "title": "T",
        "cwd": "/srv/project",
        "account": Account.WORK,
        "status": status,
        "claude_session_id": "c0",
        "last_activity": "antes",
        "error": "velho",
        "created_at": NOW,
        "updated_at": NOW,
        "waiting_since": NOW,
    }
    return Session.model_validate(base | over)


def changed(session: Session, **fields: object) -> dict[str, object]:
    return make(session.status).model_dump() | fields


class TestIsOpen:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (SessionStatus.RUNNING, True),
            (SessionStatus.WAITING, True),
            (SessionStatus.PAUSED, False),
            (SessionStatus.CRASHED, False),
        ],
    )
    def test_should_be_open_only_while_running_or_waiting(
        self, status: SessionStatus, expected: bool
    ) -> None:
        assert make(status).is_open is expected


Q1 = QueuedMessage(id="m1", text="primeira")
Q2 = QueuedMessage(id="m2", text="segunda")
Q3 = QueuedMessage(id="m3", text="agora")


class TestStartTurn:
    def test_should_run_and_clear_waiting(self) -> None:
        sut = make(SessionStatus.WAITING)

        assert sut.start_turn(Q1, LATER) is False

        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.RUNNING,
            waiting_since=None,
            updated_at=LATER,
            turn_started_at=LATER,
        )

    @pytest.mark.parametrize(
        "sut",
        [make(SessionStatus.PAUSED), make(SessionStatus.WAITING, pending=REQUEST)],
    )
    def test_should_refuse_unless_open_without_pending(self, sut: Session) -> None:
        with pytest.raises(InvalidStateError) as error:
            sut.start_turn(Q1, LATER)

        assert error.value.args == (sut.status,)

    def test_should_queue_while_running_and_keep_the_turn_going(self) -> None:
        sut = make(SessionStatus.RUNNING, turn_started_at=NOW, turn_tokens=40)

        assert sut.start_turn(Q1, LATER) is True
        sut.start_turn(Q2, LATER)
        sut.start_turn(Q3, LATER, urgent=True)

        assert (sut.status, sut.updated_at) == (SessionStatus.RUNNING, LATER)
        assert sut.queue == [Q3, Q1, Q2]
        assert (sut.turn_started_at, sut.turn_tokens) == (NOW, 40)

    def test_should_start_counting_a_new_turn(self) -> None:
        sut = make(SessionStatus.WAITING, turn_tokens=40)

        sut.start_turn(Q1, LATER, urgent=True)

        assert sut.queue == []

        assert (sut.turn_started_at, sut.turn_tokens) == (LATER, 0)


class TestTakeMessage:
    def test_should_take_the_oldest_queued_message(self) -> None:
        sut = make(SessionStatus.RUNNING, queue=[Q1, Q2])

        assert sut.take_message("m2") == Q2
        assert sut.queue == [Q1]

    def test_should_take_nothing_when_none_is_queued(self) -> None:
        sut = make(SessionStatus.RUNNING)

        assert sut.take_message("m1") is None


class TestTurnReset:
    @pytest.mark.parametrize(
        "stop",
        [
            lambda s: s.end_turn("c1", "ok", LATER),
            lambda s: s.pause(LATER),
            lambda s: s.crash("boom", LATER),
        ],
    )
    def test_should_forget_the_queue_and_the_turn(self, stop: Callable[[Session], object]) -> None:
        sut = make(SessionStatus.RUNNING, queue=[Q1], turn_started_at=NOW, turn_tokens=9)

        stop(sut)

        assert (sut.queue, sut.turn_started_at) == ([], None)


class TestWork:
    def test_should_run_again_when_output_follows_a_result(self) -> None:
        sut = make(SessionStatus.WAITING, waiting_since=NOW)

        sut.work(LATER)

        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.RUNNING,
            waiting_since=None,
            updated_at=LATER,
            turn_started_at=LATER,
        )

    @pytest.mark.parametrize(
        "sut",
        [make(SessionStatus.PAUSED), make(SessionStatus.WAITING, pending=REQUEST)],
    )
    def test_should_keep_other_states(self, sut: Session) -> None:
        before = sut.model_dump()

        sut.work(LATER)

        assert sut.model_dump() == before


class TestEndTurn:
    def test_should_wait_and_keep_claude_session(self) -> None:
        sut = make(SessionStatus.RUNNING, waiting_since=None)

        handed_back = sut.end_turn("c1", "Pronto", LATER)

        assert handed_back is True
        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.WAITING,
            claude_session_id="c1",
            waiting_since=LATER,
            last_activity="Pronto",
            updated_at=LATER,
        )

    def test_should_ignore_when_not_running(self) -> None:
        sut = make(SessionStatus.PAUSED)

        assert sut.end_turn("c1", "Pronto", LATER) is False
        assert sut.model_dump() == make(SessionStatus.PAUSED).model_dump()


class TestAskPermission:
    def test_should_wait_with_request(self) -> None:
        sut = make(SessionStatus.RUNNING, waiting_since=None)

        sut.ask_permission(REQUEST, LATER)

        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.WAITING,
            pending=REQUEST.model_dump(),
            waiting_since=LATER,
            last_activity="Pede permissão: ls",
            updated_at=LATER,
        )


class TestSettlePermission:
    def test_should_run_again_and_return_request(self) -> None:
        sut = make(SessionStatus.WAITING, pending=REQUEST)

        settled = sut.settle_permission("r1", LATER)

        assert settled == REQUEST
        assert sut.model_dump() == changed(
            sut, status=SessionStatus.RUNNING, waiting_since=None, updated_at=LATER
        )

    @pytest.mark.parametrize(
        "sut", [make(SessionStatus.WAITING), make(SessionStatus.WAITING, pending=REQUEST)]
    )
    def test_should_refuse_other_request(self, sut: Session) -> None:
        with pytest.raises(StalePermissionError) as error:
            sut.settle_permission("r2", LATER)

        assert error.value.args == ("r2",)


class TestPause:
    def test_should_pause_and_drop_pending(self) -> None:
        sut = make(SessionStatus.WAITING, pending=REQUEST)

        sut.pause(LATER)

        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.PAUSED,
            waiting_since=None,
            last_activity="Pausada",
            updated_at=LATER,
        )


class TestResume:
    def test_should_wait_and_clear_error(self) -> None:
        sut = make(SessionStatus.CRASHED)

        sut.resume(LATER)

        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.WAITING,
            error=None,
            waiting_since=LATER,
            last_activity="Retomada. Sua vez.",
            updated_at=LATER,
        )


class TestCrash:
    def test_should_crash_with_error_and_drop_pending(self) -> None:
        sut = make(SessionStatus.WAITING, pending=REQUEST, waiting_since=None)

        sut.crash("boom", LATER)

        assert sut.model_dump() == changed(
            sut,
            status=SessionStatus.CRASHED,
            error="boom",
            waiting_since=LATER,
            last_activity="A sessão caiu",
            updated_at=LATER,
        )


class TestSeen:
    def test_should_count_a_finished_turn_seen_after_the_user_opens_it(self) -> None:
        session = make(SessionStatus.WAITING)
        assert session.seen is False
        session.see(LATER)
        assert session.seen is True

    def test_should_ask_again_when_the_next_turn_ends(self) -> None:
        session = make(SessionStatus.WAITING)
        session.see(NOW)
        session.start_turn(Q1, LATER)
        session.end_turn("c1", "feito", LATER)
        assert session.seen is False

    def test_should_count_seen_at_the_same_instant_the_turn_ended(self) -> None:
        session = make(SessionStatus.WAITING)
        session.see(NOW)
        assert session.seen is True

    def test_should_never_hide_a_pending_request(self) -> None:
        session = make(SessionStatus.WAITING, pending=REQUEST)
        session.see(LATER)
        assert session.seen is False

    @pytest.mark.parametrize(
        "status", [SessionStatus.RUNNING, SessionStatus.PAUSED, SessionStatus.CRASHED]
    )
    def test_should_only_apply_while_waiting(self, status: SessionStatus) -> None:
        session = make(status)
        session.see(LATER)
        assert session.seen is False

    def test_should_not_count_seen_without_a_wait(self) -> None:
        session = make(SessionStatus.WAITING, waiting_since=None)
        session.see(LATER)
        assert session.seen is False


class TestReconnect:
    def test_should_drop_a_question_asked_again_after_a_restart(self) -> None:
        session = make(SessionStatus.WAITING, pending=REQUEST)
        session.reconnect()
        assert (session.status, session.pending, session.waiting_since) == (
            SessionStatus.RUNNING,
            None,
            None,
        )

    @pytest.mark.parametrize("status", [SessionStatus.WAITING, SessionStatus.RUNNING])
    def test_should_leave_a_session_without_a_question_as_it_was(
        self, status: SessionStatus
    ) -> None:
        session = make(status)
        session.reconnect()
        assert session == make(status)
