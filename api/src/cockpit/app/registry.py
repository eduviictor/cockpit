import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from datetime import datetime, timedelta

from pydantic import BaseModel

from cockpit.core.danger import ASK_TOOL, PLAN_TOOL, is_dangerous, read_questions, summarize
from cockpit.core.errors import (
    AttachmentsUnavailableError,
    DangerConfirmationRequiredError,
    InvalidStateError,
    LiveInTerminalError,
    SessionNotFoundError,
    SettingUnavailableError,
    StalePermissionError,
)
from cockpit.core.handoff import read_handoff
from cockpit.core.models import (
    COMMAND_REVIEW,
    AttachedFile,
    BackgroundTask,
    ChatEntry,
    CommandRun,
    Effort,
    EntryKind,
    Image,
    McpServer,
    ModelChoice,
    Notification,
    Origin,
    PermissionMode,
    PermissionRequest,
    QueuedMessage,
    Session,
    SessionStatus,
    TaskKind,
    Upload,
)
from cockpit.core.ports import (
    Agent,
    AgentHandle,
    Attachments,
    Notifier,
    PermissionDecision,
    SessionStore,
    Shell,
)

logger = logging.getLogger(__name__)

_ACTIVITY_LIMIT = 120
# A command's output shown, and handed to Claude, from its end: the end is where the answer is.
_OUTPUT_LIMIT = 30_000
# A chatty command would flood the event stream: its output goes out at most this often.
_OUTPUT_EVERY_SECONDS = 0.25
# With a message queued, a command may hold the turn this long before it goes to the background.
_HOLD_LIMIT = timedelta(seconds=5)
# How long creating a session waits for the CLI before answering anyway.
_START_WAIT_SECONDS = 2.0
_HOLD_CHECK_SECONDS = 1.0


class SessionEvent(BaseModel):
    session: Session
    entry: ChatEntry | None = None
    # The session is gone: the page drops it instead of updating it.
    removed: bool = False


class TextEvent(BaseModel):
    """A piece of the message being written; start replaces what came before."""

    session_id: str
    text: str
    start: bool


class _Link:
    """Listener for one opening of a session: events from an older process are dropped."""

    def __init__(self, registry: "SessionRegistry", session_id: str) -> None:
        self._registry = registry
        self._session_id = session_id

    def _current(self) -> bool:
        return self._registry._links.get(self._session_id) is self

    async def on_entry(self, session_id: str, entry: ChatEntry) -> None:
        if self._current():
            await self._registry.on_entry(session_id, entry)

    async def on_session_id(self, session_id: str, claude_session_id: str) -> None:
        if self._current():
            await self._registry.on_session_id(session_id, claude_session_id)

    async def on_commands(self, session_id: str, commands: list[str]) -> None:
        if self._current():
            await self._registry.on_commands(session_id, commands)

    async def on_turn_end(self, session_id: str, claude_session_id: str, summary: str) -> None:
        if self._current():
            await self._registry.on_turn_end(session_id, claude_session_id, summary)

    async def on_context(self, session_id: str, percent: int) -> None:
        if self._current():
            await self._registry.on_context(session_id, percent)

    async def on_permission(
        self,
        session_id: str,
        tool: str,
        tool_input: Mapping[str, object],
        rules: Sequence[str] = (),
    ) -> PermissionDecision:
        if not self._current():
            return PermissionDecision(allow=False, message="Sessão encerrada.")
        return await self._registry.on_permission(session_id, tool, tool_input, rules)

    async def on_crash(self, session_id: str, error: str) -> None:
        if self._current():
            await self._registry.on_crash(session_id, error)

    async def on_task_started(self, session_id: str, task: BackgroundTask) -> None:
        if self._current():
            await self._registry.on_task_started(session_id, task)

    async def on_task_done(self, session_id: str, task_id: str) -> None:
        if self._current():
            await self._registry.on_task_done(session_id, task_id)

    async def on_message_taken(self, session_id: str, message_id: str) -> None:
        if self._current():
            await self._registry.on_message_taken(session_id, message_id)

    async def on_tokens(self, session_id: str, tokens: int) -> None:
        if self._current():
            await self._registry.on_tokens(session_id, tokens)

    async def on_text(self, session_id: str, text: str, start: bool) -> None:
        if self._current():
            await self._registry.on_text(session_id, text, start)


def _decision(pending: PermissionRequest, allow: bool, remember: bool) -> PermissionDecision:
    if not allow:
        return PermissionDecision(allow=False, message="O usuário negou.")
    return PermissionDecision(allow=True, remember=remember and bool(pending.rules))


def _unfinished(entries: Sequence[ChatEntry]) -> list[ChatEntry]:
    """Tools without a result yet."""
    done = {e.tool_use_id for e in entries if e.kind is EntryKind.TOOL_RESULT}
    uses = [e for e in entries if e.kind is EntryKind.TOOL_USE and e.tool_use_id]
    return [e for e in uses if e.tool_use_id not in done]


def _idle(session: Session) -> bool:
    return session.status is SessionStatus.WAITING and session.pending is None


class SessionRegistry:
    """Live state of every session: the agent handles, pending permissions and subscribers."""

    def __init__(
        self,
        agent: Agent,
        store: SessionStore,
        now: Callable[[], datetime],
        notifier: Notifier | None = None,
        alive: Collection[str] = (),
        shell: Shell | None = None,
        attachments: Attachments | None = None,
    ) -> None:
        self._agent = agent
        self._shell = shell
        self._attachments = attachments
        # Running `!commands` by entry id, and the finished ones Claude has not seen yet.
        self._runs: dict[str, dict[str, asyncio.Task[None]]] = {}
        self._ran: dict[str, list[ChatEntry]] = {}
        # The `!commands` a queued message carries, back to _ran if it never reaches Claude.
        self._carried: dict[str, list[ChatEntry]] = {}
        self._notifier = notifier
        self._notifying: set[asyncio.Task[None]] = set()
        self._making_room: set[asyncio.Task[None]] = set()
        # How each new session's CLI started (a finished task once it did; one per new session, so
        # never pruned), and which request created each session.
        self._booting: dict[str, asyncio.Task[None]] = {}
        self._requests: dict[str, str] = {}
        self._store = store
        self._now = now
        self._sessions = {s.id: s for s in store.load()}
        self._terminal: dict[str, Session] = {}
        self._handles: dict[str, AgentHandle] = {}
        self._links: dict[str, _Link] = {}
        self._lifecycle_locks: dict[str, asyncio.Lock] = {}
        self._decisions: dict[str, asyncio.Future[PermissionDecision]] = {}
        self._permission_locks: dict[str, asyncio.Lock] = {}
        self._entries: dict[str, list[ChatEntry]] = {}
        # A queued message's entry, with its images, until the CLI picks it up.
        self._queued: dict[str, ChatEntry] = {}
        # The message each session is writing now, for a page that opens in the middle of it.
        self._writing: dict[str, str] = {}
        self._subscribers: list[asyncio.Queue[SessionEvent | TextEvent]] = []
        self._alive = self._recover(alive)

    def _recover(self, alive: Collection[str]) -> set[str]:
        """After a restart: which sessions to reattach, and what became of the rest."""
        # A CLI the sessions host kept alive is picked up again by reattach(), as it was.
        open_now = (SessionStatus.RUNNING, SessionStatus.WAITING)
        live = {sid for sid in alive if sid in self._sessions}
        live = {sid for sid in live if self._sessions[sid].status in open_now}
        for sid in live:
            self._sessions[sid].reconnect()
        changed = self._settle_lost([s for s in self._sessions.values() if s.id not in live])
        if changed or live:
            self._save()
        return live

    def _settle_lost(self, lost: list[Session]) -> bool:
        """These CLIs died with the restart. One waiting on the user stays so and reopens on the
        next message; one cut mid-turn, or holding a permission nobody can answer now, is paused."""
        stale = [s for s in lost if s.status is not SessionStatus.PAUSED and not _idle(s)]
        for session in stale:
            self._flush_queue(session)
            session.pause(self._now())
        # The restart took their shells and subagents with them.
        for session in lost:
            session.tasks = []
        return bool(stale)

    @property
    def reattaching(self) -> frozenset[str]:
        """The surviving CLIs reattach() will pick up; any other one is left to stop."""
        return frozenset(self._alive)

    async def reattach(self) -> None:
        """Connects again to the CLIs that outlived the restart, once, at startup."""
        alive, self._alive = sorted(self._alive), set()
        for sid in alive:
            session = self._sessions[sid]
            async with self._lifecycle(sid):
                if sid in self._handles or not session.is_open:
                    continue
                self.conversation(sid)
                await self._attach(session)

    def now(self) -> datetime:
        return self._now()

    def get(self, session_id: str) -> Session:
        session = self._sessions.get(session_id) or self._terminal.get(session_id)
        if session is None:
            raise SessionNotFoundError(session_id)
        return session

    def all(self) -> list[Session]:
        sessions = [*self._sessions.values(), *self._terminal.values()]
        return sorted(sessions, key=lambda s: s.updated_at, reverse=True)

    def conversation(self, session_id: str) -> list[ChatEntry]:
        session = self.get(session_id)
        if session_id in self._terminal:
            # The terminal keeps writing to it, so read it fresh every time.
            return self._agent.history(session)
        if session_id not in self._entries:
            self._entries[session_id] = (
                self._agent.history(session) if session.claude_session_id else []
            )
        return list(self._entries[session_id])

    def subscribe(self) -> asyncio.Queue[SessionEvent | TextEvent]:
        queue: asyncio.Queue[SessionEvent | TextEvent] = asyncio.Queue()
        for session_id, text in self._writing.items():
            queue.put_nowait(TextEvent(session_id=session_id, text=text, start=True))
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[SessionEvent | TextEvent]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)

    def merge_terminal(self, found: list[Session]) -> list[Session]:
        owned = {s.claude_session_id for s in self._sessions.values() if s.claude_session_id}
        visible = [
            s for s in found if s.id not in self._sessions and s.claude_session_id not in owned
        ]
        previous, self._terminal = self._terminal, {s.id: s for s in visible}
        for session in visible:
            if _changed(previous.get(session.id), session):
                self._publish(session)
        return visible

    def created_for(self, request_id: str) -> Session | None:
        return self._sessions.get(self._requests.get(request_id, ""))

    async def start(
        self,
        session: Session,
        prompt: str,
        images: Sequence[Image] = (),
        files: Sequence[Upload] = (),
        request_id: str | None = None,
    ) -> Session:
        saved = self._save_files(session.id, files)
        # The first prompt is a turn too.
        session.turn_started_at = self._now()
        self._sessions[session.id] = session
        if request_id is not None:
            self._requests[request_id] = session.id
        self._entries[session.id] = []
        entry = ChatEntry(
            kind=EntryKind.USER, text=prompt, at=self._now(), images=list(images), files=saved
        )
        self._append(session, entry)
        self._publish(session)
        boot = asyncio.create_task(self._boot(session, _with_files(prompt, saved), images))
        self._booting[session.id] = boot
        boot.add_done_callback(lambda task: self._booted(session.id, task))
        # A slow MCP server holds the CLI start for 30 s or more: the session shows up meanwhile.
        done, _ = await asyncio.wait({boot}, timeout=_START_WAIT_SECONDS)
        if done:
            boot.result()
        return session

    async def _boot(self, session: Session, prompt: str, images: Sequence[Image]) -> None:
        opened = session.model_copy()
        async with self._lifecycle(session.id):
            attached = await self._attach(session)
        if not attached:
            return
        await self._catch_up(session, self._handles[session.id], opened)
        await self._deliver(session, str(uuid.uuid4()), prompt, images)

    async def _catch_up(self, session: Session, handle: AgentHandle, opened: Session) -> None:
        """The CLI read its settings as it started; one changed meanwhile must reach it now."""
        changes: list[Awaitable[None]] = []
        if session.permission_mode != opened.permission_mode:
            changes.append(handle.set_permission_mode(session.permission_mode))
        if session.model != opened.model:
            changes.append(handle.set_model(session.model))
        if session.effort != opened.effort:
            changes.append(handle.set_effort(session.effort))
        for change in changes:
            # Already logged; the first prompt still goes.
            with contextlib.suppress(SettingUnavailableError):
                await self._apply(session.id, change)

    def _booted(self, session_id: str, boot: asyncio.Task[None]) -> None:
        if not boot.cancelled() and (error := boot.exception()) is not None:
            logger.error("session %s did not start", session_id, exc_info=error)

    def _save_files(self, session_id: str, files: Sequence[Upload]) -> list[AttachedFile]:
        if not files:
            return []
        if self._attachments is None:
            raise AttachmentsUnavailableError(session_id)
        store = self._attachments
        return [store.save(session_id, f.name, f.data) for f in files]

    async def send(
        self,
        session_id: str,
        text: str,
        images: Sequence[Image] = (),
        now: bool = False,
        files: Sequence[Upload] = (),
    ) -> Session:
        session = self.get(session_id)
        if (boot := self._booting.get(session_id)) is not None:
            # The first message goes first, even when this one comes while the CLI starts.
            await asyncio.wait({boot})
        handle = self._handles.get(session_id) or await self._reopen(session)
        if handle is None:
            raise InvalidStateError(session.status)
        saved = self._save_files(session_id, files)
        message = QueuedMessage(id=str(uuid.uuid4()), text=_queued_text(text, images, saved))
        entry = ChatEntry(
            kind=EntryKind.USER,
            text=text.strip(),
            at=self._now(),
            images=list(images),
            files=saved,
        )
        # A queued message enters the conversation when the CLI picks it up (on_message_taken).
        # Like the terminal: what `!commands` printed reaches Claude with the next message.
        ran = self._ran.pop(session_id, [])
        queued = session.start_turn(message, self._now(), urgent=now)
        if queued:
            self._queued[message.id] = entry
            self._carried[message.id] = ran
        else:
            self._append(session, entry)
        self._publish(session)
        said = _with_files(_with_runs(ran, text), saved)
        if not await self._deliver(session, message.id, said, images, now):
            self._carried.pop(message.id, None)
            self._keep_runs(session_id, ran)
        elif queued and not now:
            task = asyncio.create_task(self._make_room(session, message.id))
            self._making_room.add(task)
            task.add_done_callback(self._making_room.discard)
        return session

    async def _make_room(self, session: Session, message_id: str) -> None:
        """The CLI takes a queued message only between tools, so a long command would hold it for
        minutes: the command goes on in the background and the message is read now."""
        while True:
            await asyncio.sleep(_HOLD_CHECK_SECONDS)
            handle = self._handles.get(session.id)
            if handle is None or all(m.id != message_id for m in session.queue):
                return
            if not self._held_by_command(session):
                continue
            try:
                await handle.background()
            except Exception:
                # Only a shortcut: the message still goes when the command ends.
                logger.warning("session %s kept its command in front", session.id, exc_info=True)
            # Once per message: asking again could move the next command too.
            return

    def _held_by_command(self, session: Session) -> bool:
        started = session.turn_started_at
        # The request moves subagents' commands too, and those die when their subagent ends.
        agents = any(t.kind is TaskKind.AGENT for t in session.tasks)
        if started is None or session.pending or agents:
            return False
        limit = self._now() - _HOLD_LIMIT
        running = _unfinished(self.conversation(session.id))
        return any(e.tool == "Bash" and started <= e.at <= limit for e in running)

    def _keep_runs(self, session_id: str, ran: list[ChatEntry]) -> None:
        if ran:
            self._ran[session_id] = [*ran, *self._ran.get(session_id, [])]

    async def run_command(self, session_id: str, command: str) -> Session:
        """Runs a `!command` in the session's folder, outside Claude, showing its output live."""
        session = self.get(session_id)
        if self._shell is None or session.status not in (
            SessionStatus.RUNNING,
            SessionStatus.WAITING,
        ):
            raise InvalidStateError(session.status)
        run = CommandRun(id=str(uuid.uuid4()))
        entry = ChatEntry(
            kind=EntryKind.COMMAND, text=command.strip(), detail="", at=self._now(), run=run
        )
        self._append(session, entry)
        self._publish(session, entry.model_copy(deep=True))
        task = asyncio.create_task(self._follow(session, entry, run, self._shell))
        runs = self._runs.setdefault(session_id, {})
        runs[run.id] = task
        task.add_done_callback(lambda _: runs.pop(run.id, None))
        return session

    async def stop_command(self, session_id: str, run_id: str) -> Session:
        session = self.get(session_id)
        if (task := self._runs.get(session_id, {}).get(run_id)) is not None:
            task.cancel()
        return session

    def _stop_commands(self, session_id: str) -> None:
        # Like leaving the terminal: what the session started goes with it.
        for task in self._runs.get(session_id, {}).values():
            task.cancel()

    async def _follow(
        self, session: Session, entry: ChatEntry, run: CommandRun, shell: Shell
    ) -> None:
        loop = asyncio.get_running_loop()
        sent_at = 0.0
        later: asyncio.TimerHandle | None = None

        def send() -> None:
            nonlocal sent_at, later
            sent_at, later = loop.time(), None
            self._publish_entry(session, entry)

        async def show(text: str) -> None:
            nonlocal later
            entry.detail = ((entry.detail or "") + text)[-_OUTPUT_LIMIT:]
            wait = sent_at + _OUTPUT_EVERY_SECONDS - loop.time()
            if wait <= 0:
                send()
            elif later is None:
                # Output followed by silence (a dev server's "ready") must not wait for more.
                later = loop.call_later(wait, send)

        try:
            run.exit_code = await shell.run(entry.text, session.cwd, show)
        except asyncio.CancelledError:
            run.stopped = True
        except Exception:
            logger.exception("could not run a command in %s", session.cwd)
            entry.detail = (entry.detail or "") + "Não deu para rodar o comando nesta pasta."
            run.exit_code = 127
        if later is not None:
            later.cancel()
        run.running = False
        self._publish_entry(session, entry)
        self._ran.setdefault(session.id, []).append(entry)
        # Done running: a pause or a late Parar must not cancel the hand-over midway.
        self._runs.get(session.id, {}).pop(run.id, None)
        await self._hand_over(session)

    async def _hand_over(self, session: Session) -> None:
        """Finished `!commands` go to Claude as soon as it is free, asking it to look at them."""
        if not _idle(session) or session.id not in self._handles or not self._ran.get(session.id):
            return
        ran = self._ran.pop(session.id)
        message = QueuedMessage(id=str(uuid.uuid4()), text=COMMAND_REVIEW)
        session.start_turn(message, self._now())
        self._publish(session)
        if not await self._deliver(session, message.id, _with_runs(ran, COMMAND_REVIEW)):
            self._keep_runs(session.id, ran)

    def _publish_entry(self, session: Session, entry: ChatEntry) -> None:
        """An update to an entry already shown: nothing about the session changed."""
        event = SessionEvent(
            session=session.model_copy(deep=True), entry=entry.model_copy(deep=True)
        )
        for queue in self._subscribers:
            queue.put_nowait(event)

    async def interrupt(self, session_id: str) -> Session:
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is None:
            raise InvalidStateError(session.status)
        if session.pending is not None:
            session.settle_permission(session.pending.id, self._now())
            self._decide(session_id, PermissionDecision(allow=False, message="Interrompido."))
            self._publish(session)
        # The CLI ends the turn with a result, which hands the turn back (on_turn_end).
        await handle.interrupt()
        return session

    async def read_queue(self, session_id: str) -> Session:
        """Cuts the turn so the CLI reads the whole queue now; the session keeps running."""
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is None:
            raise InvalidStateError(session.status)
        if not await handle.read_queue() and session.queue:
            # The CLI already took these, but their echo never arrived: show them as read.
            logger.warning("queued messages the CLI had already read: %d", len(session.queue))
            self._flush_queue(session)
            self._publish(session)
        return session

    async def cancel(self, session_id: str, message_id: str) -> Session:
        """Takes a message out of the queue; one the CLI already picked up stays in the turn."""
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is None:
            raise InvalidStateError(session.status)
        if await handle.cancel(message_id) and session.take_message(message_id) is not None:
            self._queued.pop(message_id, None)
            self._keep_runs(session_id, self._carried.pop(message_id, []))
            self._publish(session)
        return session

    async def background(self, session_id: str) -> Session:
        """Moves the command running in the foreground to the background; the turn goes on."""
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is None:
            raise InvalidStateError(session.status)
        await handle.background()
        return session

    async def resolve(
        self,
        session_id: str,
        request_id: str,
        allow: bool,
        confirm_dangerous: bool,
        remember: bool = False,
    ) -> Session:
        session = self.get(session_id)
        pending = session.pending
        if pending is None or pending.id != request_id:
            raise StalePermissionError(request_id)
        if allow and pending.dangerous and not confirm_dangerous:
            raise DangerConfirmationRequiredError(request_id)
        session.settle_permission(request_id, self._now())
        self._decide(session_id, _decision(pending, allow, remember))
        if allow and pending.tool == PLAN_TOOL:
            # Approving the plan leaves plan mode for the default auto mode. The approval
            # itself already went through, so a refused switch is only logged by _apply.
            with contextlib.suppress(SettingUnavailableError):
                return await self.change_mode(session_id, PermissionMode.AUTO)
        self._publish(session)
        return session

    async def answer(self, session_id: str, request_id: str, answers: dict[str, str]) -> Session:
        session = self.get(session_id)
        pending = session.pending
        if pending is None or pending.id != request_id or not pending.questions:
            raise StalePermissionError(request_id)
        session.settle_permission(request_id, self._now())
        self._decide(session_id, PermissionDecision(allow=True, answers=answers))
        self._publish(session)
        return session

    async def pause(self, session_id: str) -> Session:
        session = self.get(session_id)
        async with self._lifecycle(session_id):
            await self._pause(session)
        return session

    async def _pause(self, session: Session) -> None:
        """Held under the session's lifecycle lock."""
        if session.status is SessionStatus.PAUSED:
            return
        self._decide(
            session.id, PermissionDecision(allow=False, message="Sessão pausada pelo usuário.")
        )
        self._flush_queue(session)
        self._stop_commands(session.id)
        session.pause(self._now())
        handle = self._detach(session.id)
        self._publish(session)
        await self._close(handle)

    async def archive(self, session_id: str, archived: bool) -> Session:
        session = self._own(session_id)
        if archived:
            await self.pause(session_id)
        session.archived = archived
        self._publish(session)
        return session

    def see(self, session_id: str) -> Session:
        session = self.get(session_id)
        session.see(self._now())
        self._publish(session)
        return session

    async def remove(self, session_id: str) -> Session:
        """Out of the cockpit for good, closing it first, with its attachments; the caller wipes
        its CLI history."""
        session = self.get(session_id)
        if session.live_in_terminal:
            raise LiveInTerminalError(session_id)
        # Under the lock, so a resume in flight finishes first and none starts in the middle.
        async with self._lifecycle(session_id):
            # Like archiving: an open session closes first, and its `!commands` with it.
            await self._pause(session)
            # A command cut short still reports its end: let it, or it would bring the session back.
            await asyncio.gather(*self._runs.get(session_id, {}).values())
            self._sessions.pop(session_id, None)
            self._terminal.pop(session_id, None)
            self._save()
            # No longer held here, so nothing changes it under the subscribers.
            event = SessionEvent(session=session, removed=True)
            for queue in self._subscribers:
                queue.put_nowait(event)
        if self._attachments is not None:
            self._attachments.delete(session_id)
        return session

    def pin(self, session_id: str, pinned: bool) -> Session:
        session = self._own(session_id)
        session.pinned = pinned
        self._publish(session)
        return session

    def rename(self, session_id: str, title: str) -> Session:
        session = self._own(session_id)
        session.title = title
        self._publish(session)
        return session

    def _own(self, session_id: str) -> Session:
        """A terminal session becomes the cockpit's to keep a name or an archive flag."""
        session = self.get(session_id)
        if session_id in self._terminal:
            self._adopt(session)
        return session

    async def resume(self, session_id: str) -> Session:
        session = self.get(session_id)
        # Held while the CLI starts (seconds): a second click or a pause waits for it.
        async with self._lifecycle(session_id):
            if session_id in self._terminal:
                self._adopt(session)
            if session.status not in (SessionStatus.PAUSED, SessionStatus.CRASHED):
                return session
            self.conversation(session_id)
            if await self._attach(session):
                session.resume(self._now())
                self._publish(session)
        return session

    async def on_entry(self, session_id: str, entry: ChatEntry) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            return
        self._append(session, entry)
        if entry.kind is EntryKind.ASSISTANT:
            self._writing.pop(session_id, None)
        if entry.kind in (EntryKind.ASSISTANT, EntryKind.TOOL_USE):
            session.touch(entry.text[:_ACTIVITY_LIMIT], entry.at)
            session.work(entry.at)
        self._publish(session, entry)

    async def on_session_id(self, session_id: str, claude_session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.claude_session_id == claude_session_id:
            return
        session.claude_session_id = claude_session_id
        self._save()

    async def on_commands(self, session_id: str, commands: list[str]) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.commands == commands:
            return
        session.commands = commands
        self._publish(session)

    async def on_context(self, session_id: str, percent: int) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.context_percent == percent:
            return
        session.context_percent = percent
        self._publish(session)

    async def on_task_started(self, session_id: str, task: BackgroundTask) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            return
        session.start_task(task)
        self._publish(session)

    async def on_task_done(self, session_id: str, task_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is not None and session.finish_task(task_id):
            self._publish(session)

    async def on_message_taken(self, session_id: str, message_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None or (message := session.take_message(message_id)) is None:
            return
        self._enter(session, message)

    async def on_tokens(self, session_id: str, tokens: int) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.turn_tokens == tokens:
            return
        session.turn_tokens = tokens
        self._publish(session)

    async def on_text(self, session_id: str, text: str, start: bool) -> None:
        # After an API restart the first pieces are gone: the finished message brings it all.
        if session_id not in self._sessions or not (start or session_id in self._writing):
            return
        self._writing[session_id] = text if start else self._writing[session_id] + text
        event = TextEvent(session_id=session_id, text=text, start=start)
        for queue in self._subscribers:
            queue.put_nowait(event)

    async def change_mode(self, session_id: str, mode: PermissionMode) -> Session:
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is not None:
            await self._apply(session_id, handle.set_permission_mode(mode))
        session.permission_mode = mode
        self._publish(session)
        return session

    async def change_model(self, session_id: str, model: ModelChoice | None) -> Session:
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is not None:
            await self._apply(session_id, handle.set_model(model))
        session.model = model
        self._publish(session)
        return session

    async def change_effort(self, session_id: str, effort: Effort | None) -> Session:
        session = self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is not None:
            await self._apply(session_id, handle.set_effort(effort))
        session.effort = effort
        self._publish(session)
        return session

    async def restart(self, session_id: str) -> Session:
        """A new CLI on the same conversation: it reads MCP servers and settings again."""
        await self.pause(session_id)
        return await self.resume(session_id)

    async def mcp_servers(self, session_id: str) -> list[McpServer]:
        """Empty while the session is closed: only a running CLI knows its servers."""
        self.get(session_id)
        handle = self._handles.get(session_id)
        if handle is None:
            return []
        try:
            return await handle.mcp_servers()
        except Exception as error:
            logger.exception("session %s could not list its MCP servers", session_id)
            raise SettingUnavailableError(session_id) from error

    async def _apply(self, session_id: str, change: Awaitable[None]) -> None:
        # A closed session takes the setting on its next start; an open one must accept it now.
        try:
            await change
        except Exception as error:
            logger.exception("session %s refused a setting", session_id)
            raise SettingUnavailableError(session_id) from error

    async def on_turn_end(self, session_id: str, claude_session_id: str, summary: str) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            return
        self._writing.pop(session_id, None)
        self._flush_queue(session)
        handed_back = session.end_turn(
            claude_session_id, summary[:_ACTIVITY_LIMIT] or "Terminou. Sua vez.", self._now()
        )
        session.handoff = read_handoff(summary)
        self._publish(session)
        if handed_back and self._ran.get(session_id):
            # A `!command` ended during the turn: Claude looks at it before handing back.
            await self._hand_over(session)
        elif handed_back:
            self._notify(session, session.last_activity)

    async def on_permission(
        self,
        session_id: str,
        tool: str,
        tool_input: Mapping[str, object],
        rules: Sequence[str] = (),
    ) -> PermissionDecision:
        session = self._sessions.get(session_id)
        if session is None or not session.is_open:
            return PermissionDecision(allow=False, message="Sessão encerrada.")
        # Parallel tool calls ask one at a time: the screen shows a single card per session.
        async with self._permission_locks.setdefault(session_id, asyncio.Lock()):
            if not session.is_open:
                return PermissionDecision(allow=False, message="Sessão encerrada.")
            dangerous = is_dangerous(tool, tool_input)
            request = PermissionRequest(
                id=uuid.uuid4().hex,
                tool=tool,
                summary=summarize(tool, tool_input),
                dangerous=dangerous,
                questions=read_questions(tool_input) if tool == ASK_TOOL else [],
                # A dangerous command is confirmed every time, never waved through for good.
                rules=[] if dangerous or tool in (ASK_TOOL, PLAN_TOOL) else list(rules),
            )
            decision: asyncio.Future[PermissionDecision] = (
                asyncio.get_running_loop().create_future()
            )
            self._decisions[session_id] = decision
            session.ask_permission(request, self._now())
            self._publish(session)
            self._notify(
                session,
                "Plano pronto para aprovar"
                if tool == PLAN_TOOL
                else f"Pergunta: {request.summary}"
                if request.questions
                else f"Pede permissão: {request.summary}",
            )
            return await decision

    async def on_crash(self, session_id: str, error: str) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            return
        logger.error("session %s crashed: %s", session_id, error)
        self._decide(session_id, PermissionDecision(allow=False, message="A sessão caiu."))
        handle = self._detach(session_id)
        self._flush_queue(session)
        self._stop_commands(session_id)
        session.crash(error, self._now())
        self._publish(session)
        self._notify(session, "A sessão caiu.")
        await self._close(handle)

    def _adopt(self, session: Session) -> None:
        if session.live_in_terminal:
            raise LiveInTerminalError(session.id)
        del self._terminal[session.id]
        session.origin = Origin.COCKPIT
        self._sessions[session.id] = session

    def _lifecycle(self, session_id: str) -> asyncio.Lock:
        return self._lifecycle_locks.setdefault(session_id, asyncio.Lock())

    async def _reopen(self, session: Session) -> AgentHandle | None:
        async with self._lifecycle(session.id):
            # Checked under the lock: a pause or a failed open may land while waiting for it.
            if _idle(session) and session.id not in self._handles:
                self.conversation(session.id)
                await self._attach(session)
        return self._handles.get(session.id)

    async def _attach(self, session: Session) -> bool:
        link = _Link(self, session.id)
        self._links[session.id] = link
        try:
            handle = await self._agent.open(session, link)
        except Exception:
            logger.exception("could not open session %s", session.id)
            await self.on_crash(session.id, "Não deu para abrir o Claude Code.")
            return False
        self._handles[session.id] = handle
        return True

    def _detach(self, session_id: str) -> AgentHandle | None:
        self._links.pop(session_id, None)
        self._writing.pop(session_id, None)
        return self._handles.pop(session_id, None)

    async def _close(self, handle: AgentHandle | None) -> None:
        if handle is None:
            return
        try:
            await handle.close()
        except Exception:
            # The process may already be gone; the session state is settled either way.
            logger.warning("closing an agent handle failed", exc_info=True)

    async def _deliver(
        self,
        session: Session,
        message_id: str,
        text: str,
        images: Sequence[Image] = (),
        now: bool = False,
    ) -> bool:
        handle = self._handles.get(session.id)
        if handle is None:
            raise InvalidStateError(session.status)
        try:
            await handle.send(message_id, text, images, now)
        except Exception:
            if self._handles.get(session.id) is not handle:
                logger.info("send to session %s cut by pause", session.id)
                return False
            logger.exception("could not send to session %s", session.id)
            await self.on_crash(session.id, "A mensagem não chegou ao Claude Code.")
            return False
        return True

    def _notify(self, session: Session, body: str) -> None:
        if self._notifier is None:
            return
        notification = Notification(
            title=session.title, body=body, url=f"/sessoes/{session.id}", tag=session.id
        )
        # Sent in the background: a slow push service must not hold the session.
        task = asyncio.create_task(self._notifier.notify(notification))
        self._notifying.add(task)
        task.add_done_callback(self._notifying.discard)

    def _decide(self, session_id: str, decision: PermissionDecision) -> None:
        future = self._decisions.pop(session_id, None)
        if future is not None and not future.done():
            future.set_result(decision)

    def _flush_queue(self, session: Session) -> None:
        # What the CLI never picked up stays in the conversation rather than vanish with the turn.
        for message in session.queue:
            self._enter(session, message)
        session.queue = []

    def _enter(self, session: Session, message: QueuedMessage) -> None:
        queued = self._queued.pop(message.id, None)
        self._carried.pop(message.id, None)
        text = message.text if queued is None else queued.text
        images = [] if queued is None else queued.images
        entry = ChatEntry(kind=EntryKind.USER, text=text, at=self._now(), images=images)
        self._append(session, entry)
        self._publish(session, entry)

    def _append(self, session: Session, entry: ChatEntry) -> None:
        self._entries.setdefault(session.id, []).append(entry)

    def _publish(self, session: Session, entry: ChatEntry | None = None) -> None:
        self._save()
        event = SessionEvent(session=session.model_copy(deep=True), entry=entry)
        for queue in self._subscribers:
            queue.put_nowait(event)

    def _save(self) -> None:
        self._store.save(list(self._sessions.values()))


def _changed(before: Session | None, after: Session) -> bool:
    if before is None:
        return True
    keys = ("live_in_terminal", "updated_at", "title")
    return any(getattr(before, k) != getattr(after, k) for k in keys)


def _with_runs(ran: list[ChatEntry], text: str) -> str:
    """The terminal's own format for `!commands`, so Claude reads them as it would there."""
    blocks = [
        f"<bash-input>{entry.text}</bash-input>\n"
        f"<bash-stdout>{entry.detail or ''}{_outcome(entry)}</bash-stdout>"
        for entry in ran
    ]
    return "\n\n".join([*blocks, text]) if blocks else text


def _with_files(text: str, files: list[AttachedFile]) -> str:
    """Where each attached file was saved: Claude reads it from there, as one dragged in."""
    tags = [f"<attached-file>{f.path}</attached-file>" for f in files]
    return "\n".join([text, *tags]) if tags else text


def _queued_text(text: str, images: Sequence[Image], files: list[AttachedFile]) -> str:
    count = len(images)
    notes = [] if not images else [f"{count} imagens anexadas" if count > 1 else "1 imagem anexada"]
    notes += [f.name for f in files]
    return (f"{text}\n({', '.join(notes)})" if notes else text).strip()


def _outcome(entry: ChatEntry) -> str:
    """How it ended, which the output alone may not say: a failure can print nothing."""
    run = entry.run
    if run is None:
        return ""
    if run.stopped:
        # A Parar, a pause or a crash: which one, the cockpit cannot tell here.
        return "\n[interrompido]"
    return f"\n[código de saída: {run.exit_code}]"
