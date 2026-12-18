from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import AliasChoices, AwareDatetime, Base64Bytes, BaseModel, Field, computed_field

from cockpit.core.errors import InvalidStateError, StalePermissionError
from cockpit.core.handoff import Handoff


class Account(StrEnum):
    WORK = "work"
    PERSONAL = "personal"


class SessionStatus(StrEnum):
    RUNNING = "running"
    WAITING = "waiting"
    PAUSED = "paused"
    CRASHED = "crashed"


class Origin(StrEnum):
    COCKPIT = "cockpit"
    TERMINAL = "terminal"


class PermissionMode(StrEnum):
    """The terminal's Shift+Tab modes. Skipping every permission stays a terminal-only choice."""

    DEFAULT = "default"
    ACCEPT_EDITS = "acceptEdits"
    PLAN = "plan"
    AUTO = "auto"


class ModelChoice(StrEnum):
    OPUS = "opus"
    SONNET = "sonnet"
    HAIKU = "haiku"


class Effort(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"


class McpStatus(StrEnum):
    CONNECTED = "connected"
    FAILED = "failed"
    NEEDS_AUTH = "needs-auth"
    PENDING = "pending"
    DISABLED = "disabled"


class McpServer(BaseModel):
    name: str
    status: McpStatus
    error: str | None = None


class TaskKind(StrEnum):
    SHELL = "shell"
    AGENT = "agent"
    OTHER = "other"


class BackgroundTask(BaseModel):
    """A shell or subagent the CLI is running, as the terminal lists them."""

    id: str
    kind: TaskKind
    description: str
    started_at: datetime


class EntryKind(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    TOOL_USE = "tool_use"
    TOOL_RESULT = "tool_result"
    NOTICE = "notice"
    COMMAND = "command"


class QuestionOption(BaseModel):
    label: str
    description: str = ""


class Question(BaseModel):
    question: str
    header: str = ""
    options: list[QuestionOption]
    multi_select: bool = Field(
        default=False, validation_alias=AliasChoices("multiSelect", "multi_select")
    )


class PermissionRequest(BaseModel):
    id: str
    tool: str
    summary: str
    dangerous: bool
    # Filled when Claude asks multiple-choice questions instead of asking to run a tool.
    questions: list[Question] = []
    # What "allow always" would cover for this session, as the CLI suggests it (e.g. "uv run pytest:*").
    rules: list[str] = []


# The Claude API takes images up to 5 MB; base64 grows it by 4/3.
_IMAGE_BASE64_LIMIT = 5 * 1024 * 1024 * 4 // 3
_FILE_BASE64_LIMIT = (10 * 1024 * 1024 + 2) // 3 * 4


class QueuedMessage(BaseModel):
    # The CLI echoes this id when it picks the message up, and cancels by it.
    id: str
    text: str


class Image(BaseModel):
    media_type: Literal["image/png", "image/jpeg", "image/gif", "image/webp"]
    data: str = Field(min_length=1, max_length=_IMAGE_BASE64_LIMIT)


class Upload(BaseModel):
    """A file the person attached that is not an image: saved for Claude to read."""

    name: str = Field(min_length=1, max_length=200)
    data: Base64Bytes = Field(min_length=1, max_length=_FILE_BASE64_LIMIT)


class AttachedFile(BaseModel):
    name: str
    path: str


class PushSubscription(BaseModel):
    """Where one device receives Web Push notifications (from PushManager.subscribe)."""

    endpoint: str = Field(pattern=r"^https://", max_length=2048)
    p256dh: str = Field(min_length=1, max_length=256)
    auth: str = Field(min_length=1, max_length=256)


class Notification(BaseModel):
    title: str
    body: str
    url: str
    # Same tag replaces the older notification of the same session on the phone.
    tag: str


# Sent with `!commands` that finished while Claude was free: it looks at them without being asked.
COMMAND_REVIEW = "Rodei o comando acima. Analise o resultado."


class CommandRun(BaseModel):
    """A `!command` the person ran in the session's folder, outside Claude."""

    id: str
    running: bool = True
    exit_code: int | None = None
    stopped: bool = False


class ChatEntry(BaseModel):
    kind: EntryKind
    text: str
    at: datetime
    tool: str | None = None
    # Pairs a tool with its result: parallel ones finish out of order.
    tool_use_id: str | None = None
    # A tool's raw input (the command, the path): text says what it does in words.
    detail: str | None = None
    # What the person attached, or what a tool read (a screenshot): shown as thumbnails.
    images: list[Image] = Field(default_factory=list)
    # Other files the person attached, saved where Claude reads them.
    files: list[AttachedFile] = Field(default_factory=list)
    # Set on a COMMAND entry: text is the command, detail what it printed so far.
    run: CommandRun | None = None


class Session(BaseModel):
    id: str
    title: str
    cwd: str
    account: Account
    status: SessionStatus
    claude_session_id: str | None = None
    pending: PermissionRequest | None = None
    last_activity: str = ""
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    waiting_since: datetime | None = None
    origin: Origin = Origin.COCKPIT
    live_in_terminal: bool = False
    # The latest messages the CLI has not picked up yet: sent while a turn was running.
    # Messages sent while running that the CLI has not picked up yet, oldest first.
    queue: list[QueuedMessage] = Field(default_factory=list)
    # The running turn, as the terminal's status line shows it.
    turn_started_at: datetime | None = None
    turn_tokens: int = 0
    permission_mode: PermissionMode = PermissionMode.AUTO
    # None is the account's default model.
    model: ModelChoice | None = ModelChoice.OPUS
    # None is the model's default effort.
    effort: Effort | None = None
    tasks: list[BackgroundTask] = []
    # Slash commands and skills the CLI reported for this session.
    commands: list[str] = []
    # Share of the context window in use after the last turn, as /context shows it.
    context_percent: int | None = None
    # The verdict that closed the last turn ("Pronto?" / "Você precisa:"), when it had one.
    handoff: Handoff | None = None
    # Hidden from the board until it is resumed or brought back.
    archived: bool = False
    # Kept at the top of the menu, above the folders.
    pinned: bool = False
    # When the user last had this session open in front of them.
    seen_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def seen(self) -> bool:
        """A finished turn already read: it stops asking for the user. A pending request never is."""
        return (
            self.status is SessionStatus.WAITING
            and self.pending is None
            and self.waiting_since is not None
            and self.seen_at is not None
            and self.seen_at >= self.waiting_since
        )

    def see(self, now: datetime) -> None:
        self.seen_at = now

    @property
    def is_open(self) -> bool:
        return self.status in (SessionStatus.RUNNING, SessionStatus.WAITING)

    def touch(self, activity: str, now: datetime) -> None:
        self.last_activity = activity
        self.updated_at = now

    def start_turn(self, message: QueuedMessage, now: datetime, urgent: bool = False) -> bool:
        """True when the message joined the CLI's queue, as typed in the terminal while running.

        urgent: it cuts the running turn, so the CLI takes it ahead of the queue."""
        if not self.is_open or self.pending is not None:
            raise InvalidStateError(self.status)
        queued = self.status is SessionStatus.RUNNING
        if queued:
            self.queue.insert(0 if urgent else len(self.queue), message)
        else:
            self._begin(now)
        self.status = SessionStatus.RUNNING
        self.waiting_since = None
        self.updated_at = now
        return queued

    def _begin(self, now: datetime) -> None:
        self.turn_started_at = now
        self.turn_tokens = 0

    def take_message(self, message_id: str) -> QueuedMessage | None:
        """Leaves the queue; None when it was not waiting there (it started a turn, or is gone)."""
        for index, message in enumerate(self.queue):
            if message.id == message_id:
                return self.queue.pop(index)
        return None

    def work(self, now: datetime) -> None:
        """Live output means a turn is on, even one that came after the turn was handed back."""
        if self.status is not SessionStatus.WAITING or self.pending is not None:
            return
        self._begin(now)
        self.status = SessionStatus.RUNNING
        self.waiting_since = None
        self.updated_at = now

    def end_turn(self, claude_session_id: str, summary: str, now: datetime) -> bool:
        """True when the turn comes back to the user."""
        if self.status is not SessionStatus.RUNNING:
            return False
        self.claude_session_id = claude_session_id
        # Idle means the CLI ran whatever was queued.
        self.queue = []
        self.turn_started_at = None
        self.status = SessionStatus.WAITING
        self.waiting_since = now
        self.touch(summary, now)
        return True

    def ask_permission(self, request: PermissionRequest, now: datetime) -> None:
        self.pending = request
        self.status = SessionStatus.WAITING
        self.waiting_since = now
        self.touch("Pede permissão: " + request.summary, now)

    def settle_permission(self, request_id: str, now: datetime) -> PermissionRequest:
        if self.pending is None or self.pending.id != request_id:
            raise StalePermissionError(request_id)
        request = self.pending
        self.pending = None
        self.status = SessionStatus.RUNNING
        self.waiting_since = None
        self.updated_at = now
        return request

    def pause(self, now: datetime) -> None:
        self.pending = None
        self.queue = []
        self.turn_started_at = None
        self.tasks = []
        self.status = SessionStatus.PAUSED
        self.waiting_since = None
        self.touch("Pausada", now)

    def start_task(self, task: BackgroundTask) -> None:
        self.tasks = [t for t in self.tasks if t.id != task.id] + [task]

    def finish_task(self, task_id: str) -> bool:
        """False when the task was not listed: nothing changed."""
        left = [t for t in self.tasks if t.id != task_id]
        if len(left) == len(self.tasks):
            return False
        self.tasks = left
        return True

    def reconnect(self) -> None:
        """The CLI outlived a restart: a question it still waits on is asked again, under a new id."""
        if self.pending is None:
            return
        self.pending = None
        self.status = SessionStatus.RUNNING
        self.waiting_since = None

    def resume(self, now: datetime) -> None:
        self.archived = False
        self.status = SessionStatus.WAITING
        self.error = None
        self.waiting_since = now
        self.touch("Retomada. Sua vez.", now)

    def crash(self, error: str, now: datetime) -> None:
        self.pending = None
        self.queue = []
        self.turn_started_at = None
        self.tasks = []
        self.status = SessionStatus.CRASHED
        self.error = error
        self.waiting_since = now
        self.touch("A sessão caiu", now)


class UsageWindow(StrEnum):
    FIVE_HOUR = "five_hour"
    SEVEN_DAY = "seven_day"


class PlanUsage(BaseModel):
    """How much of a plan limit an account has used, as claude.ai reports it."""

    account: Account
    window: UsageWindow
    used_pct: float
    resets_at: datetime | None = None


class FileChange(StrEnum):
    MODIFIED = "modified"
    ADDED = "added"
    DELETED = "deleted"
    RENAMED = "renamed"
    UNTRACKED = "untracked"


class ChangedFile(BaseModel):
    path: str
    change: FileChange
    # None for a binary or untracked file: git counts no lines for it.
    added: int | None = None
    removed: int | None = None


class Checks(StrEnum):
    OK = "pass"
    FAIL = "fail"
    PENDING = "pending"


class PullRequest(BaseModel):
    number: int
    url: str
    state: str
    checks: Checks | None = None


class Changes(BaseModel):
    """What the session's folder has changed, as git and GitHub see it now."""

    repo: bool
    branch: str | None = None
    files: list[ChangedFile] = []
    pr: PullRequest | None = None


class FolderListing(BaseModel):
    path: str
    # None at the top: the picker never goes above the home folder.
    parent: str | None = None
    folders: list[str] = []


class AgentStatus(StrEnum):
    OK = "ok"
    FAILING = "failing"
    STOPPED = "stopped"


class Agent(BaseModel):
    id: str
    name: str
    description: str
    status: AgentStatus
    last_run: AwareDatetime | None
    failing_since: AwareDatetime | None
    interval_minutes: int
    alerts_today: int
    seen_today: int
    has_settings: bool = False


class AgentAlert(BaseModel):
    sent_at: AwareDatetime
    author: str
    place: str
    link: str
    summary: str
    category: str


class AgentDetail(Agent):
    alerts: list[AgentAlert]
    rules: str | None
    rules_hint: str = ""
    rules_unreadable: bool = False
