import asyncio
import json
import logging
import os
import signal
import stat
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from cockpit.host import server
from cockpit.host.server import Host, serve, socket_path

# Echoes each stdin line; {"ask": id} makes it print a permission request, {"init": id} the
# answer to the SDK's initialize, and {"cancel": id} a cancelled request, as the CLI does.
FAKE_CLI = """
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("ask"):
        out = {"type": "control_request", "request_id": msg["ask"], "request": {}}
    elif msg.get("init"):
        out = {"type": "control_response", "response": {"request_id": msg["init"]}}
    elif msg.get("cancel"):
        out = {"type": "control_cancel_request", "request_id": msg["cancel"]}
    else:
        out = {"echo": msg}
    print(json.dumps(out), flush=True)
"""

HERE = str(Path(__file__).parent)
Conn = tuple[asyncio.StreamReader, asyncio.StreamWriter]
Scenario = Callable[[Host, Path], Awaitable[None]]
Runner = Callable[[Scenario], None]


def run_with_host(scenario: Scenario) -> None:
    async def main() -> None:
        # Short path: a unix socket path is capped near 108 bytes.
        path = Path(tempfile.mkdtemp(prefix="h")) / "s.sock"
        host = Host()
        server_ = await asyncio.start_unix_server(
            host.handle, path=str(path), limit=server.LINE_LIMIT
        )
        try:
            await scenario(host, path)
        finally:
            server_.close()
            await host.stop_all()

    asyncio.run(main())


async def send(writer: asyncio.StreamWriter, body: object) -> None:
    writer.write(json.dumps(body).encode() + b"\n")
    await writer.drain()


async def read(reader: asyncio.StreamReader) -> dict[str, object]:
    line = await asyncio.wait_for(reader.readline(), 5)
    return json.loads(line) if line else {}


async def until(check: Callable[[], bool]) -> None:
    for _ in range(250):
        if check():
            return
        await asyncio.sleep(0.02)
    raise TimeoutError


async def open_session(path: Path, cwd: str = HERE) -> tuple[Conn, dict[str, object]]:
    reader, writer = await asyncio.open_unix_connection(str(path))
    argv = [sys.executable, "-c", FAKE_CLI]
    await send(writer, {"op": "open", "key": "a", "argv": argv, "cwd": cwd, "env": {"X": "1"}})
    return (reader, writer), await read(reader)


async def ask(path: Path, body: dict[str, object]) -> dict[str, object]:
    reader, writer = await asyncio.open_unix_connection(str(path))
    await send(writer, body)
    answer = await read(reader)
    writer.close()
    return answer


class TestHost:
    @pytest.fixture
    def sut(self) -> Runner:
        return run_with_host

    def test_should_spawn_and_relay_lines_both_ways(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (reader, writer), answer = await open_session(path)
            assert answer == {"attached": False}
            await send(writer, {"n": 1})
            assert await read(reader) == {"echo": {"n": 1}}
            assert await ask(path, {"op": "list"}) == {"keys": ["a"]}

        sut(scenario)

    def test_should_hold_output_while_detached_and_replay_it(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (_, writer), _ = await open_session(path)
            writer.close()
            await until(lambda: host.children["a"].client is None)
            await host.children["a"].stdin(b'{"n": 1}\n')
            await until(lambda: len(host.children["a"].held) == 1)
            (reader, writer), answer = await open_session(path)
            assert answer == {"attached": True}
            await send(writer, {"init": "i1"})
            assert await read(reader) == {
                "type": "control_response",
                "response": {"request_id": "i1"},
            }
            assert await read(reader) == {"echo": {"n": 1}}
            assert host.children["a"].held == type(host.children["a"].held)()

        sut(scenario)

    def test_should_ask_an_unanswered_question_again_after_a_reattach(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (reader, writer), _ = await open_session(path)
            await send(writer, {"ask": "q1"})
            await send(writer, {"ask": "q2"})
            assert (await read(reader))["request_id"] == "q1"
            assert (await read(reader))["request_id"] == "q2"
            answered = {"type": "control_response", "response": {"request_id": "q1"}}
            await send(writer, answered)
            assert await read(reader) == {"echo": answered}
            writer.close()
            (reader, writer), _ = await open_session(path)
            await send(writer, {"init": "i1"})
            assert (await read(reader))["type"] == "control_response"
            assert await read(reader) == {
                "type": "control_request",
                "request_id": "q2",
                "request": {},
            }

        sut(scenario)

    def test_should_kill_a_session_for_good(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (reader, _), _ = await open_session(path)
            assert await ask(path, {"op": "kill", "key": "a"}) == {"ok": True}
            assert await read(reader) == {}
            await until(lambda: "a" not in host.children)
            assert await ask(path, {"op": "list"}) == {"keys": []}

        sut(scenario)

    def test_should_answer_a_kill_for_an_unknown_session(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            assert await ask(path, {"op": "kill", "key": "zz"}) == {"ok": True}

        sut(scenario)

    @pytest.mark.parametrize(
        "body",
        [
            {"op": "dance"},
            {"op": "open", "key": "a", "argv": "claude", "cwd": HERE},
            {"op": "open", "key": "a", "argv": [], "cwd": HERE},
            {"op": "kill"},
        ],
    )
    def test_should_refuse_a_bad_request(self, sut: Runner, body: dict[str, object]) -> None:
        async def scenario(host: Host, path: Path) -> None:
            assert "error" in await ask(path, body)
            assert host.children == {}

        sut(scenario)

    def test_should_say_when_the_cli_cannot_start(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            _, answer = await open_session(path, cwd="/no/such/folder")
            assert answer == {"error": "could not start"}
            assert host.children == {}

        sut(scenario)


# Prints what the CLI was started with, then echoes, so the environment can be checked.
ENV_CLI = """
import json, os, sys
keep = ("X", "PATH", "CLAUDE_CONFIG_DIR", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "COCKPIT_HOST_SOCKET")
print(json.dumps({"cwd": os.getcwd(), "env": {k: os.environ.get(k) for k in keep}}), flush=True)
for line in sys.stdin:
    print(line, end="", flush=True)
"""


class TestSpawn:
    @pytest.fixture
    def sut(self) -> Runner:
        return run_with_host

    def test_should_start_the_cli_in_its_folder_with_only_its_own_account(
        self, sut: Runner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
            monkeypatch.setenv(name, "inherited")
        monkeypatch.setenv("COCKPIT_HOST_SOCKET", "/run/live.sock")

        async def scenario(host: Host, path: Path) -> None:
            reader, writer = await asyncio.open_unix_connection(str(path))
            argv = [sys.executable, "-c", ENV_CLI]
            await send(
                writer, {"op": "open", "key": "a", "argv": argv, "cwd": HERE, "env": {"X": 1}}
            )
            assert await read(reader) == {"attached": False}
            started = await read(reader)
            assert started["cwd"] == HERE
            assert started["env"] == {
                "X": "1",
                "PATH": os.environ["PATH"],
                "CLAUDE_CONFIG_DIR": None,
                "CLAUDECODE": None,
                "CLAUDE_CODE_ENTRYPOINT": None,
                "COCKPIT_HOST_SOCKET": None,
            }

        sut(scenario)

    def test_should_relay_a_line_bigger_than_the_default_buffer(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (reader, writer), _ = await open_session(path)
            big = "x" * 200_000
            await send(writer, {"big": big})
            reader._limit = 1_000_000  # type: ignore[attr-defined]  # the test's own side
            assert await read(reader) == {"echo": {"big": big}}

        sut(scenario)

    def test_should_forget_a_cli_that_exits_and_close_its_connection(
        self, sut: Runner, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario(host: Host, path: Path) -> None:
            reader, writer = await asyncio.open_unix_connection(str(path))
            argv = [sys.executable, "-c", "print('{}')"]
            with caplog.at_level(logging.INFO):
                await send(writer, {"op": "open", "key": "a", "argv": argv, "cwd": HERE})
                assert await read(reader) == {"attached": False}
                assert await read(reader) == {}
                assert await read(reader) == {}
                await until(lambda: "a" not in host.children)
            messages = [r.getMessage() for r in caplog.records]
            assert any(m.startswith("started session a (pid ") for m in messages)
            assert "started session a (pid None)" not in messages
            assert "session a ended (exit 0)" in messages

        sut(scenario)

    def test_should_log_a_bad_request(self, sut: Runner, caplog: pytest.LogCaptureFixture) -> None:
        async def scenario(host: Host, path: Path) -> None:
            with caplog.at_level(logging.WARNING):
                await ask(path, {"op": "kill"})
            assert "bad request on the host socket: KeyError('key')" in [
                r.getMessage() for r in caplog.records
            ]

        sut(scenario)

    def test_should_log_a_cli_that_cannot_start(
        self, sut: Runner, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario(host: Host, path: Path) -> None:
            with caplog.at_level(logging.WARNING):
                await open_session(path, cwd="/no/such/folder")
            assert any(
                r.getMessage().startswith("could not start session a: [Errno 2]")
                for r in caplog.records
            )

        sut(scenario)

    def test_should_list_sessions_in_order(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            for key in ("b", "a"):
                reader, writer = await asyncio.open_unix_connection(str(path))
                argv = [sys.executable, "-c", FAKE_CLI]
                await send(writer, {"op": "open", "key": key, "argv": argv, "cwd": HERE})
                await read(reader)
            assert await ask(path, {"op": "list"}) == {"keys": ["a", "b"]}

        sut(scenario)


class TestSocketPath:
    def test_should_use_the_configured_socket(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("COCKPIT_HOST_SOCKET", "/x/h.sock")
        assert socket_path() == Path("/x/h.sock")

    def test_should_live_in_the_runtime_dir(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("COCKPIT_HOST_SOCKET", raising=False)
        monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/me")
        assert socket_path() == Path("/run/me/cockpit-host.sock")

    def test_should_fall_back_to_the_user_runtime_dir(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("COCKPIT_HOST_SOCKET", raising=False)
        monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
        assert socket_path() == Path(f"/run/user/{os.getuid()}/cockpit-host.sock")


class TestServe:
    @pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
    def test_should_stop_on_a_signal(self, sig: signal.Signals) -> None:
        async def scenario() -> None:
            path = Path(tempfile.mkdtemp(prefix="g")) / "s.sock"
            serving = asyncio.create_task(serve(path))
            await until(lambda: path.is_socket())
            os.kill(os.getpid(), sig)
            await asyncio.wait_for(serving, 10)
            assert not path.exists()

        asyncio.run(scenario())

    def test_should_relay_big_lines_when_serving(self) -> None:
        async def scenario() -> None:
            path = Path(tempfile.mkdtemp(prefix="b")) / "s.sock"
            stop = asyncio.Event()
            serving = asyncio.create_task(serve(path, stop))
            await until(lambda: path.is_socket())
            reader, writer = await asyncio.open_unix_connection(str(path), limit=1_000_000)
            argv = [sys.executable, "-c", FAKE_CLI]
            header = {"op": "open", "key": "a", "argv": argv, "cwd": HERE, "x": "y" * 200_000}
            await send(writer, header)
            assert await read(reader) == {"attached": False}
            stop.set()
            await asyncio.wait_for(serving, 10)

        asyncio.run(scenario())

    def test_should_serve_privately_and_end_every_session_on_stop(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def scenario() -> None:
            path = Path(tempfile.mkdtemp(prefix="v")) / "s.sock"
            path.write_text("left by a crash")
            stop = asyncio.Event()
            with caplog.at_level(logging.INFO):
                serving = asyncio.create_task(serve(path, stop))
                await until(lambda: path.is_socket())
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            (reader, _), _ = await open_session(path)
            stop.set()
            await asyncio.wait_for(serving, 10)
            assert await read(reader) == {}
            assert not path.exists()
            assert f"listening on {path}" in [r.getMessage() for r in caplog.records]

        asyncio.run(scenario())

    def test_should_run_until_stopped_from_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        served: list[Path] = []
        logs: list[dict[str, object]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kw: logs.append(kw))

        async def fake_serve(path: Path, stop: asyncio.Event | None = None) -> None:
            served.append(path)

        monkeypatch.setattr(server, "serve", fake_serve)
        monkeypatch.setenv("COCKPIT_HOST_SOCKET", "/x/h.sock")
        server.main()
        assert served == [Path("/x/h.sock")]
        assert logs == [{"level": logging.INFO}]


STUBBORN_CLI = """
import signal, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
print("{}", flush=True)
time.sleep(60)
"""

# Starts a grandchild, as the CLI starts MCP servers and shells, and says its pid.
PARENT_CLI = """
import subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(grandchild.pid, flush=True)
time.sleep(60)
"""


class TestChild:
    def test_should_stop_what_the_cli_started_too(self) -> None:
        async def scenario() -> int:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                PARENT_CLI,
                stdout=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
            assert process.stdout is not None
            grandchild = int(await process.stdout.readline())
            await server.Child(process).stop()
            return grandchild

        grandchild = asyncio.run(scenario())
        for _ in range(100):
            try:
                os.kill(grandchild, 0)
            except ProcessLookupError:
                return
            time.sleep(0.02)
        pytest.fail("the CLI's own child outlived it")

    def test_should_kill_a_cli_that_ignores_the_stop_request(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(server, "STOP_GRACE", 0.3)

        async def scenario() -> int | None:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                STUBBORN_CLI,
                stdout=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
            assert process.stdout is not None
            await process.stdout.readline()
            child = server.Child(process)
            assert child.pump is None
            await asyncio.wait_for(child.stop(), 5)
            await child.stop()
            return process.returncode

        assert asyncio.run(scenario()) == -9

    def test_should_hold_only_the_newest_output_while_detached(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(server, "MAX_HELD", 2)

        async def scenario() -> list[bytes]:
            child = server.Child(await asyncio.create_subprocess_exec(sys.executable, "-c", ""))
            for n in (b"1", b"2", b"3"):
                await child.emit(n + b"\n")
            return list(child.held)

        assert asyncio.run(scenario()) == [b"2\n", b"3\n"]

    def test_should_keep_a_line_the_api_could_not_take(self) -> None:
        class Gone:
            def write(self, data: bytes) -> None: ...

            async def drain(self) -> None:
                raise ConnectionResetError

        async def scenario() -> tuple[object, list[bytes]]:
            child = server.Child(await asyncio.create_subprocess_exec(sys.executable, "-c", ""))
            child.client = Gone()  # type: ignore[assignment]
            await child.emit(b"1\n")
            await child.emit(b"2\n")
            return child.client, list(child.held)

        assert asyncio.run(scenario()) == (None, [b"1\n", b"2\n"])


class TestRequestId:
    @pytest.mark.parametrize(
        ("line", "kind", "expected"),
        [
            (b'{"type": "control_request", "request_id": "q"}', "control_request", "q"),
            (
                b'{"type": "control_response", "response": {"request_id": "q"}}',
                "control_response",
                "q",
            ),
            (b'{"type": "control_request", "request_id": 5}', "control_request", None),
            (
                b'{"type": "control_response", "response": "control_response"}',
                "control_response",
                None,
            ),
            (b'["control_request"]', "control_request", None),
            (b'{"type": "user", "text": "control_request"}', "control_request", None),
            (b"control_request but not json", "control_request", None),
            (b'{"type": "control_request", "request_id": "q"}', "control_response", None),
        ],
    )
    def test_should_read_the_id_only_from_its_own_kind(
        self, line: bytes, kind: str, expected: str | None
    ) -> None:
        assert server._request_id(line, kind) == expected


class TestRelay:
    @pytest.fixture
    def sut(self) -> Runner:
        return run_with_host

    def test_should_send_a_question_asked_while_detached_only_once(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (_, writer), _ = await open_session(path)
            writer.close()
            await until(lambda: host.children["a"].client is None)
            await host.children["a"].stdin(b'{"ask": "q"}\n')
            await host.children["a"].stdin(b'{"n": 1}\n')
            await until(lambda: len(host.children["a"].held) == 2)
            (reader, writer), _ = await open_session(path)
            await send(writer, {"init": "i1"})
            assert (await read(reader))["type"] == "control_response"
            assert (await read(reader))["request_id"] == "q"
            assert await read(reader) == {"echo": {"n": 1}}

        sut(scenario)

    def test_should_hold_new_output_until_the_initialize_is_answered(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (_, writer), _ = await open_session(path)
            writer.close()
            child = host.children["a"]
            await until(lambda: child.client is None)
            await child.stdin(b'{"n": 1}\n')
            await until(lambda: len(child.held) == 1)
            (reader, writer), _ = await open_session(path)
            await child.stdin(b'{"n": 2}\n')
            await until(lambda: len(child.held) == 2)
            await send(writer, {"init": "i1"})
            assert (await read(reader))["type"] == "control_response"
            assert await read(reader) == {"echo": {"n": 1}}
            assert await read(reader) == {"echo": {"n": 2}}
            assert child.starting is False

        sut(scenario)

    def test_should_forget_a_question_the_cli_cancelled(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (reader, writer), _ = await open_session(path)
            await send(writer, {"ask": "q1"})
            assert (await read(reader))["request_id"] == "q1"
            await send(writer, {"cancel": "q1"})
            assert await read(reader) == {"type": "control_cancel_request", "request_id": "q1"}
            assert host.children["a"].unanswered == {}

        sut(scenario)

    def test_should_ignore_an_answer_to_an_unknown_question(self, sut: Runner) -> None:
        async def scenario(host: Host, path: Path) -> None:
            (reader, writer), _ = await open_session(path)
            stray = {"type": "control_response", "response": {"request_id": "nope"}}
            await send(writer, stray)
            assert await read(reader) == {"echo": stray}

        sut(scenario)

    def test_should_keep_the_cli_stderr_out_of_the_host_log(
        self, sut: Runner, capfd: pytest.CaptureFixture[str]
    ) -> None:
        async def scenario(host: Host, path: Path) -> None:
            reader, writer = await asyncio.open_unix_connection(str(path))
            argv = [sys.executable, "-c", "import sys; sys.stderr.write('noise'); print('{}')"]
            await send(writer, {"op": "open", "key": "a", "argv": argv, "cwd": HERE})
            await read(reader)
            assert await read(reader) == {}

        sut(scenario)
        assert "noise" not in capfd.readouterr().err
