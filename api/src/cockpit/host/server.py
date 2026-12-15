"""Keeps the Claude Code processes alive across API restarts.

Deliberately dumb and stdlib-only: the deploy copies this one file out of the release and runs it
with the system Python, so it restarts only when this file changes. It spawns a CLI per session,
relays its stdin and stdout lines, and holds the output while no API is attached.

Protocol, one JSON line to start each connection:
- {"op": "open", "key", "argv", "cwd", "env"}: attach to the session's CLI, spawning it if gone.
  Answered with {"attached": bool} (true when it was already running); then the connection is the
  CLI's stdin and stdout, line for line. Closing it detaches and leaves the CLI running.
- {"op": "kill", "key"}: stop that CLI. Answered with {"ok": true}.
- {"op": "list"}: answered with {"keys": [...]}, the sessions whose CLI is alive.
"""

import asyncio
import contextlib
import json
import logging
import os
import signal
from collections import deque
from pathlib import Path

logger = logging.getLogger(__name__)

# One message can carry a whole file read; the SDK's own reader allows 1 MB by default.
LINE_LIMIT = 64 * 1024 * 1024
# shortcut: output is dropped oldest-first past this while detached; size it by real use.
MAX_HELD = 20_000
STOP_GRACE = 5.0
# The socket too: anything run inside a session (tests included) must not reach this host.
INHERITED_BLOCKLIST = frozenset(
    {"CLAUDECODE", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_ENTRYPOINT", "COCKPIT_HOST_SOCKET"}
)


def _request_id(line: bytes, kind: str) -> str | None:
    """The id of a control request, response or cancel line, None for any other line."""
    if kind.encode() not in line:
        return None
    try:
        message = json.loads(line)
    except ValueError:
        return None
    if not isinstance(message, dict) or message.get("type") != kind:
        return None
    body = message.get("response") or {} if kind == "control_response" else message
    value = body.get("request_id") if isinstance(body, dict) else None
    return value if isinstance(value, str) else None


class Child:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self.client: asyncio.StreamWriter | None = None
        self.held: deque[bytes] = deque(maxlen=MAX_HELD)
        # Permission requests the CLI still waits on: an API that died mid-question gets them again.
        self.unanswered: dict[str, bytes] = {}
        # Set from attach until the CLI answers the client's initialize; see emit.
        self.starting = False
        self.lock = asyncio.Lock()
        self.pump: asyncio.Task[None] | None = None

    async def emit(self, line: bytes) -> None:
        request = _request_id(line, "control_request")
        if request is not None:
            self.unanswered[request] = line
        cancelled = _request_id(line, "control_cancel_request")
        if cancelled is not None:
            self.unanswered.pop(cancelled, None)
        async with self.lock:
            # The SDK buffers only 100 messages until its initialize is answered; a longer replay
            # before that would block its reader and the answer with it.
            if self.client is None or (
                self.starting and _request_id(line, "control_response") is None
            ):
                self.held.append(line)
                return
            await self._send([line])
            if self.starting:
                self.starting = False
                await self._send(self._replay())

    def _replay(self) -> list[bytes]:
        sent = set(self.unanswered)
        replay = list(self.unanswered.values()) + [
            line for line in self.held if _request_id(line, "control_request") not in sent
        ]
        self.held.clear()
        return replay

    async def _send(self, lines: list[bytes]) -> None:
        if self.client is None:
            self.held.extend(lines)
            return
        try:
            for line in lines:
                self.client.write(line)
            await self.client.drain()
        except (ConnectionError, RuntimeError):
            # The API went away mid-write: keep the lines for the next one.
            self.client = None
            self.held.extend(lines)

    async def attach(self, writer: asyncio.StreamWriter) -> None:
        async with self.lock:
            if self.client is not None:
                self.client.close()
            self.client = writer
            self.starting = bool(self.held or self.unanswered)

    async def detach(self, writer: asyncio.StreamWriter) -> None:
        async with self.lock:
            if self.client is writer:
                self.client = None

    async def stdin(self, line: bytes) -> None:
        response = _request_id(line, "control_response")
        if response is not None:
            self.unanswered.pop(response, None)
        if self.process.stdin is None:
            return
        self.process.stdin.write(line)
        await self.process.stdin.drain()

    async def stop(self) -> None:
        """Stops the CLI and what it started (MCP servers, shells): it leads its own group."""
        if self.process.returncode is not None:
            return
        self._signal(signal.SIGTERM)
        try:
            await asyncio.wait_for(self.process.wait(), STOP_GRACE)
        except TimeoutError:
            self._signal(signal.SIGKILL)
            await self.process.wait()

    def _signal(self, number: signal.Signals) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.process.pid, number)


class Host:
    def __init__(self) -> None:
        self.children: dict[str, Child] = {}

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            header = json.loads(await reader.readline())
            op = header.get("op")
            if op == "list":
                await _answer(writer, {"keys": sorted(self.children)})
            elif op == "kill":
                child = self.children.get(header["key"])
                if child is not None:
                    await child.stop()
                await _answer(writer, {"ok": True})
            elif op == "open":
                await self._open(header, reader, writer)
            else:
                await _answer(writer, {"error": "unknown op"})
        except (ValueError, KeyError, TypeError) as error:
            logger.warning("bad request on the host socket: %r", error)
            await _answer(writer, {"error": f"bad request: {error!r}"})
        except ConnectionError:
            return  # the API went away mid-request; the finally below still closes this end
        finally:
            writer.close()

    async def _open(
        self, header: dict[str, object], reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        key = str(header["key"])
        child = self.children.get(key)
        attached = child is not None
        if child is None:
            try:
                child = await self._spawn(key, header)
            except OSError as error:
                logger.warning("could not start session %s: %s", key, error)
                await _answer(writer, {"error": "could not start"})
                return
        await _answer(writer, {"attached": attached})
        await child.attach(writer)
        try:
            while line := await reader.readline():
                await child.stdin(line)
        finally:
            await child.detach(writer)

    async def _spawn(self, key: str, header: dict[str, object]) -> Child:
        argv, overrides = header["argv"], header.get("env") or {}
        if not isinstance(argv, list) or not argv or not isinstance(overrides, dict):
            raise TypeError("open needs argv as a list and env as an object")
        # Each session picks its own account; inherited values would leak into all of them.
        env = {k: v for k, v in os.environ.items() if k not in INHERITED_BLOCKLIST}
        env |= {str(k): str(v) for k, v in overrides.items()}
        process = await asyncio.create_subprocess_exec(
            *(str(a) for a in argv),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=str(header["cwd"]),
            env=env,
            limit=LINE_LIMIT,
            start_new_session=True,
        )
        child = Child(process)
        self.children[key] = child
        child.pump = asyncio.create_task(self._pump(key, child))
        logger.info("started session %s (pid %s)", key, process.pid)
        return child

    async def _pump(self, key: str, child: Child) -> None:
        stdout = child.process.stdout
        try:
            while stdout is not None and (line := await stdout.readline()):
                await child.emit(line)
        finally:
            await child.process.wait()
            if self.children.get(key) is child:
                del self.children[key]
            async with child.lock:
                if child.client is not None:
                    child.client.close()
            logger.info("session %s ended (exit %s)", key, child.process.returncode)

    async def stop_all(self) -> None:
        await asyncio.gather(*(child.stop() for child in self.children.values()))


async def _answer(writer: asyncio.StreamWriter, body: dict[str, object]) -> None:
    writer.write(json.dumps(body).encode() + b"\n")
    await writer.drain()


def socket_path() -> Path:
    configured = os.environ.get("COCKPIT_HOST_SOCKET")
    if configured:
        return Path(configured)
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "cockpit-host.sock"


async def serve(path: Path, stop: asyncio.Event | None = None) -> None:
    """Runs until SIGTERM or SIGINT (or until `stop` is set), then ends every session."""
    host = Host()
    path.unlink(missing_ok=True)
    # Only this user may connect: whoever does can run any command as them.
    old = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(host.handle, path=str(path), limit=LINE_LIMIT)
    finally:
        os.umask(old)
    if stop is None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
    logger.info("listening on %s", path)
    async with server:
        await stop.wait()
        # Ending the sessions closes their connections, which the server waits on to close.
        await host.stop_all()
    with contextlib.suppress(FileNotFoundError):
        path.unlink()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(serve(socket_path()))


if __name__ == "__main__":
    main()
