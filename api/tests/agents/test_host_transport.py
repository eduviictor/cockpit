import asyncio
import json
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, CLIConnectionError, PermissionResultAllow
from claude_agent_sdk._version import __version__ as sdk_version

from cockpit.agents import host_transport
from cockpit.agents.host_transport import HostTransport, alive, kill, launch
from cockpit.host.server import Host

HERE = str(Path(__file__).parent)
ENV_THEN_ECHO = (
    "import json, os, sys\n"
    "print(json.dumps({'x': os.environ.get('X'), 'cwd': os.getcwd()}), flush=True)\n"
    "for line in sys.stdin: print(line, end='', flush=True)"
)
Scenario = Callable[[Path], Awaitable[None]]


def with_host(scenario: Scenario) -> None:
    async def main() -> None:
        path = Path(tempfile.mkdtemp(prefix="t")) / "s.sock"
        host = Host()
        server = await asyncio.start_unix_server(host.handle, path=str(path))
        try:
            await scenario(path)
        finally:
            server.close()
            await host.stop_all()

    asyncio.run(main())


async def allow(*_: object) -> PermissionResultAllow:
    return PermissionResultAllow()


def options() -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        cwd=HERE, cli_path="/bin/claude", env={"CLAUDE_CONFIG_DIR": "/c"}, can_use_tool=allow
    )


class TestLaunch:
    def test_should_build_the_command_the_sdk_would_run(self) -> None:
        argv, env = launch(options())
        assert argv[0] == "/bin/claude"
        assert argv[argv.index("--input-format") + 1] == "stream-json"
        assert "--permission-prompt-tool=stdio" in argv
        assert env == {
            "CLAUDE_CODE_ENTRYPOINT": "sdk-py",
            "CLAUDE_CONFIG_DIR": "/c",
            "CLAUDE_AGENT_SDK_VERSION": sdk_version,
            "CLAUDE_CODE_SDK_READS_SESSION_STATE": "1",
            "PWD": HERE,
        }

    def test_should_leave_the_folder_out_when_there_is_none(self) -> None:
        _, env = launch(ClaudeAgentOptions(cli_path="/bin/claude"))
        assert "PWD" not in env


class TestHostTransport:
    @pytest.fixture(autouse=True)
    def launched(self, monkeypatch: pytest.MonkeyPatch) -> list[ClaudeAgentOptions]:
        launched: list[ClaudeAgentOptions] = []

        def fake(given: ClaudeAgentOptions) -> tuple[list[str], dict[str, str]]:
            launched.append(given)
            return [sys.executable, "-c", ENV_THEN_ECHO], {"X": "1"}

        monkeypatch.setattr(host_transport, "launch", fake)
        return launched

    @pytest.fixture
    def sut(self) -> Callable[[Scenario], None]:
        return with_host

    def test_should_relay_messages_and_say_when_it_reattached(
        self, sut: Callable[[Scenario], None], launched: list[ClaudeAgentOptions]
    ) -> None:
        given = options()

        async def scenario(path: Path) -> None:
            first = HostTransport(path, "a", given)
            await first.connect()
            assert launched == [given]
            assert (first.reattached, first.is_ready()) == (False, True)
            messages = aiter(first.read_messages())
            assert await anext(messages) == {"x": "1", "cwd": HERE}
            await first.write(json.dumps({"n": 1}) + "\n")
            assert await anext(messages) == {"n": 1}
            await first.end_input()
            await first.close()
            assert first.is_ready() is False
            second = HostTransport(path, "a", options())
            await second.connect()
            assert second.reattached is True
            assert await alive(path) == {"a"}
            await second.kill()
            assert [m async for m in second.read_messages()] == []

        sut(scenario)

    def test_should_fail_when_the_host_refuses(self, sut: Callable[[Scenario], None]) -> None:
        async def scenario(path: Path) -> None:
            bad = ClaudeAgentOptions(cwd="/no/such/folder", cli_path="/bin/claude")
            with pytest.raises(
                CLIConnectionError, match=r"^sessions host refused: could not start$"
            ):
                await HostTransport(path, "a", bad).connect()

        sut(scenario)

    def test_should_fail_to_write_before_connecting(self) -> None:
        sut = HostTransport(Path("/nowhere.sock"), "a", options())
        with pytest.raises(CLIConnectionError, match=r"^not connected to the sessions host$"):
            asyncio.run(sut.write("{}\n"))

    def test_should_read_nothing_before_connecting(self) -> None:
        async def read_all() -> list[dict[str, Any]]:
            sut = HostTransport(Path("/nowhere.sock"), "a", options())
            return [m async for m in sut.read_messages()]

        assert asyncio.run(read_all()) == []

    def test_should_fail_when_the_host_is_down(self) -> None:
        sut = HostTransport(Path("/nowhere.sock"), "a", options())
        with pytest.raises(CLIConnectionError, match=r"^sessions host not reachable$"):
            asyncio.run(sut.connect())

    def test_should_fail_when_the_host_hangs_up_without_answering(self) -> None:
        async def scenario() -> None:
            path = Path(tempfile.mkdtemp(prefix="u")) / "s.sock"

            async def hang_up(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
                await reader.readline()
                writer.close()

            server = await asyncio.start_unix_server(hang_up, path=str(path))
            try:
                transport = HostTransport(path, "a", options())
                with pytest.raises(CLIConnectionError, match=r"^sessions host refused: no answer$"):
                    await transport.connect()
                assert transport.is_ready() is False
            finally:
                server.close()

        asyncio.run(scenario())


class TestAlive:
    def test_should_find_nothing_and_say_so_when_the_host_is_down(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        assert asyncio.run(alive(Path("/nowhere.sock"))) == set()
        assert [r.getMessage() for r in caplog.records] == [
            "sessions host not reachable at /nowhere.sock: "
            "FileNotFoundError(2, 'No such file or directory')"
        ]

    def test_should_raise_when_killing_without_a_host(self) -> None:
        with pytest.raises(FileNotFoundError):
            asyncio.run(kill(Path("/nowhere.sock"), "a"))
