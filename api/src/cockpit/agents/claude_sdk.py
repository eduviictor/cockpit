import asyncio
import contextlib
import logging
import os
import re
import shutil
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    TERMINAL_TASK_STATUSES,
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    TaskNotificationMessage,
    TaskStartedMessage,
    TaskUpdatedMessage,
    TextBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    get_session_messages,
)
from claude_agent_sdk.types import PermissionResult, PermissionRuleValue, PermissionUpdate
from pydantic import ValidationError

from cockpit.agents.host_transport import HostTransport
from cockpit.core.activity import describe
from cockpit.core.danger import summarize
from cockpit.core.models import (
    COMMAND_REVIEW,
    Account,
    AttachedFile,
    BackgroundTask,
    ChatEntry,
    CommandRun,
    Effort,
    EntryKind,
    Image,
    McpServer,
    McpStatus,
    ModelChoice,
    PermissionMode,
    Session,
    TaskKind,
)
from cockpit.core.ports import AgentHandle, AgentListener

logger = logging.getLogger(__name__)

_RESULT_LIMIT = 2000
# Makes the CLI report running/idle: a result alone does not end the turn when messages queued.
_STATE_EVENTS = {"CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS": "1"}
# The CLI's own folder (~/.claude) holds the personal account, or, on a machine whose only login is
# the work one, COCKPIT_DEFAULT_ACCOUNT=work. Pointing CLAUDE_CONFIG_DIR at ~/.claude explicitly
# makes the CLI run onboarding again, so that account never gets one.
DEFAULT_ACCOUNT = Account(os.environ.get("COCKPIT_DEFAULT_ACCOUNT", Account.PERSONAL))
CONFIG_DIRS: dict[Account, str] = (
    {} if DEFAULT_ACCOUNT is Account.WORK else {Account.WORK: "~/.claude-work"}
)
ACCOUNTS = [account for account in Account if account is DEFAULT_ACCOUNT or account in CONFIG_DIRS]


def _config_env(account: Account) -> dict[str, str]:
    folder = CONFIG_DIRS.get(account)
    return {"CLAUDE_CONFIG_DIR": str(Path(folder).expanduser())} if folder else {}


@contextlib.contextmanager
def account_env(account: Account) -> Iterator[None]:
    """Points the SDK's transcript readers at the account; they read os.environ."""
    saved = os.environ.get("CLAUDE_CONFIG_DIR")
    os.environ.pop("CLAUDE_CONFIG_DIR", None)
    os.environ.update(_config_env(account))
    try:
        yield
    finally:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        if saved is not None:
            os.environ["CLAUDE_CONFIG_DIR"] = saved


def _images(content: object) -> list[Image]:
    """Base64 images in a message or a tool result; one the cockpit cannot show is left out."""
    parts = content if isinstance(content, list) else []
    images: list[Image] = []
    for part in parts:
        source = (
            part.get("source") if isinstance(part, dict) and part.get("type") == "image" else None
        )
        if not isinstance(source, dict) or source.get("type") != "base64":
            continue
        try:
            images.append(Image.model_validate(source))
        except ValidationError:
            logger.info("left out an image the cockpit cannot show")
    return images


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content[:_RESULT_LIMIT]
    if isinstance(content, list):
        parts = [p.get("text", "") for p in content if isinstance(p, dict)]
        return "\n".join(str(p) for p in parts if p)[:_RESULT_LIMIT]
    return ""


def _allow_rules(suggestions: Sequence[PermissionUpdate]) -> list[PermissionRuleValue]:
    return [
        rule
        for update in suggestions
        if update.type == "addRules" and update.behavior == "allow"
        for rule in update.rules or []
    ]


def _rule_label(rule: PermissionRuleValue) -> str:
    return rule.rule_content or rule.tool_name


def _commands(init: Mapping[str, object]) -> list[str]:
    """Commands that work from the phone: terminal-bound ones (like exit) are left out."""
    listed, terminal = init.get("slash_commands"), init.get("terminal_slash_commands")
    names = [c for c in listed if isinstance(c, str)] if isinstance(listed, list) else []
    local = set(terminal) if isinstance(terminal, list) else set()
    return sorted(set(names) - local)


def _tool_entry(
    tool: str, tool_input: Mapping[str, object], at: datetime, tool_use_id: str | None
) -> ChatEntry:
    return ChatEntry(
        kind=EntryKind.TOOL_USE,
        text=describe(tool, tool_input),
        at=at,
        tool=tool,
        tool_use_id=tool_use_id,
        detail=summarize(tool, tool_input),
    )


def _entries_from_blocks(blocks: list[Any], at: datetime, from_user: bool) -> list[ChatEntry]:
    entries: list[ChatEntry] = []
    for block in blocks:
        if isinstance(block, TextBlock) and block.text.strip() and not from_user:
            entries.append(ChatEntry(kind=EntryKind.ASSISTANT, text=block.text, at=at))
        elif isinstance(block, ToolUseBlock):
            entries.append(_tool_entry(block.name, block.input, at, block.id))
        elif isinstance(block, ToolResultBlock):
            entries.append(
                ChatEntry(
                    kind=EntryKind.TOOL_RESULT,
                    text=_result_text(block.content),
                    at=at,
                    tool_use_id=block.tool_use_id,
                    images=_images(block.content),
                )
            )
    return entries


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _entry_from_part(
    part: Mapping[str, object], text_kind: EntryKind, at: datetime
) -> ChatEntry | None:
    part_type = part.get("type")
    if part_type == "tool_use":
        name = str(part.get("name", ""))
        raw_input = part.get("input")
        tool_input: dict[str, object] = raw_input if isinstance(raw_input, dict) else {}
        return _tool_entry(name, tool_input, at, _text_or_none(part.get("id")))
    if part_type == "tool_result":
        content = part.get("content")
        return ChatEntry(
            kind=EntryKind.TOOL_RESULT,
            text=_result_text(content),
            at=at,
            tool_use_id=_text_or_none(part.get("tool_use_id")),
            images=_images(content),
        )
    return None


# The CLI's own opening for the summary it writes when the context fills up.
_COMPACT_SUMMARY = "This session is being continued from a previous conversation"


def _compact_notice(text: str, at: datetime) -> ChatEntry | None:
    """The CLI saves its summary of the conversation as if the person said it; it is a notice."""
    if not text.lstrip().startswith(_COMPACT_SUMMARY):
        return None
    return ChatEntry(
        kind=EntryKind.NOTICE, text="Conversa resumida para liberar espaço", at=at, detail=text
    )


_TASK_STATUS = re.compile(r"<task-notification>.*?<status>(\w+)</status>", re.S)
_TASK_ENDINGS = {"failed": "falhou", "killed": "foi parada"}


def _task_notice(text: str, at: datetime) -> ChatEntry | None:
    """The CLI tells the model a background task ended as if the person said it; it is a notice."""
    if not text.lstrip().startswith("<task-notification>"):
        return None
    found = _TASK_STATUS.search(text)
    ending = _TASK_ENDINGS.get(found.group(1) if found else "", "terminou")
    return ChatEntry(kind=EntryKind.NOTICE, text=f"Tarefa em segundo plano {ending}", at=at)


def _entries_from_text(text: str, kind: EntryKind, at: datetime) -> list[ChatEntry]:
    if kind is EntryKind.USER and (notice := _task_notice(text, at) or _compact_notice(text, at)):
        return [notice]
    if kind is not EntryKind.USER:
        return [ChatEntry(kind=kind, text=text, at=at)] if text.strip() else []
    commands, text = _shell_runs(text, at)
    # The cockpit's own ask to look at finished commands: the command rows already say it.
    text = "" if commands and text.strip() == COMMAND_REVIEW else text
    return [*commands, *_said(text, at)]


def _said(text: str, at: datetime) -> list[ChatEntry]:
    files = [AttachedFile(name=Path(p).name, path=p) for p in _FILE.findall(text)]
    text = _FILE.sub("", text).strip() if files else text
    return (
        [ChatEntry(kind=EntryKind.USER, text=text, at=at, files=files)]
        if text.strip() or files
        else []
    )


_FILE = re.compile(r"\s*<attached-file>(.*?)</attached-file>")


_BASH = re.compile(r"<bash-(input|stdout|stderr)>(.*?)</bash-\1>\s*", re.S)


def _shell_runs(text: str, at: datetime) -> tuple[list[ChatEntry], str]:
    """`!commands` as the terminal (and the cockpit) write them, and what was said besides."""
    commands: list[ChatEntry] = []
    for match in _BASH.finditer(text):
        part, body = match.group(1), match.group(2)
        if part == "input" or not commands:
            commands.append(_command(body if part == "input" else "", at))
        if part != "input":
            commands[-1].detail = (commands[-1].detail or "") + body
    for command in commands:
        _read_outcome(command)
    return (commands, _BASH.sub("", text).strip()) if commands else ([], text)


# How a cockpit `!command` ended, written at the end of its output for Claude.
_OUTCOME = re.compile(r"\n\[(?:código de saída: (-?\d+)|interrompido)\]\Z")


def _read_outcome(command: ChatEntry) -> None:
    if command.run is None or (found := _OUTCOME.search(command.detail or "")) is None:
        return
    command.detail = (command.detail or "")[: found.start()]
    if found.group(1) is None:
        command.run.stopped = True
    else:
        command.run.exit_code = int(found.group(1))


def _command(text: str, at: datetime) -> ChatEntry:
    run = CommandRun(id=str(uuid.uuid4()), running=False)
    return ChatEntry(kind=EntryKind.COMMAND, text=text, detail="", at=at, run=run)


def _joined(entries: list[ChatEntry]) -> list[ChatEntry]:
    """The terminal writes a command and its output as two messages: show them as one run."""
    joined: list[ChatEntry] = []
    for entry in entries:
        last = joined[-1] if joined else None
        if (
            entry.kind is EntryKind.COMMAND
            and not entry.text
            and last
            and last.run
            and not last.detail
        ):
            last.detail = entry.detail
            continue
        joined.append(entry)
    return joined


def _entries_from_part(
    part: Mapping[str, object], text_kind: EntryKind, at: datetime
) -> list[ChatEntry]:
    if part.get("type") == "text":
        return _entries_from_text(str(part.get("text", "")), text_kind, at)
    return [entry] if (entry := _entry_from_part(part, text_kind, at)) else []


def _entries_from_raw(role: str, content: object, at: datetime) -> list[ChatEntry]:
    text_kind = EntryKind.USER if role == "user" else EntryKind.ASSISTANT
    if isinstance(content, str):
        return _entries_from_text(content, text_kind, at)
    parts = content if isinstance(content, list) else []
    entries = [
        e for p in parts if isinstance(p, dict) for e in _entries_from_part(p, text_kind, at)
    ]
    return _with_attached(entries, _images(parts), at) if role == "user" else entries


def _with_attached(entries: list[ChatEntry], images: list[Image], at: datetime) -> list[ChatEntry]:
    """What the person attached goes with what they wrote, or alone when they wrote nothing."""
    if not images:
        return entries
    said = next((e for e in entries if e.kind is EntryKind.USER), None)
    if said is None:
        return [ChatEntry(kind=EntryKind.USER, text="", at=at, images=images), *entries]
    said.images = images
    return entries


_TASK_KINDS = {"local_bash": TaskKind.SHELL, "local_agent": TaskKind.AGENT}


async def _one(message: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    yield message


def _written(event: Mapping[str, Any]) -> tuple[str, bool] | None:
    """The text in a stream event, and whether it starts a message; None for any other event."""
    if event["type"] == "content_block_start" and event["content_block"]["type"] == "text":
        return event["content_block"]["text"], True
    if event["type"] == "content_block_delta" and event["delta"]["type"] == "text_delta":
        return event["delta"]["text"], False
    return None


class ClaudeSdkHandle:
    def __init__(
        self, client: ClaudeSDKClient, stop: Callable[[], Awaitable[None]] | None = None
    ) -> None:
        self._client = client
        # Ends the CLI for good when it runs in the sessions host, where disconnecting only detaches.
        self._stop = stop
        self.closing = False
        self.reader: asyncio.Task[None] | None = None

    async def send(
        self, message_id: str, text: str, images: Sequence[Image] = (), now: bool = False
    ) -> None:
        blocks: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": i.media_type, "data": i.data},
            }
            for i in images
        ]
        if text:
            blocks.append({"type": "text", "text": text})
        message: dict[str, Any] = {
            "type": "user",
            "uuid": message_id,
            "message": {"role": "user", "content": blocks},
        }
        if now:
            # The CLI's own queue priority: it cuts the running turn and takes this one next.
            message["priority"] = "now"
        await self._client.query(_one(message))

    async def interrupt(self) -> None:
        await self._client.interrupt()

    async def read_queue(self) -> bool:
        # shortcut: the SDK's interrupt() takes no options; this is its request with the CLI's
        # send-now flag. Swap for the public method once the SDK ships one.
        response = await self._client._query._send_control_request(  # type: ignore[union-attr]
            {"subtype": "interrupt", "send_now": True}
        )
        # With an empty queue the CLI answers "nothing_waiting" and leaves the turn running.
        return bool(response.get("send_now") != "nothing_waiting")

    async def cancel(self, message_id: str) -> bool:
        # shortcut: the SDK has no method for it; this is the request the CLI documents.
        # Swap for the public method once the SDK ships one.
        response = await self._client._query._send_control_request(  # type: ignore[union-attr]
            {"subtype": "cancel_async_message", "message_uuid": message_id}
        )
        return response.get("cancelled") is True

    async def background(self) -> None:
        # shortcut: the SDK has no method for it; this is the request Remote Control sends.
        # Swap for the public method once the SDK ships one.
        await self._client._query._send_control_request(  # type: ignore[union-attr]
            {"subtype": "background_tasks"}
        )

    async def set_permission_mode(self, mode: PermissionMode) -> None:
        await self._client.set_permission_mode(mode.value)

    async def set_model(self, model: ModelChoice | None) -> None:
        await self._client.set_model(model.value if model else None)

    async def set_effort(self, effort: Effort | None) -> None:
        # shortcut: the SDK has no set_effort yet; this is the request Remote Control uses for it.
        # Swap for the public method once the SDK ships one.
        await self._client._query._send_control_request(  # type: ignore[union-attr]
            {
                "subtype": "apply_flag_settings",
                "settings": {"effortLevel": effort.value if effort else None},
            }
        )

    async def mcp_servers(self) -> list[McpServer]:
        status = await self._client.get_mcp_status()
        return [
            McpServer(name=s["name"], status=McpStatus(s["status"]), error=s.get("error"))
            for s in status["mcpServers"]
            # A status a newer CLI adds is left out rather than failing the whole list.
            if s.get("status") in McpStatus
        ]

    async def close(self) -> None:
        self.closing = True
        try:
            await self._client.interrupt()
        except Exception:
            logger.debug("interrupt on close failed", exc_info=True)
        try:
            await self._client.disconnect()
        finally:
            if self._stop is not None:
                await self._stop()
        # A crash reported by the reader closes the handle from inside that same task.
        if self.reader is not None and self.reader is not asyncio.current_task():
            self.reader.cancel()


class ClaudeSdkAgent:
    def __init__(
        self, now: Callable[[], datetime], host: Path | None = None, readable: Sequence[Path] = ()
    ) -> None:
        self._now = now
        # Folders outside the session's own that Claude reads freely: the attachments.
        self._readable = list(readable)
        self._cli = shutil.which("claude")
        # Without a sessions host, each CLI is this process's child and dies with it.
        self._host = host

    async def open(self, session: Session, listener: AgentListener) -> AgentHandle:
        async def can_use_tool(
            tool: str, tool_input: dict[str, Any], context: ToolPermissionContext
        ) -> PermissionResult:
            rules = _allow_rules(context.suggestions)
            decision = await listener.on_permission(
                session.id, tool, tool_input, [_rule_label(r) for r in rules]
            )
            if not decision.allow:
                return PermissionResultDeny(message=decision.message)
            if decision.answers is not None:
                return PermissionResultAllow(
                    updated_input={**tool_input, "answers": decision.answers}
                )
            if decision.remember and rules:
                # Kept in memory for this session only: the project's settings files stay untouched.
                remember = PermissionUpdate(
                    type="addRules", rules=rules, behavior="allow", destination="session"
                )
                return PermissionResultAllow(
                    updated_input=tool_input, updated_permissions=[remember]
                )
            return PermissionResultAllow(updated_input=tool_input)

        options = ClaudeAgentOptions(
            cwd=session.cwd,
            add_dirs=list(self._readable),
            env={**_config_env(session.account), **_STATE_EVENTS},
            resume=session.claude_session_id,
            permission_mode=session.permission_mode.value,
            model=session.model.value if session.model else None,
            effort=session.effort.value if session.effort else None,
            can_use_tool=can_use_tool,
            cli_path=self._cli,
            setting_sources=["user", "project", "local"],
            # The CLI echoes each message as it picks it up: how a queued one leaves the queue.
            extra_args={"replay-user-messages": None},
            # Text as it is written, not only each finished block.
            include_partial_messages=True,
        )
        if self._host is None:
            client = ClaudeSDKClient(options)
            handle = ClaudeSdkHandle(client)
        else:
            transport = HostTransport(self._host, session.id, options)
            client = ClaudeSDKClient(options, transport=transport)
            handle = ClaudeSdkHandle(client, stop=transport.kill)
        try:
            await client.connect()
        except Exception:
            # The host may have started the CLI already; a retry would only find that stuck one.
            if handle._stop is not None:
                await handle._stop()
            raise
        handle.reader = asyncio.create_task(self._read(session.id, client, handle, listener))
        return handle

    async def _read(
        self,
        session_id: str,
        client: ClaudeSDKClient,
        handle: ClaudeSdkHandle,
        listener: AgentListener,
    ) -> None:
        last_text = ""
        turn = Turn()
        try:
            async for message in client.receive_messages():
                last_text = await self._dispatch(session_id, message, last_text, listener, turn)
                if isinstance(message, ResultMessage):
                    await self._report_context(session_id, client, listener)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not handle.closing:
                logger.exception("session %s reader failed", session_id)
                await listener.on_crash(session_id, type(exc).__name__)
            return
        if not handle.closing:
            await listener.on_crash(session_id, "O processo do Claude Code encerrou.")

    async def _report_context(
        self, session_id: str, client: ClaudeSDKClient, listener: AgentListener
    ) -> None:
        try:
            usage = await client.get_context_usage()
        except Exception:
            # Only feeds an indicator; an older CLI without the request must not end the session.
            logger.warning("session %s context usage unavailable", session_id, exc_info=True)
            return
        percentage = usage.get("percentage")
        if isinstance(percentage, int | float):
            await listener.on_context(session_id, round(percentage))

    async def _dispatch(
        self,
        session_id: str,
        message: object,
        last_text: str,
        listener: AgentListener,
        turn: "Turn",
    ) -> str:
        """Forwards one SDK message; returns the latest assistant text of the turn."""
        if await self._dispatch_system(session_id, message, listener, turn):
            return last_text
        if isinstance(message, ResultMessage):
            turn.result = (message.session_id, message.result or last_text)
            # Without state events (older CLI) the result is all there is.
            if turn.state != "running":
                await turn.end(session_id, listener)
            return ""
        if isinstance(message, StreamEvent):
            await self._dispatch_stream(session_id, message, listener, turn)
            return last_text
        if isinstance(message, AssistantMessage):
            tokens = turn.count(message.message_id, message.usage)
            if tokens is not None:
                await listener.on_tokens(session_id, tokens)
        return await self._dispatch_chat(session_id, message, last_text, listener)

    async def _dispatch_stream(
        self, session_id: str, message: StreamEvent, listener: AgentListener, turn: "Turn"
    ) -> None:
        # A subagent writes to whoever called it, not to the person.
        if message.parent_tool_use_id is not None:
            return
        event = message.event
        if event["type"] == "message_start":
            turn.message_id = event["message"]["id"]
        elif event["type"] == "message_delta":
            # The only event with the message's real output count.
            tokens = turn.count(turn.message_id, event.get("usage"))
            if tokens is not None:
                await listener.on_tokens(session_id, tokens)
        elif (piece := _written(event)) is not None:
            await listener.on_text(session_id, *piece)

    async def _dispatch_chat(
        self, session_id: str, message: object, last_text: str, listener: AgentListener
    ) -> str:
        if not isinstance(message, AssistantMessage | UserMessage):
            return last_text
        if isinstance(message, UserMessage) and _is_echo(message):
            if (notice := _task_notice(_plain(message.content), self._now())) is not None:
                await listener.on_entry(session_id, notice)
                return last_text
            # Every message we send carries an id; one typed elsewhere, or an interrupt, has its own.
            if message.uuid is not None:
                await listener.on_message_taken(session_id, message.uuid)
            return last_text
        if not isinstance(message.content, list):
            return last_text
        from_user = isinstance(message, UserMessage)
        for entry in _entries_from_blocks(message.content, self._now(), from_user):
            if entry.kind is EntryKind.ASSISTANT:
                last_text = entry.text
            await listener.on_entry(session_id, entry)
        return last_text

    async def _dispatch_system(
        self, session_id: str, message: object, listener: AgentListener, turn: "Turn"
    ) -> bool:
        """True when the message was session metadata or a task event, not conversation."""
        if isinstance(message, SystemMessage) and message.subtype == "session_state_changed":
            turn.state = message.data.get("state")
            if turn.state == "idle":
                await turn.end(session_id, listener)
            return True
        if isinstance(message, SystemMessage) and message.subtype == "init":
            claude_session_id = message.data.get("session_id")
            if isinstance(claude_session_id, str):
                await listener.on_session_id(session_id, claude_session_id)
            await listener.on_commands(session_id, _commands(message.data))
            return True
        return await self._dispatch_task(session_id, message, listener)

    async def _dispatch_task(
        self, session_id: str, message: object, listener: AgentListener
    ) -> bool:
        if isinstance(message, TaskStartedMessage):
            task = BackgroundTask(
                id=message.task_id,
                kind=_TASK_KINDS.get(message.task_type or "", TaskKind.OTHER),
                description=message.description,
                started_at=self._now(),
            )
            await listener.on_task_started(session_id, task)
            return True
        # A finished task may report only through task_updated; both forms clear it.
        if isinstance(message, TaskNotificationMessage) or (
            isinstance(message, TaskUpdatedMessage) and message.status in TERMINAL_TASK_STATUSES
        ):
            await listener.on_task_done(session_id, message.task_id)
            return True
        return False

    def history(self, session: Session) -> list[ChatEntry]:
        if session.claude_session_id is None:
            return []
        # The SDK reads the transcript folder from os.environ. This runs on the event loop
        # without awaiting, so no session can spawn while the variable is swapped.
        with account_env(session.account):
            messages = get_session_messages(session.claude_session_id, directory=session.cwd)
        entries: list[ChatEntry] = []
        for message in messages:
            raw: Mapping[str, object] = message.message if isinstance(message.message, dict) else {}
            entries.extend(_entries_from_raw(message.type, raw.get("content"), session.updated_at))
        return _joined(entries)


def _plain(content: str | list[Any]) -> str:
    if isinstance(content, str):
        return content
    return "".join(b.text for b in content if isinstance(b, TextBlock))


def _is_echo(message: UserMessage) -> bool:
    """A person's message read back by the CLI, plain text or blocks; tool results are not."""
    content = message.content
    return isinstance(content, str) or not any(isinstance(b, ToolResultBlock) for b in content)


class Turn:
    """Holds a result until the CLI goes idle: messages queued mid-turn run after it.

    Relies on the CLI ending every turn, interrupts included, with a result and then idle.
    """

    def __init__(self) -> None:
        self.state: str | None = None
        self.result: tuple[str, str] | None = None
        # Output tokens per API message: each of its content blocks repeats the running count.
        self.tokens: dict[str, int] = {}
        # The API message being streamed: its closing usage does not repeat the id.
        self.message_id: str | None = None

    def count(self, message_id: str | None, usage: Mapping[str, Any] | None) -> int | None:
        """The turn's output tokens so far, None when this message adds nothing new."""
        output = (usage or {}).get("output_tokens")
        if not isinstance(output, int) or message_id is None:
            return None
        if self.tokens.get(message_id, 0) >= output:
            return None
        self.tokens[message_id] = output
        return sum(self.tokens.values())

    async def end(self, session_id: str, listener: AgentListener) -> None:
        if self.result is None:
            return
        claude_session_id, summary = self.result
        self.result = None
        self.tokens = {}
        await listener.on_turn_end(session_id, claude_session_id, summary)
