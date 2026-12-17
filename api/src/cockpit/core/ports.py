from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Protocol

from pydantic import BaseModel

from cockpit.core.models import (
    Account,
    AttachedFile,
    BackgroundTask,
    Changes,
    ChatEntry,
    Effort,
    Image,
    McpServer,
    ModelChoice,
    Notification,
    PermissionMode,
    PlanUsage,
    PushSubscription,
    Session,
)


class PermissionDecision(BaseModel):
    allow: bool
    message: str = ""
    # The user's choice per question text, sent back as the AskUserQuestion input.
    answers: dict[str, str] | None = None
    # Also allow what the request's rules match for the rest of the session.
    remember: bool = False


class AgentListener(Protocol):
    async def on_entry(self, session_id: str, entry: ChatEntry) -> None: ...

    async def on_session_id(self, session_id: str, claude_session_id: str) -> None: ...

    async def on_commands(self, session_id: str, commands: list[str]) -> None: ...

    async def on_turn_end(self, session_id: str, claude_session_id: str, summary: str) -> None: ...

    async def on_context(self, session_id: str, percent: int) -> None: ...

    async def on_permission(
        self,
        session_id: str,
        tool: str,
        tool_input: Mapping[str, object],
        rules: Sequence[str] = (),
    ) -> PermissionDecision: ...

    async def on_crash(self, session_id: str, error: str) -> None: ...

    async def on_task_started(self, session_id: str, task: BackgroundTask) -> None: ...

    async def on_task_done(self, session_id: str, task_id: str) -> None: ...

    async def on_message_taken(self, session_id: str, message_id: str) -> None: ...

    async def on_tokens(self, session_id: str, tokens: int) -> None:
        """Output tokens of the running turn so far."""
        ...

    async def on_text(self, session_id: str, text: str, start: bool) -> None:
        """A piece of the message being written, start on its first; on_entry brings it whole."""
        ...


class AgentHandle(Protocol):
    async def send(
        self, message_id: str, text: str, images: Sequence[Image] = (), now: bool = False
    ) -> None:
        """now: cut the running turn and read this message right away, as the terminal does."""
        ...

    async def cancel(self, message_id: str) -> bool:
        """Takes a message out of the CLI's queue; False when it was already picked up."""
        ...

    async def interrupt(self) -> None: ...

    async def read_queue(self) -> bool:
        """Cuts the running turn so the CLI reads everything queued next, all in one turn.

        False when nothing was waiting: the CLI had already picked everything up."""
        ...

    async def background(self) -> None:
        """Moves the command running in the foreground to the background, as Ctrl+B does."""
        ...

    async def set_permission_mode(self, mode: PermissionMode) -> None: ...

    async def set_model(self, model: ModelChoice | None) -> None: ...

    async def set_effort(self, effort: Effort | None) -> None: ...

    async def mcp_servers(self) -> list[McpServer]: ...

    async def close(self) -> None: ...


class Agent(Protocol):
    async def open(self, session: Session, listener: AgentListener) -> AgentHandle: ...

    def history(self, session: Session) -> list[ChatEntry]: ...


class SessionCatalog(Protocol):
    """Sessions started outside the cockpit, flagged when a terminal still has them open."""

    def scan(self) -> list[Session]: ...

    def forget(self, session: Session) -> None:
        """Deletes the session's CLI history for good; one already gone is fine."""
        ...


class SessionStore(Protocol):
    def load(self) -> list[Session]: ...

    def save(self, sessions: list[Session]) -> None: ...


class Notifier(Protocol):
    async def notify(self, notification: Notification) -> None: ...


class PushSubscriptions(Protocol):
    def all(self) -> list[PushSubscription]: ...

    def add(self, subscription: PushSubscription) -> None: ...

    def remove(self, endpoint: str) -> None: ...


class UsageSource(Protocol):
    async def read(self, account: Account) -> list[PlanUsage]: ...


class Workspace(Protocol):
    async def changes(self, cwd: str) -> Changes: ...

    async def worktree(self, cwd: str, name: str) -> str:
        """Creates <repo>/.claude/worktrees/<name> on branch cockpit/<name>; returns its path."""
        ...


class Shell(Protocol):
    async def run(self, command: str, cwd: str, output: Callable[[str], Awaitable[None]]) -> int:
        """Runs a shell command in the folder and hands over what it prints as it comes.

        Returns the exit code. Cancelling the call stops the command."""
        ...


class Attachments(Protocol):
    """Where attached files are kept, outside the session's folder."""

    def save(self, session_id: str, name: str, content: bytes) -> AttachedFile: ...

    def delete(self, session_id: str) -> None:
        """Every file a session got; none is fine."""
        ...
