import asyncio
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any, ClassVar, cast

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ContentBlock,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    TaskNotificationMessage,
    TaskStartedMessage,
    TaskUpdatedMessage,
    TextBlock,
    ThinkingBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from claude_agent_sdk.types import PermissionRuleValue, PermissionUpdate, SessionMessage
from fakes import NOW

from cockpit.agents import claude_sdk
from cockpit.agents.claude_sdk import (
    ClaudeSdkAgent,
    ClaudeSdkHandle,
    Turn,
    _config_env,
    _entries_from_blocks,
    _entries_from_part,
    _entries_from_raw,
    _entries_from_text,
    _entry_from_part,
    _joined,
    _result_text,
)
from cockpit.agents.host_transport import HostTransport
from cockpit.core.models import (
    COMMAND_REVIEW,
    Account,
    BackgroundTask,
    ChatEntry,
    Effort,
    EntryKind,
    Image,
    McpServer,
    McpStatus,
    ModelChoice,
    PermissionMode,
    Session,
    SessionStatus,
    TaskKind,
)
from cockpit.core.ports import PermissionDecision

LIMIT = 2000


def make_session(
    account: Account = Account.PERSONAL, claude_session_id: str | None = "c1"
) -> Session:
    return Session(
        id="s1",
        title="t",
        cwd="/work/proj",
        account=account,
        status=SessionStatus.RUNNING,
        claude_session_id=claude_session_id,
        created_at=NOW,
        updated_at=NOW,
    )


def entry(
    kind: EntryKind, text: str, tool: str | None = None, use_id: str | None = None
) -> ChatEntry:
    return ChatEntry(kind=kind, text=text, at=NOW, tool=tool, tool_use_id=use_id)


def tool_entry(text: str, tool: str, detail: str, use_id: str | None = None) -> ChatEntry:
    return ChatEntry(
        kind=EntryKind.TOOL_USE, text=text, at=NOW, tool=tool, tool_use_id=use_id, detail=detail
    )


def stream(event: dict[str, Any], parent: str | None = None) -> StreamEvent:
    return StreamEvent(uuid="u", session_id="c1", event=event, parent_tool_use_id=parent)


def text_start(text: str = "") -> dict[str, Any]:
    return {"type": "content_block_start", "content_block": {"type": "text", "text": text}}


def text_delta(text: str) -> dict[str, Any]:
    return {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}


def result_message(result: str | None, session_id: str = "c9") -> ResultMessage:
    return ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=False,
        num_turns=1,
        session_id=session_id,
        result=result,
    )


def assistant(
    *blocks: TextBlock | ThinkingBlock | ToolUseBlock | ToolResultBlock,
) -> AssistantMessage:
    return AssistantMessage(content=list(blocks), model="m")


SUGGESTIONS = [
    PermissionUpdate(
        type="addRules",
        rules=[PermissionRuleValue(tool_name="Bash", rule_content="uv run pytest:*")],
        behavior="allow",
        destination="localSettings",
    ),
    PermissionUpdate(type="setMode", mode="acceptEdits", destination="session"),
    PermissionUpdate(
        type="addRules",
        rules=[PermissionRuleValue(tool_name="Bash", rule_content="rm:*")],
        behavior="deny",
    ),
    PermissionUpdate(
        type="addRules", rules=[PermissionRuleValue(tool_name="WebFetch")], behavior="allow"
    ),
]


class FakeListener:
    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []
        self.decision = PermissionDecision(allow=True)
        self.permission_args: list[tuple[str, str, Mapping[str, object]]] = []
        self.rules: list[Sequence[str]] = []

    async def on_entry(self, session_id: str, entry: ChatEntry) -> None:
        self.events.append(("entry", session_id, entry))

    async def on_session_id(self, session_id: str, claude_session_id: str) -> None:
        self.events.append(("session_id", session_id, claude_session_id))

    async def on_commands(self, session_id: str, commands: list[str]) -> None:
        self.events.append(("commands", session_id, commands))

    async def on_turn_end(self, session_id: str, claude_session_id: str, summary: str) -> None:
        self.events.append(("turn_end", session_id, claude_session_id, summary))

    async def on_context(self, session_id: str, percent: int) -> None:
        self.events.append(("context", session_id, percent))

    async def on_permission(
        self,
        session_id: str,
        tool: str,
        tool_input: Mapping[str, object],
        rules: Sequence[str] = (),
    ) -> PermissionDecision:
        self.permission_args.append((session_id, tool, tool_input))
        self.rules.append(rules)
        return self.decision

    async def on_crash(self, session_id: str, error: str) -> None:
        self.events.append(("crash", session_id, error))

    async def on_task_started(self, session_id: str, task: BackgroundTask) -> None:
        self.events.append(("task", session_id, task))

    async def on_task_done(self, session_id: str, task_id: str) -> None:
        self.events.append(("task_done", session_id, task_id))

    async def on_message_taken(self, session_id: str, message_id: str) -> None:
        self.events.append(("taken", session_id, message_id))

    async def on_tokens(self, session_id: str, tokens: int) -> None:
        self.events.append(("tokens", session_id, tokens))

    async def on_text(self, session_id: str, text: str, start: bool) -> None:
        self.events.append(("text", session_id, text, start))


class FakeClient:
    instances: ClassVar[list["FakeClient"]] = []
    connect_error: ClassVar[Exception | None] = None

    def __init__(
        self, options: ClaudeAgentOptions | None = None, transport: object | None = None
    ) -> None:
        self.options = options
        self.transport = transport
        self.calls: list[tuple[Any, ...]] = []
        self.messages: list[object] = []
        self.receive_error: BaseException | None = None
        self.interrupt_error: Exception | None = None
        self.control_response: dict[str, Any] = {}
        self.disconnect_error: Exception | None = None
        self.context: dict[str, Any] | Exception = {"percentage": 12.6}
        self._query = self
        FakeClient.instances.append(self)

    async def _send_control_request(self, request: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("control", request))
        return self.control_response

    async def connect(self) -> None:
        self.calls.append(("connect",))
        if FakeClient.connect_error is not None:
            raise FakeClient.connect_error

    async def query(self, prompt: str | AsyncIterator[dict[str, Any]]) -> None:
        if isinstance(prompt, str):
            self.calls.append(("query", prompt))
            return
        self.calls.append(("query", [m async for m in prompt]))

    async def interrupt(self) -> None:
        self.calls.append(("interrupt",))
        if self.interrupt_error is not None:
            raise self.interrupt_error

    async def disconnect(self) -> None:
        self.calls.append(("disconnect",))
        if self.disconnect_error is not None:
            raise self.disconnect_error

    async def set_permission_mode(self, mode: str) -> None:
        self.calls.append(("mode", mode))

    async def set_model(self, model: str | None) -> None:
        self.calls.append(("model", model))

    async def get_mcp_status(self) -> dict[str, Any]:
        return {
            "mcpServers": [
                {"name": "github", "status": "connected", "scope": "user"},
                {"name": "jira", "status": "failed", "error": "401"},
                {"name": "novo", "status": "sleeping"},
            ]
        }

    async def get_context_usage(self) -> dict[str, Any]:
        self.calls.append(("context",))
        if isinstance(self.context, Exception):
            raise self.context
        return self.context

    async def receive_messages(self) -> AsyncIterator[object]:
        for message in self.messages:
            yield message
        if self.receive_error is not None:
            raise self.receive_error


def as_client(fake: FakeClient) -> ClaudeSDKClient:
    return cast(ClaudeSDKClient, fake)


@pytest.fixture(autouse=True)
def reset_clients() -> None:
    FakeClient.instances = []


class TestToolPairing:
    @pytest.mark.parametrize(("raw", "expected"), [("toolu_1", "toolu_1"), (7, None)])
    def test_should_keep_the_id_that_pairs_a_saved_tool_with_its_result(
        self, raw: object, expected: str | None
    ) -> None:
        use = _entry_from_part({"type": "tool_use", "name": "Bash", "id": raw}, EntryKind.USER, NOW)
        result = _entry_from_part({"type": "tool_result", "tool_use_id": raw}, EntryKind.USER, NOW)

        assert use is not None
        assert result is not None
        assert (use.tool_use_id, result.tool_use_id) == (expected, expected)


class TestConfigEnv:
    def test_should_point_work_account_at_its_config_dir(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        assert _config_env(Account.WORK) == {"CLAUDE_CONFIG_DIR": f"{tmp_path}/.claude-work"}

    def test_should_leave_personal_account_on_cli_default(self) -> None:
        assert _config_env(Account.PERSONAL) == {}


class TestResultText:
    def test_should_truncate_string_at_limit(self) -> None:
        assert _result_text("x" * (LIMIT + 1)) == "x" * LIMIT

    def test_should_keep_string_of_exactly_the_limit(self) -> None:
        assert _result_text("x" * LIMIT) == "x" * LIMIT

    def test_should_join_text_parts_with_newline(self) -> None:
        assert _result_text([{"text": "a"}, {"text": "b"}]) == "a\nb"

    def test_should_skip_non_dict_parts_and_empty_or_missing_text(self) -> None:
        content = ["raw", {"text": ""}, {"type": "image"}, {"text": "ok"}]
        assert _result_text(content) == "ok"

    def test_should_stringify_non_string_text(self) -> None:
        assert _result_text([{"text": 5}]) == "5"

    def test_should_truncate_joined_list_at_limit(self) -> None:
        assert _result_text([{"text": "y" * LIMIT}, {"text": "z"}]) == "y" * LIMIT

    @pytest.mark.parametrize("content", [None, 7, {"text": "a"}])
    def test_should_return_empty_for_other_types(self, content: object) -> None:
        assert _result_text(content) == ""


class TestEntriesFromBlocks:
    def test_should_keep_assistant_text_untouched(self) -> None:
        got = _entries_from_blocks([TextBlock(text=" hi \n")], NOW, from_user=False)
        assert got == [entry(EntryKind.ASSISTANT, " hi \n")]

    @pytest.mark.parametrize("text", ["", "  \n\t"])
    def test_should_skip_blank_text(self, text: str) -> None:
        assert _entries_from_blocks([TextBlock(text=text)], NOW, from_user=False) == []

    def test_should_skip_text_block_coming_from_user(self) -> None:
        assert _entries_from_blocks([TextBlock(text="hi")], NOW, from_user=True) == []

    def test_should_summarize_tool_use_with_tool_name(self) -> None:
        blocks = [
            ToolUseBlock(id="1", name="Bash", input={"command": "ls -la"}),
            ToolUseBlock(id="2", name="Read", input={"file_path": "/a.py"}),
        ]
        assert _entries_from_blocks(blocks, NOW, from_user=False) == [
            tool_entry("Rodando um comando", "Bash", "ls -la", "1"),
            tool_entry("Lendo a.py", "Read", "Read /a.py", "2"),
        ]

    def test_should_keep_tool_use_and_result_from_user_messages(self) -> None:
        blocks = [
            ToolUseBlock(id="1", name="Glob", input={}),
            ToolResultBlock(tool_use_id="1", content="out"),
        ]
        assert _entries_from_blocks(blocks, NOW, from_user=True) == [
            tool_entry("Procurando arquivos", "Glob", "Glob", "1"),
            entry(EntryKind.TOOL_RESULT, "out", use_id="1"),
        ]

    def test_should_show_the_image_a_tool_read(self) -> None:
        png = {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": "aGk="},
        }
        blocks = [ToolResultBlock(tool_use_id="1", content=[png])]

        [got] = _entries_from_blocks(blocks, NOW, from_user=True)

        assert got.images == [Image(media_type="image/png", data="aGk=")]

    def test_should_truncate_tool_result_and_handle_empty_content(self) -> None:
        blocks = [
            ToolResultBlock(tool_use_id="1", content="r" * (LIMIT + 5)),
            ToolResultBlock(tool_use_id="2", content=None),
        ]
        got = _entries_from_blocks(blocks, NOW, from_user=False)
        assert [e.text for e in got] == ["r" * LIMIT, ""]
        assert all(e.kind is EntryKind.TOOL_RESULT and e.tool is None for e in got)

    def test_should_skip_unknown_blocks_and_keep_order(self) -> None:
        blocks = [
            ThinkingBlock(thinking="hmm", signature="s"),
            TextBlock(text="a"),
            ToolUseBlock(id="1", name="Bash", input={"command": "x"}),
            ToolResultBlock(tool_use_id="1", content="y"),
        ]
        got = _entries_from_blocks(blocks, NOW, from_user=False)
        assert [e.kind for e in got] == [
            EntryKind.ASSISTANT,
            EntryKind.TOOL_USE,
            EntryKind.TOOL_RESULT,
        ]


def runs(entries: list[ChatEntry]) -> list[tuple[EntryKind, str, str | None]]:
    return [(e.kind, e.text, e.detail) for e in entries]


class TestClaudeText:
    def test_should_skip_blank_words_from_claude(self) -> None:
        assert _entries_from_text("  \n", EntryKind.ASSISTANT, NOW) == []


class TestCommandOutcome:
    def test_should_read_the_exit_code_out_of_the_output(self) -> None:
        text = "<bash-input>x</bash-input><bash-stdout>falhou\n[código de saída: 2]</bash-stdout>"
        [command] = _entries_from_text(text, EntryKind.USER, NOW)
        assert command.detail == "falhou"
        assert (command.run.exit_code, command.run.stopped) == (2, False)  # type: ignore[union-attr]

    def test_should_read_a_command_cut_short(self) -> None:
        text = "<bash-input>x</bash-input><bash-stdout>a\n[interrompido]</bash-stdout>"
        [command] = _entries_from_text(text, EntryKind.USER, NOW)
        assert (command.detail, command.run.stopped) == ("a", True)  # type: ignore[union-attr]

    def test_should_leave_a_terminal_command_s_output_alone(self) -> None:
        text = "<bash-input>x</bash-input><bash-stdout>[código de saída: 2] no meio\n</bash-stdout>"
        [command] = _entries_from_text(text, EntryKind.USER, NOW)
        assert command.detail == "[código de saída: 2] no meio\n"
        assert command.run.exit_code is None  # type: ignore[union-attr]


class TestCommandReview:
    def test_should_hide_the_cockpit_s_ask_behind_the_commands(self) -> None:
        text = f"<bash-input>ls</bash-input><bash-stdout>a</bash-stdout>\n\n{COMMAND_REVIEW}"
        assert runs(_entries_from_text(text, EntryKind.USER, NOW)) == [
            (EntryKind.COMMAND, "ls", "a")
        ]

    def test_should_keep_the_same_words_typed_without_a_command(self) -> None:
        [said] = _entries_from_text(COMMAND_REVIEW, EntryKind.USER, NOW)
        assert said.text == COMMAND_REVIEW


class TestAttachedFiles:
    def test_should_show_the_files_apart_from_what_was_said(self) -> None:
        text = "lê isso\n<attached-file>/d/anexos/s/1a/nota.pdf</attached-file>"
        [said] = _entries_from_text(text, EntryKind.USER, NOW)
        assert said.text == "lê isso"
        assert [(f.name, f.path) for f in said.files] == [("nota.pdf", "/d/anexos/s/1a/nota.pdf")]

    def test_should_show_files_sent_without_words(self) -> None:
        text = "\n<attached-file>/a/x.csv</attached-file>\n<attached-file>/a/y.csv</attached-file>"
        [said] = _entries_from_text(text, EntryKind.USER, NOW)
        assert (said.text, [f.name for f in said.files]) == ("", ["x.csv", "y.csv"])

    def test_should_leave_claude_s_words_alone(self) -> None:
        text = "<attached-file>/a/x.csv</attached-file>"
        [said] = _entries_from_text(text, EntryKind.ASSISTANT, NOW)
        assert (said.text, said.files) == (text, [])


class TestShellRuns:
    def test_should_show_the_commands_sent_with_a_message_apart_from_it(self) -> None:
        text = "<bash-input>ls</bash-input>\n<bash-stdout>a\nb\n</bash-stdout>\n\ne aí?"
        got = _entries_from_text(text, EntryKind.USER, NOW)
        assert runs(got) == [(EntryKind.COMMAND, "ls", "a\nb\n"), (EntryKind.USER, "e aí?", None)]
        assert all(e.run is not None and not e.run.running for e in got[:1])

    def test_should_add_what_went_to_stderr(self) -> None:
        text = (
            "<bash-input>x</bash-input><bash-stdout>um</bash-stdout><bash-stderr>erro</bash-stderr>"
        )
        assert runs(_entries_from_text(text, EntryKind.USER, NOW)) == [
            (EntryKind.COMMAND, "x", "umerro")
        ]

    def test_should_join_the_terminal_command_and_its_output(self) -> None:
        typed = _entries_from_text("<bash-input>pwd</bash-input>", EntryKind.USER, NOW)
        out = _entries_from_text("<bash-stdout>/srv</bash-stdout>", EntryKind.USER, NOW)
        said = _entries_from_text("valeu", EntryKind.USER, NOW)
        assert runs(_joined([*typed, *out, *said])) == [
            (EntryKind.COMMAND, "pwd", "/srv"),
            (EntryKind.USER, "valeu", None),
        ]

    def test_should_not_join_output_to_a_command_that_has_its_own(self) -> None:
        first = _entries_from_text(
            "<bash-input>a</bash-input><bash-stdout>1</bash-stdout>", EntryKind.USER, NOW
        )
        stray = _entries_from_text("<bash-stdout>2</bash-stdout>", EntryKind.USER, NOW)
        assert runs(_joined([*first, *stray])) == [
            (EntryKind.COMMAND, "a", "1"),
            (EntryKind.COMMAND, "", "2"),
        ]

    def test_should_show_each_command_typed_in_a_row(self) -> None:
        text = "<bash-input>a</bash-input><bash-input>b</bash-input>"
        got = _entries_from_text(text, EntryKind.USER, NOW)
        assert runs(got) == [(EntryKind.COMMAND, "a", ""), (EntryKind.COMMAND, "b", "")]

    def test_should_leave_what_claude_writes_alone(self) -> None:
        text = "<bash-input>ls</bash-input>"
        assert runs(_entries_from_text(text, EntryKind.ASSISTANT, NOW)) == [
            (EntryKind.ASSISTANT, text, None)
        ]


class TestEntryFromPart:
    def test_should_build_text_entry_with_given_kind_and_original_text(self) -> None:
        part = {"type": "text", "text": " hello "}
        assert _entries_from_part(part, EntryKind.USER, NOW) == [entry(EntryKind.USER, " hello ")]
        assert _entries_from_part(part, EntryKind.ASSISTANT, NOW) == [
            entry(EntryKind.ASSISTANT, " hello ")
        ]

    @pytest.mark.parametrize("part", [{"type": "text", "text": "  "}, {"type": "text"}])
    def test_should_skip_blank_or_missing_text(self, part: dict[str, object]) -> None:
        assert _entries_from_part(part, EntryKind.USER, NOW) == []

    def test_should_build_tool_use_entry(self) -> None:
        part = {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}
        assert _entry_from_part(part, EntryKind.USER, NOW) == tool_entry(
            "Rodando um comando", "Bash", "ls"
        )

    def test_should_treat_non_dict_input_as_empty(self) -> None:
        part = {"type": "tool_use", "name": "Read", "input": "oops"}
        assert _entry_from_part(part, EntryKind.USER, NOW) == tool_entry("Lendo", "Read", "Read")

    def test_should_default_missing_tool_name_to_empty(self) -> None:
        got = _entry_from_part({"type": "tool_use"}, EntryKind.USER, NOW)
        assert got == tool_entry("Usando uma ferramenta", "", "")

    def test_should_build_tool_result_entry(self) -> None:
        part = {"type": "tool_result", "content": "z" * (LIMIT + 1)}
        assert _entry_from_part(part, EntryKind.USER, NOW) == entry(
            EntryKind.TOOL_RESULT, "z" * LIMIT
        )

    @pytest.mark.parametrize("part", [{"type": "image"}, {}])
    def test_should_ignore_unknown_part_types(self, part: dict[str, object]) -> None:
        assert _entry_from_part(part, EntryKind.USER, NOW) is None


class TestEntriesFromRaw:
    def test_should_map_user_string_to_user_entry(self) -> None:
        assert _entries_from_raw("user", "hi", NOW) == [entry(EntryKind.USER, "hi")]

    @pytest.mark.parametrize("role", ["assistant", "other"])
    def test_should_map_non_user_string_to_assistant_entry(self, role: str) -> None:
        assert _entries_from_raw(role, "hi", NOW) == [entry(EntryKind.ASSISTANT, "hi")]

    def test_should_skip_blank_string(self) -> None:
        assert _entries_from_raw("user", "  \n", NOW) == []

    def test_should_use_role_for_text_parts_and_drop_unusable_parts(self) -> None:
        content = [
            "not a dict",
            {"type": "text", "text": "a"},
            {"type": "image"},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
            {"type": "tool_result", "content": "out"},
        ]
        assert _entries_from_raw("user", content, NOW) == [
            entry(EntryKind.USER, "a"),
            tool_entry("Rodando um comando", "Bash", "ls"),
            entry(EntryKind.TOOL_RESULT, "out"),
        ]
        assert _entries_from_raw("assistant", content, NOW)[0].kind is EntryKind.ASSISTANT

    @pytest.mark.parametrize(
        ("status", "shown"),
        [
            ("completed", "Tarefa em segundo plano terminou"),
            ("failed", "Tarefa em segundo plano falhou"),
            ("killed", "Tarefa em segundo plano foi parada"),
            ("", "Tarefa em segundo plano terminou"),
        ],
    )
    def test_should_turn_a_task_notification_into_a_notice(self, status: str, shown: str) -> None:
        raw = f"<task-notification>\n<task-id>b1</task-id>\n<status>{status}</status>\n</task-notification>"
        notice = [entry(EntryKind.NOTICE, shown)]

        assert _entries_from_raw("user", raw, NOW) == notice
        assert _entries_from_raw("user", [{"type": "text", "text": raw}], NOW) == notice
        assert _entries_from_raw("assistant", raw, NOW) == [entry(EntryKind.ASSISTANT, raw)]
        assert _entries_from_raw("assistant", [{"type": "text", "text": raw}], NOW) == [
            entry(EntryKind.ASSISTANT, raw)
        ]

    def test_should_turn_the_compact_summary_into_a_notice_holding_it(self) -> None:
        raw = "This session is being continued from a previous conversation that ran out of context.\n\nSummary"
        notice = ChatEntry(
            kind=EntryKind.NOTICE, text="Conversa resumida para liberar espaço", at=NOW, detail=raw
        )

        assert _entries_from_raw("user", [{"type": "text", "text": raw}], NOW) == [notice]
        assert _entries_from_raw("user", f"Quote: {raw}", NOW)[0].kind is EntryKind.USER
        assert _entries_from_raw("assistant", raw, NOW) == [entry(EntryKind.ASSISTANT, raw)]

    def test_should_keep_attached_images_with_what_the_person_wrote(self) -> None:
        png = {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": "aGk="},
        }
        bad = {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/tiff", "data": "aGk="},
        }
        url = {"type": "image", "source": {"type": "url", "url": "https://x/y.png"}}
        image = Image(media_type="image/png", data="aGk=")

        said = _entries_from_raw("user", [png, bad, url, {"type": "text", "text": "veja"}], NOW)
        alone = _entries_from_raw("user", [png], NOW)
        result = _entries_from_raw("user", [{"type": "tool_result", "content": [png]}], NOW)

        assert [(e.kind, e.text, e.images) for e in said] == [(EntryKind.USER, "veja", [image])]
        assert [(e.kind, e.text, e.images) for e in alone] == [(EntryKind.USER, "", [image])]
        assert [(e.kind, e.images) for e in result] == [(EntryKind.TOOL_RESULT, [image])]
        assert _entries_from_raw("assistant", [png], NOW) == []

    @pytest.mark.parametrize("content", [None, 3, {"type": "text", "text": "a"}])
    def test_should_return_empty_for_other_content_types(self, content: object) -> None:
        assert _entries_from_raw("user", content, NOW) == []


class TestClaudeSdkHandle:
    @pytest.fixture
    def client(self) -> FakeClient:
        return FakeClient()

    @pytest.fixture
    def sut(self, client: FakeClient) -> ClaudeSdkHandle:
        return ClaudeSdkHandle(as_client(client))

    def test_should_forward_text_to_client_query(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        asyncio.run(sut.send("m1", "hello"))
        content = [{"type": "text", "text": "hello"}]
        assert client.calls == [
            (
                "query",
                [{"type": "user", "uuid": "m1", "message": {"role": "user", "content": content}}],
            )
        ]

    def test_should_send_images_before_the_text(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        image = Image(media_type="image/png", data="aGk=")
        asyncio.run(sut.send("m1", "o que é isso?", [image]))
        source = {"type": "base64", "media_type": "image/png", "data": "aGk="}
        content = [{"type": "image", "source": source}, {"type": "text", "text": "o que é isso?"}]
        assert client.calls == [
            (
                "query",
                [{"type": "user", "uuid": "m1", "message": {"role": "user", "content": content}}],
            )
        ]

    def test_should_ask_the_cli_to_read_it_now(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        asyncio.run(sut.send("m1", "para", now=True))
        content = [{"type": "text", "text": "para"}]
        message = {"type": "user", "uuid": "m1", "message": {"role": "user", "content": content}}
        assert client.calls == [("query", [message | {"priority": "now"}])]

    def test_should_ask_now_with_images_too(self, sut: ClaudeSdkHandle, client: FakeClient) -> None:
        asyncio.run(sut.send("m1", "", [Image(media_type="image/png", data="aGk=")], now=True))
        [(_, [message])] = client.calls
        assert (message["priority"], [b["type"] for b in message["message"]["content"]]) == (
            "now",
            ["image"],
        )

    def test_should_switch_permission_mode(self, sut: ClaudeSdkHandle, client: FakeClient) -> None:
        asyncio.run(sut.set_permission_mode(PermissionMode.ACCEPT_EDITS))
        assert client.calls == [("mode", "acceptEdits")]

    def test_should_switch_model(self, sut: ClaudeSdkHandle, client: FakeClient) -> None:
        asyncio.run(sut.set_model(ModelChoice.HAIKU))
        assert client.calls == [("model", "haiku")]

    def test_should_go_back_to_default_model(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        asyncio.run(sut.set_model(None))
        assert client.calls == [("model", None)]

    @pytest.mark.parametrize(
        ("response", "cancelled"),
        [
            ({"cancelled": True, "message_uuid": "m1"}, True),
            ({"cancelled": False}, False),
            ({}, False),
        ],
    )
    def test_should_take_a_message_out_of_the_cli_queue(
        self,
        sut: ClaudeSdkHandle,
        client: FakeClient,
        response: dict[str, Any],
        cancelled: bool,
    ) -> None:
        client.control_response = response
        assert asyncio.run(sut.cancel("m1")) is cancelled
        assert client.calls == [
            ("control", {"subtype": "cancel_async_message", "message_uuid": "m1"})
        ]

    @pytest.mark.parametrize(
        ("response", "waiting"),
        [
            ({"still_queued": ["m1"], "send_now": "stopped"}, True),
            ({"still_queued": [], "send_now": "nothing_waiting"}, False),
            ({}, True),
        ],
    )
    def test_should_cut_the_turn_so_the_cli_reads_the_queue(
        self, sut: ClaudeSdkHandle, client: FakeClient, response: dict[str, Any], waiting: bool
    ) -> None:
        client.control_response = response
        assert asyncio.run(sut.read_queue()) is waiting
        assert client.calls == [("control", {"subtype": "interrupt", "send_now": True})]

    def test_should_send_the_running_command_to_the_background(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        asyncio.run(sut.background())
        assert client.calls == [("control", {"subtype": "background_tasks"})]

    @pytest.mark.parametrize(("effort", "sent"), [(Effort.XHIGH, "xhigh"), (None, None)])
    def test_should_switch_effort(
        self, sut: ClaudeSdkHandle, client: FakeClient, effort: Effort | None, sent: str | None
    ) -> None:
        asyncio.run(sut.set_effort(effort))
        assert client.calls == [
            ("control", {"subtype": "apply_flag_settings", "settings": {"effortLevel": sent}})
        ]

    def test_should_list_mcp_servers_leaving_out_unknown_states(self, sut: ClaudeSdkHandle) -> None:
        assert asyncio.run(sut.mcp_servers()) == [
            McpServer(name="github", status=McpStatus.CONNECTED),
            McpServer(name="jira", status=McpStatus.FAILED, error="401"),
        ]

    def test_should_send_an_image_alone(self, sut: ClaudeSdkHandle, client: FakeClient) -> None:
        asyncio.run(sut.send("m1", "", [Image(media_type="image/jpeg", data="aGk=")]))
        [(_, [message])] = client.calls
        assert [b["type"] for b in message["message"]["content"]] == ["image"]

    def test_should_interrupt_the_turn_and_stay_open(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        asyncio.run(sut.interrupt())
        assert (client.calls, sut.closing) == ([("interrupt",)], False)

    def test_should_start_open_without_reader(self, sut: ClaudeSdkHandle) -> None:
        assert sut.closing is False
        assert sut.reader is None

    def test_should_interrupt_then_disconnect_and_mark_closing(
        self, sut: ClaudeSdkHandle, client: FakeClient
    ) -> None:
        asyncio.run(sut.close())
        assert sut.closing is True
        assert client.calls == [("interrupt",), ("disconnect",)]

    def test_should_disconnect_even_when_interrupt_fails(
        self, sut: ClaudeSdkHandle, client: FakeClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        client.interrupt_error = RuntimeError("boom")
        with caplog.at_level(logging.DEBUG):
            asyncio.run(sut.close())
        assert client.calls == [("interrupt",), ("disconnect",)]
        [record] = [r for r in caplog.records if r.name == "cockpit.agents.claude_sdk"]
        assert (record.getMessage(), record.exc_info is not None) == (
            "interrupt on close failed",
            True,
        )

    def test_should_end_the_cli_in_the_host_after_disconnecting(self, client: FakeClient) -> None:
        async def stop() -> None:
            client.calls.append(("stop",))

        asyncio.run(ClaudeSdkHandle(as_client(client), stop=stop).close())
        assert client.calls == [("interrupt",), ("disconnect",), ("stop",)]

    def test_should_end_the_cli_in_the_host_even_when_disconnecting_fails(
        self, client: FakeClient
    ) -> None:
        async def stop() -> None:
            client.calls.append(("stop",))

        client.disconnect_error = RuntimeError("gone")
        with pytest.raises(RuntimeError):
            asyncio.run(ClaudeSdkHandle(as_client(client), stop=stop).close())
        assert client.calls == [("interrupt",), ("disconnect",), ("stop",)]

    def test_should_cancel_reader_task_on_close(self, sut: ClaudeSdkHandle) -> None:
        async def scenario() -> bool:
            sut.reader = asyncio.create_task(asyncio.sleep(60))
            await sut.close()
            await asyncio.gather(sut.reader, return_exceptions=True)
            return sut.reader.cancelled()

        assert asyncio.run(scenario()) is True

    def test_should_not_cancel_reader_when_closing_from_inside_it(
        self, sut: ClaudeSdkHandle
    ) -> None:
        async def scenario() -> tuple[bool, bool]:
            async def reader_body() -> None:
                await sut.close()
                await asyncio.sleep(0)

            sut.reader = asyncio.create_task(reader_body())
            await asyncio.gather(sut.reader, return_exceptions=True)
            return sut.reader.cancelled(), sut.reader.done()

        assert asyncio.run(scenario()) == (False, True)


class TestClaudeSdkAgent:
    @pytest.fixture
    def sut(self, monkeypatch: pytest.MonkeyPatch) -> ClaudeSdkAgent:
        monkeypatch.setattr(claude_sdk, "ClaudeSDKClient", FakeClient)
        monkeypatch.setattr(
            shutil, "which", lambda name: "/bin/claude" if name == "claude" else None
        )
        return ClaudeSdkAgent(lambda: NOW)

    @pytest.fixture
    def listener(self) -> FakeListener:
        return FakeListener()

    @staticmethod
    def decide(
        options: ClaudeAgentOptions,
        tool_input: dict[str, Any],
        suggestions: list[PermissionUpdate] | None = None,
    ) -> PermissionResultAllow | PermissionResultDeny:
        can_use_tool = options.can_use_tool
        assert can_use_tool is not None

        async def call() -> PermissionResultAllow | PermissionResultDeny:
            context = ToolPermissionContext(suggestions=suggestions or [])
            result = await can_use_tool("Bash", tool_input, context)
            assert isinstance(result, PermissionResultAllow | PermissionResultDeny)
            return result

        return asyncio.run(call())

    def open_and_finish(
        self, sut: ClaudeSdkAgent, session: Session, listener: FakeListener
    ) -> ClaudeSdkHandle:
        async def scenario() -> ClaudeSdkHandle:
            handle = cast(ClaudeSdkHandle, await sut.open(session, listener))
            assert handle.reader is not None
            await handle.reader
            return handle

        return asyncio.run(scenario())

    # open

    def test_should_run_the_cli_in_the_sessions_host_when_there_is_one(
        self, sut: ClaudeSdkAgent, listener: FakeListener, tmp_path: Path
    ) -> None:
        sut = ClaudeSdkAgent(lambda: NOW, host=tmp_path / "h.sock")
        handle = self.open_and_finish(sut, make_session(), listener)
        client = FakeClient.instances[0]
        transport = client.transport
        assert isinstance(transport, HostTransport)
        assert (transport._socket, transport._key) == (tmp_path / "h.sock", "s1")
        assert transport._options is client.options
        assert client.options is not None
        assert client.options.cwd == "/work/proj"
        assert handle._client is client  # type: ignore[comparison-overlap]
        assert handle._stop == transport.kill

    def test_should_end_the_cli_in_the_host_when_connecting_fails(
        self,
        sut: ClaudeSdkAgent,
        listener: FakeListener,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        killed: list[str] = []

        async def kill(transport: HostTransport) -> None:
            killed.append(transport._key)

        monkeypatch.setattr(HostTransport, "kill", kill)
        monkeypatch.setattr(FakeClient, "connect_error", TimeoutError())
        sut = ClaudeSdkAgent(lambda: NOW, host=tmp_path / "h.sock")
        with pytest.raises(TimeoutError):
            asyncio.run(sut.open(make_session(), listener))
        assert killed == ["s1"]

    def test_should_fail_to_open_without_a_host_and_nothing_to_end(
        self, sut: ClaudeSdkAgent, listener: FakeListener, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(FakeClient, "connect_error", TimeoutError())
        with pytest.raises(TimeoutError):
            asyncio.run(sut.open(make_session(), listener))

    def test_should_spawn_the_cli_itself_without_a_host(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        handle = self.open_and_finish(sut, make_session(), listener)
        assert FakeClient.instances[0].transport is None
        assert handle._client is FakeClient.instances[0]  # type: ignore[comparison-overlap]
        assert handle._stop is None

    def test_should_pass_session_settings_to_client_options(
        self,
        sut: ClaudeSdkAgent,
        listener: FakeListener,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        self.open_and_finish(sut, make_session(Account.WORK), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        assert options.cwd == "/work/proj"
        assert options.env == {
            "CLAUDE_CONFIG_DIR": f"{tmp_path}/.claude-work",
            "CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS": "1",
        }
        assert options.resume == "c1"
        assert options.cli_path == "/bin/claude"
        assert options.setting_sources == ["user", "project", "local"]
        assert options.extra_args == {"replay-user-messages": None}
        assert options.include_partial_messages is True
        assert options.can_use_tool is not None
        assert options.permission_mode == "auto"
        assert options.model == "opus"
        assert options.effort is None
        assert options.add_dirs == []

    def test_should_let_claude_read_the_attachments(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        # sut only patches the client in; this one reads the attachments folder too.
        reader = ClaudeSdkAgent(lambda: NOW, readable=[Path("/data/anexos")])
        self.open_and_finish(reader, make_session(), listener)
        assert FakeClient.instances[0].options.add_dirs == [Path("/data/anexos")]  # type: ignore[union-attr]

    def test_should_open_with_chosen_mode_and_model(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        session = make_session().model_copy(
            update={
                "permission_mode": PermissionMode.PLAN,
                "model": ModelChoice.OPUS,
                "effort": Effort.MAX,
            }
        )
        self.open_and_finish(sut, session, listener)
        options = FakeClient.instances[0].options
        assert options is not None
        assert options.permission_mode == "plan"
        assert options.model == "opus"
        assert options.effort == "max"

    def test_should_connect_before_reading_and_expose_reader(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        handle = self.open_and_finish(sut, make_session(), listener)
        assert FakeClient.instances[0].calls == [("connect",)]
        assert handle.closing is False

    def test_should_resume_nothing_for_fresh_session(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        self.open_and_finish(sut, make_session(claude_session_id=None), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        assert options.resume is None
        assert options.env == {"CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS": "1"}

    def test_should_allow_tool_with_original_input_when_listener_allows(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        self.open_and_finish(sut, make_session(), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        tool_input: dict[str, Any] = {"command": "ls"}
        result = self.decide(options, tool_input)
        assert isinstance(result, PermissionResultAllow)
        assert result.updated_input == tool_input
        assert listener.permission_args == [("s1", "Bash", tool_input)]

    def test_should_offer_only_the_allow_rules_the_cli_suggests(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        self.open_and_finish(sut, make_session(), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        self.decide(options, {"command": "uv run pytest"}, SUGGESTIONS)
        assert listener.rules == [["uv run pytest:*", "WebFetch"]]

    def test_should_remember_the_suggested_rules_for_this_session_only(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        listener.decision = PermissionDecision(allow=True, remember=True)
        self.open_and_finish(sut, make_session(), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        result = self.decide(options, {"command": "uv run pytest"}, SUGGESTIONS)
        assert isinstance(result, PermissionResultAllow)
        assert result.updated_input == {"command": "uv run pytest"}
        assert result.updated_permissions == [
            PermissionUpdate(
                type="addRules",
                rules=[
                    PermissionRuleValue(tool_name="Bash", rule_content="uv run pytest:*"),
                    PermissionRuleValue(tool_name="WebFetch"),
                ],
                behavior="allow",
                destination="session",
            )
        ]

    def test_should_allow_once_when_there_is_nothing_to_remember(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        listener.decision = PermissionDecision(allow=True, remember=True)
        self.open_and_finish(sut, make_session(), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        result = self.decide(options, {"command": "ls"})
        assert isinstance(result, PermissionResultAllow)
        assert result.updated_permissions is None
        assert listener.rules == [[]]

    def test_should_send_the_answers_back_as_tool_input(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        listener.decision = PermissionDecision(allow=True, answers={"Qual?": "A"})
        self.open_and_finish(sut, make_session(), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        result = self.decide(options, {"questions": []})
        assert isinstance(result, PermissionResultAllow)
        assert result.updated_input == {"questions": [], "answers": {"Qual?": "A"}}

    def test_should_deny_tool_with_listener_message_when_listener_refuses(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        listener.decision = PermissionDecision(allow=False, message="no way")
        self.open_and_finish(sut, make_session(), listener)
        options = FakeClient.instances[0].options
        assert options is not None
        result = self.decide(options, {})
        assert isinstance(result, PermissionResultDeny)
        assert result.message == "no way"

    # _read

    def read(
        self,
        sut: ClaudeSdkAgent,
        client: FakeClient,
        handle: ClaudeSdkHandle,
        listener: FakeListener,
    ) -> None:
        asyncio.run(sut._read("s1", as_client(client), handle, listener))

    def test_should_forward_entries_and_turn_end_in_order(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.messages = [
            assistant(TextBlock(text="thinking aloud")),
            assistant(ToolUseBlock(id="1", name="Bash", input={"command": "ls"})),
            result_message("final"),
        ]
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        assert listener.events == [
            ("entry", "s1", entry(EntryKind.ASSISTANT, "thinking aloud")),
            ("entry", "s1", tool_entry("Rodando um comando", "Bash", "ls", "1")),
            ("turn_end", "s1", "c9", "final"),
            ("context", "s1", 13),
        ]

    @pytest.mark.parametrize("usage", [{}, {"percentage": "12"}])
    def test_should_report_no_context_when_usage_is_malformed(
        self, sut: ClaudeSdkAgent, listener: FakeListener, usage: dict[str, Any]
    ) -> None:
        client = FakeClient()
        client.context = usage
        client.messages = [result_message("final")]
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        assert listener.events == [("turn_end", "s1", "c9", "final")]

    def test_should_keep_reading_and_log_when_context_usage_fails(
        self, sut: ClaudeSdkAgent, listener: FakeListener, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = FakeClient()
        client.context = RuntimeError("unknown request")
        client.messages = [result_message("one"), result_message("two")]
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        with caplog.at_level(logging.WARNING):
            self.read(sut, client, handle, listener)
        assert [e[3] for e in listener.events if e[0] == "turn_end"] == ["one", "two"]
        assert [r.getMessage() for r in caplog.records] == [
            "session s1 context usage unavailable"
        ] * 2
        assert all(r.exc_info for r in caplog.records)

    def test_should_ask_context_only_after_a_turn(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.messages = [assistant(TextBlock(text="oi"))]
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        assert ("context",) not in client.calls

    def test_should_use_last_assistant_text_when_result_is_empty(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.messages = [
            assistant(TextBlock(text="first")),
            assistant(TextBlock(text="second")),
            result_message(""),
            result_message(None),
        ]
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        turn_ends = [e for e in listener.events if e[0] == "turn_end"]
        assert turn_ends == [("turn_end", "s1", "c9", "second"), ("turn_end", "s1", "c9", "")]

    def test_should_end_a_turn_without_text_empty(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.messages = [result_message("")]
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        assert listener.events[0] == ("turn_end", "s1", "c9", "")

    def test_should_log_which_session_reader_failed(
        self, sut: ClaudeSdkAgent, listener: FakeListener, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = FakeClient()
        client.receive_error = ValueError("boom")
        handle = ClaudeSdkHandle(as_client(client))
        with caplog.at_level(logging.ERROR):
            self.read(sut, client, handle, listener)
        [record] = caplog.records
        assert record.getMessage() == "session s1 reader failed"

    def test_should_report_exception_name_on_receive_error(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.receive_error = ValueError("secret detail")
        handle = ClaudeSdkHandle(as_client(client))
        self.read(sut, client, handle, listener)
        assert listener.events == [("crash", "s1", "ValueError")]

    def test_should_stay_silent_on_receive_error_while_closing(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.receive_error = ValueError("x")
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        assert listener.events == []

    def test_should_report_crash_when_stream_ends_unexpectedly(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        handle = ClaudeSdkHandle(as_client(client))
        self.read(sut, client, handle, listener)
        assert listener.events == [("crash", "s1", "O processo do Claude Code encerrou.")]

    def test_should_stay_silent_when_stream_ends_while_closing(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        handle = ClaudeSdkHandle(as_client(client))
        handle.closing = True
        self.read(sut, client, handle, listener)
        assert listener.events == []

    def test_should_propagate_cancellation_without_reporting_crash(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        client = FakeClient()
        client.receive_error = asyncio.CancelledError()
        handle = ClaudeSdkHandle(as_client(client))
        with pytest.raises(asyncio.CancelledError):
            self.read(sut, client, handle, listener)
        assert listener.events == []

    # _dispatch

    def dispatch(
        self,
        sut: ClaudeSdkAgent,
        message: object,
        last_text: str,
        listener: FakeListener,
        turn: Turn | None = None,
    ) -> str:
        return asyncio.run(sut._dispatch("s1", message, last_text, listener, turn or Turn()))

    @staticmethod
    def state(value: str) -> SystemMessage:
        return SystemMessage(subtype="session_state_changed", data={"state": value})

    def test_should_say_when_the_cli_picks_up_a_message(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        echo = UserMessage(content=[TextBlock(text="depois diga BANANA")], uuid="m1")

        assert self.dispatch(sut, echo, "prev", listener) == "prev"

        assert listener.events == [("taken", "s1", "m1")]

    def test_should_say_when_the_cli_picks_up_a_plain_text_message(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        echo = UserMessage(content="lint quebrou no pr aberto", uuid="m1")

        assert self.dispatch(sut, echo, "prev", listener) == "prev"

        assert listener.events == [("taken", "s1", "m1")]

    @pytest.mark.parametrize(
        "content",
        [
            "<task-notification><status>completed</status></task-notification>",
            [TextBlock(text="<task-notification><status>completed</status></task-notification>")],
        ],
    )
    def test_should_show_a_task_notification_as_a_notice(
        self, sut: ClaudeSdkAgent, listener: FakeListener, content: str | list[ContentBlock]
    ) -> None:
        echo = UserMessage(content=content, uuid="m1")

        assert self.dispatch(sut, echo, "prev", listener) == "prev"

        [(kind, session_id, shown)] = listener.events
        assert (kind, session_id, shown.kind, shown.text) == (
            "entry",
            "s1",
            EntryKind.NOTICE,
            "Tarefa em segundo plano terminou",
        )

    def test_should_take_nothing_from_an_echo_without_id(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        echo = UserMessage(content=[TextBlock(text="[Request interrupted by user for tool use]")])

        assert self.dispatch(sut, echo, "prev", listener) == "prev"

        assert listener.events == []

    def test_should_count_the_turn_tokens_once_per_api_message(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        def said(message_id: str | None, tokens: int) -> AssistantMessage:
            return AssistantMessage(
                content=[ToolUseBlock(id=message_id or "t", name="Bash", input={})],
                model="m",
                usage={"output_tokens": tokens},
                message_id=message_id,
            )

        turn = Turn()
        messages = (
            said("m1", 5),
            said("m1", 5),
            said("m1", 9),
            said("m2", 3),
            said("m3", 1),
            said("m4", 0),
        )
        for message in (*messages, said(None, 7)):
            self.dispatch(sut, message, "", listener, turn)
        self.dispatch(sut, assistant(TextBlock(text="sem uso")), "", listener, turn)

        assert [e for e in listener.events if e[0] == "tokens"] == [
            ("tokens", "s1", 5),
            ("tokens", "s1", 9),
            ("tokens", "s1", 12),
            ("tokens", "s1", 13),
        ]
        turn.result = ("c1", "ok")
        asyncio.run(turn.end("s1", listener))
        assert turn.tokens == {}

    def test_should_forward_the_text_as_it_is_written(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        thinking = {"type": "thinking_delta", "thinking": "hmm"}
        for event in (
            {"type": "content_block_start", "content_block": {"type": "thinking"}},
            {"type": "content_block_delta", "delta": thinking},
            {"type": "content_block_stop"},
            text_start(),
            text_delta("Oi, "),
            text_delta("tudo bem?"),
        ):
            assert self.dispatch(sut, stream(event), "prev", listener) == "prev"

        assert listener.events == [
            ("text", "s1", "", True),
            ("text", "s1", "Oi, ", False),
            ("text", "s1", "tudo bem?", False),
        ]

    def test_should_leave_out_what_a_subagent_writes(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        self.dispatch(sut, stream(text_start("oi"), parent="toolu_1"), "", listener)
        assert listener.events == []

    def test_should_count_the_real_tokens_when_a_streamed_message_closes(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        turn = Turn()
        # The finished block carries a placeholder count; the closing event has the real one.
        block = AssistantMessage(
            content=[TextBlock(text="oi")], model="m", usage={"output_tokens": 2}, message_id="m1"
        )
        for message in (
            stream({"type": "message_start", "message": {"id": "m1"}}),
            block,
            stream({"type": "message_delta", "usage": {"output_tokens": 440}}),
            stream({"type": "message_start", "message": {"id": "m2"}}),
            stream({"type": "message_delta", "usage": {"output_tokens": 60}}),
            stream({"type": "message_delta"}),
        ):
            self.dispatch(sut, message, "", listener, turn)

        assert [e for e in listener.events if e[0] == "tokens"] == [
            ("tokens", "s1", 2),
            ("tokens", "s1", 440),
            ("tokens", "s1", 500),
        ]

    def test_should_hold_the_result_until_the_cli_goes_idle(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        turn = Turn()
        self.dispatch(sut, self.state("running"), "", listener, turn)
        self.dispatch(sut, result_message("primeira", "c5"), "", listener, turn)
        self.dispatch(sut, result_message("BANANA", "c5"), "", listener, turn)
        assert listener.events == []

        assert self.dispatch(sut, self.state("idle"), "prev", listener, turn) == "prev"
        self.dispatch(sut, self.state("idle"), "", listener, turn)

        assert listener.events == [("turn_end", "s1", "c5", "BANANA")]

    def test_should_end_the_turn_on_a_result_after_idle(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        turn = Turn()
        self.dispatch(sut, self.state("idle"), "", listener, turn)
        self.dispatch(sut, result_message("done", "c5"), "", listener, turn)
        assert listener.events == [("turn_end", "s1", "c5", "done")]

    def test_should_not_end_the_turn_while_asking_permission(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        turn = Turn()
        self.dispatch(sut, self.state("requires_action"), "", listener, turn)
        assert (listener.events, turn.state) == ([], "requires_action")

    def test_should_end_turn_with_result_and_reset_last_text(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        got = self.dispatch(sut, result_message("done", "c5"), "prev", listener)
        assert got == ""
        assert listener.events == [("turn_end", "s1", "c5", "done")]

    def test_should_report_session_id_on_init(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        init = SystemMessage(subtype="init", data={"session_id": "c7"})

        got = self.dispatch(sut, init, "prev", listener)

        assert got == "prev"
        assert listener.events == [("session_id", "s1", "c7"), ("commands", "s1", [])]

    def test_should_report_phone_usable_commands_sorted(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        data = {
            "slash_commands": ["review", "compact", "exit", 3, "compact"],
            "terminal_slash_commands": ["exit"],
        }
        self.dispatch(sut, SystemMessage(subtype="init", data=data), "prev", listener)
        assert listener.events == [("commands", "s1", ["compact", "review"])]

    def test_should_report_no_commands_when_lists_are_malformed(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        data = {"slash_commands": "compact", "terminal_slash_commands": "exit"}
        self.dispatch(sut, SystemMessage(subtype="init", data=data), "prev", listener)
        assert listener.events == [("commands", "s1", [])]

    @pytest.mark.parametrize(
        ("task_type", "kind"),
        [("local_bash", TaskKind.SHELL), ("local_agent", TaskKind.AGENT), (None, TaskKind.OTHER)],
    )
    def test_should_report_a_started_task(
        self, sut: ClaudeSdkAgent, listener: FakeListener, task_type: str | None, kind: TaskKind
    ) -> None:
        message = TaskStartedMessage(
            subtype="task_started",
            data={},
            task_id="t1",
            description="Roda os testes",
            uuid="u1",
            session_id="c1",
            task_type=task_type,
        )

        assert self.dispatch(sut, message, "prev", listener) == "prev"
        task = BackgroundTask(id="t1", kind=kind, description="Roda os testes", started_at=NOW)
        assert listener.events == [("task", "s1", task)]

    @pytest.mark.parametrize(
        "message",
        [
            TaskNotificationMessage(
                subtype="task_notification",
                data={},
                task_id="t1",
                status="completed",
                output_file="out.txt",
                summary="ok",
                uuid="u2",
                session_id="c1",
            ),
            TaskUpdatedMessage(
                subtype="task_updated", data={}, task_id="t1", patch={}, status="killed"
            ),
        ],
    )
    def test_should_report_a_finished_task(
        self, sut: ClaudeSdkAgent, listener: FakeListener, message: object
    ) -> None:
        assert self.dispatch(sut, message, "prev", listener) == "prev"
        assert listener.events == [("task_done", "s1", "t1")]

    def test_should_keep_a_task_that_is_only_updated(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        message = TaskUpdatedMessage(
            subtype="task_updated", data={}, task_id="t1", patch={}, status="running"
        )

        assert self.dispatch(sut, message, "prev", listener) == "prev"
        assert listener.events == []

    def test_should_ignore_system_message_other_than_init(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        message = SystemMessage(subtype="other", data={"session_id": "c7"})
        assert self.dispatch(sut, message, "prev", listener) == "prev"
        assert listener.events == []

    def test_should_fall_back_to_last_text_when_result_is_empty(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        self.dispatch(sut, result_message(""), "prev", listener)
        assert listener.events == [("turn_end", "s1", "c9", "prev")]

    def test_should_ignore_unknown_message_types(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        assert self.dispatch(sut, object(), "keep", listener) == "keep"
        assert listener.events == []

    def test_should_ignore_user_message_with_string_content(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        assert self.dispatch(sut, UserMessage(content="hi"), "keep", listener) == "keep"
        assert listener.events == []

    def test_should_update_last_text_only_from_assistant_text(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        message = assistant(
            TextBlock(text="one"),
            ToolUseBlock(id="1", name="Bash", input={"command": "ls"}),
            TextBlock(text="two"),
            ToolResultBlock(tool_use_id="1", content="out"),
        )
        assert self.dispatch(sut, message, "prev", listener) == "two"
        assert [e[2].kind for e in listener.events] == [
            EntryKind.ASSISTANT,
            EntryKind.TOOL_USE,
            EntryKind.ASSISTANT,
            EntryKind.TOOL_RESULT,
        ]

    def test_should_keep_last_text_when_assistant_sends_only_tool_use(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        message = assistant(ToolUseBlock(id="1", name="Bash", input={"command": "ls"}))
        assert self.dispatch(sut, message, "prev", listener) == "prev"

    def test_should_forward_tool_result_from_user_and_skip_its_text(
        self, sut: ClaudeSdkAgent, listener: FakeListener
    ) -> None:
        message = UserMessage(
            content=[TextBlock(text="echo"), ToolResultBlock(tool_use_id="1", content="out")]
        )
        assert self.dispatch(sut, message, "prev", listener) == "prev"
        assert listener.events == [("entry", "s1", entry(EntryKind.TOOL_RESULT, "out", use_id="1"))]

    # history

    @pytest.fixture
    def seen_env(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        messages: list[SessionMessage] = []

        def fake(
            session_id: str, directory: str | None = None, limit: int | None = None, offset: int = 0
        ) -> list[SessionMessage]:
            calls.append(
                {
                    "session_id": session_id,
                    "directory": directory,
                    "env": os.environ.get("CLAUDE_CONFIG_DIR"),
                    "messages": messages,
                }
            )
            return messages

        monkeypatch.setattr(claude_sdk, "get_session_messages", fake)
        return calls

    def test_should_return_nothing_without_claude_session_id(
        self, sut: ClaudeSdkAgent, seen_env: list[dict[str, Any]]
    ) -> None:
        assert sut.history(make_session(claude_session_id=None)) == []
        assert seen_env == []

    def test_should_read_transcript_of_session_in_its_cwd(
        self, sut: ClaudeSdkAgent, seen_env: list[dict[str, Any]]
    ) -> None:
        sut.history(make_session())
        assert seen_env[0]["session_id"] == "c1"
        assert seen_env[0]["directory"] == "/work/proj"

    def test_should_swap_config_dir_for_work_account_and_restore_previous(
        self,
        sut: ClaudeSdkAgent,
        seen_env: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/previous")
        sut.history(make_session(Account.WORK))
        assert seen_env[0]["env"] == f"{tmp_path}/.claude-work"
        assert os.environ["CLAUDE_CONFIG_DIR"] == "/previous"

    def test_should_hide_inherited_config_dir_for_personal_account(
        self, sut: ClaudeSdkAgent, seen_env: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/previous")
        sut.history(make_session(Account.PERSONAL))
        assert seen_env[0]["env"] is None
        assert os.environ["CLAUDE_CONFIG_DIR"] == "/previous"

    def test_should_leave_config_dir_unset_when_it_was_unset(
        self,
        sut: ClaudeSdkAgent,
        seen_env: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
        sut.history(make_session(Account.WORK))
        assert "CLAUDE_CONFIG_DIR" not in os.environ

    def test_should_restore_config_dir_when_transcript_read_fails(
        self, sut: ClaudeSdkAgent, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(session_id: str, directory: str | None = None) -> list[SessionMessage]:
            raise OSError("disk")

        monkeypatch.setattr(claude_sdk, "get_session_messages", boom)
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/previous")
        with pytest.raises(OSError, match="disk"):
            sut.history(make_session(Account.WORK))
        assert os.environ["CLAUDE_CONFIG_DIR"] == "/previous"

    def test_should_convert_transcript_to_entries_in_order_at_session_update_time(
        self, sut: ClaudeSdkAgent, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        raw = [
            SessionMessage(type="user", uuid="1", session_id="c1", message={"content": "question"}),
            SessionMessage(
                type="assistant",
                uuid="2",
                session_id="c1",
                message={
                    "content": [
                        {"type": "text", "text": "answer"},
                        {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
                    ]
                },
            ),
            SessionMessage(type="user", uuid="3", session_id="c1", message="not a dict"),
            SessionMessage(
                type="user",
                uuid="4",
                session_id="c1",
                message={"content": [{"type": "tool_result", "content": "out"}]},
            ),
        ]
        monkeypatch.setattr(claude_sdk, "get_session_messages", lambda *a, **k: raw)
        assert sut.history(make_session()) == [
            entry(EntryKind.USER, "question"),
            entry(EntryKind.ASSISTANT, "answer"),
            tool_entry("Rodando um comando", "Bash", "ls"),
            entry(EntryKind.TOOL_RESULT, "out"),
        ]


class TestAccountsOfThisMachine:
    @staticmethod
    def accounts(default: str | None) -> str:
        env = {k: v for k, v in os.environ.items() if k != "COCKPIT_DEFAULT_ACCOUNT"}
        if default is not None:
            env["COCKPIT_DEFAULT_ACCOUNT"] = default
        code = (
            "from cockpit.agents.claude_sdk import ACCOUNTS, CONFIG_DIRS, DEFAULT_ACCOUNT;"
            "print(DEFAULT_ACCOUNT.value, [a.value for a in ACCOUNTS], dict(CONFIG_DIRS))"
        )
        return subprocess.run(  # noqa: S603
            [sys.executable, "-c", code], capture_output=True, text=True, check=True, env=env
        ).stdout.strip()

    def test_should_keep_both_accounts_by_default(self) -> None:
        assert self.accounts(None) == (
            "personal ['work', 'personal'] {<Account.WORK: 'work'>: '~/.claude-work'}"
        )

    def test_should_give_the_cli_folder_to_the_work_account(self) -> None:
        assert self.accounts("work") == "work ['work'] {}"

    def test_should_fail_loud_on_an_unknown_account(self) -> None:
        with pytest.raises(subprocess.CalledProcessError):
            self.accounts("other")
