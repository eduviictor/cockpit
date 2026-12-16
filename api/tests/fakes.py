import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime

from cockpit.app.registry import SessionEvent, TextEvent
from cockpit.core.models import (
    Changes,
    ChatEntry,
    Effort,
    Image,
    McpServer,
    ModelChoice,
    Notification,
    PermissionMode,
    PushSubscription,
    Session,
)
from cockpit.core.ports import AgentHandle, AgentListener, PermissionDecision

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


class FakeHandle:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.ids: list[str] = []
        self.cancelled: list[str] = []
        # What the CLI answers to a cancel: False once it picked the message up.
        self.cancels = True
        self.closed = False
        self.interrupts = 0
        self.backgrounds = 0
        self.queue_reads = 0
        self.queue_waiting = True
        self.images: list[list[Image]] = []
        self.nows: list[bool] = []
        self.fail = False
        self.gate: asyncio.Event | None = None
        self.settings: list[PermissionMode | ModelChoice | Effort | None] = []
        self.refuse_settings = False
        self.servers: list[McpServer] = []

    async def send(
        self, message_id: str, text: str, images: Sequence[Image] = (), now: bool = False
    ) -> None:
        if self.gate is not None:
            await self.gate.wait()
        if self.fail or self.closed:
            raise ConnectionError("cli gone")
        self.sent.append(text)
        self.ids.append(message_id)
        self.images.append(list(images))
        self.nows.append(now)

    async def interrupt(self) -> None:
        self.interrupts += 1

    async def read_queue(self) -> bool:
        self.queue_reads += 1
        return self.queue_waiting

    async def cancel(self, message_id: str) -> bool:
        self.cancelled.append(message_id)
        return self.cancels

    async def background(self) -> None:
        self.backgrounds += 1

    async def set_permission_mode(self, mode: PermissionMode) -> None:
        if self.refuse_settings:
            raise ConnectionError("cli gone")
        self.settings.append(mode)

    async def set_model(self, model: ModelChoice | None) -> None:
        if self.refuse_settings:
            raise ConnectionError("cli gone")
        self.settings.append(model)

    async def set_effort(self, effort: Effort | None) -> None:
        if self.refuse_settings:
            raise ConnectionError("cli gone")
        self.settings.append(effort)

    async def mcp_servers(self) -> list[McpServer]:
        if self.refuse_settings:
            raise ConnectionError("cli gone")
        return list(self.servers)

    async def close(self) -> None:
        self.closed = True


class FakeAgent:
    def __init__(self) -> None:
        self.opened: list[Session] = []
        self.handles: list[FakeHandle] = []
        self.listener: AgentListener | None = None
        self.past: list[ChatEntry] = []
        self.history_for: list[str] = []
        self.listeners: list[AgentListener] = []
        self.fail_open = False
        self.gate: asyncio.Event | None = None
        self.next_send_gate: asyncio.Event | None = None

    async def open(self, session: Session, listener: AgentListener) -> AgentHandle:
        if self.gate is not None:
            await self.gate.wait()
        if self.fail_open:
            raise FileNotFoundError("claude")
        self.opened.append(session.model_copy(deep=True))
        self.listener = listener
        self.listeners.append(listener)
        handle = FakeHandle()
        handle.gate = self.next_send_gate
        self.handles.append(handle)
        return handle

    def history(self, session: Session) -> list[ChatEntry]:
        self.history_for.append(session.id)
        return list(self.past)

    async def ask(
        self, session_id: str, tool: str, tool_input: Mapping[str, object]
    ) -> PermissionDecision:
        assert self.listener is not None
        return await self.listener.on_permission(session_id, tool, tool_input)


class InMemoryStore:
    def __init__(self, sessions: list[Session] | None = None) -> None:
        self.sessions = [s.model_copy(deep=True) for s in sessions or []]
        self.saves = 0

    def load(self) -> list[Session]:
        return [s.model_copy(deep=True) for s in self.sessions]

    def save(self, sessions: list[Session]) -> None:
        self.sessions = [s.model_copy(deep=True) for s in sessions]
        self.saves += 1


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[Notification] = []

    async def notify(self, notification: Notification) -> None:
        self.sent.append(notification)


class InMemoryPushSubscriptions:
    def __init__(self, subscriptions: list[PushSubscription] | None = None) -> None:
        self.items = list(subscriptions or [])

    def all(self) -> list[PushSubscription]:
        return list(self.items)

    def add(self, subscription: PushSubscription) -> None:
        self.items = [s for s in self.items if s.endpoint != subscription.endpoint]
        self.items.append(subscription)

    def remove(self, endpoint: str) -> None:
        self.items = [s for s in self.items if s.endpoint != endpoint]


class FakeWorkspace:
    def __init__(self, worktree_error: Exception | None = None) -> None:
        self.asked: list[str] = []
        self.worktrees: list[tuple[str, str]] = []
        self.worktree_error = worktree_error

    async def changes(self, cwd: str) -> Changes:
        self.asked.append(cwd)
        return Changes(repo=True, branch="main")

    async def worktree(self, cwd: str, name: str) -> str:
        if self.worktree_error is not None:
            raise self.worktree_error
        self.worktrees.append((cwd, name))
        return f"{cwd}/.claude/worktrees/{name}"


class FakeShell:
    def __init__(self) -> None:
        self.ran: list[tuple[str, str]] = []
        self.prints: list[str] = []
        self.code = 0
        self.gate: asyncio.Event | None = None
        self.error: Exception | None = None
        self.started = asyncio.Event()

    async def run(self, command: str, cwd: str, output: Callable[[str], Awaitable[None]]) -> int:
        self.ran.append((command, cwd))
        for text in self.prints:
            await output(text)
        self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        if self.error is not None:
            raise self.error
        return self.code


def next_event(queue: asyncio.Queue[SessionEvent | TextEvent]) -> SessionEvent:
    event = queue.get_nowait()
    assert isinstance(event, SessionEvent)
    return event
