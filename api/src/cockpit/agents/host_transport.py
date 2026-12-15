"""Talks to the sessions host (cockpit.host.server), which keeps each CLI alive across restarts."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, CLIConnectionError
from claude_agent_sdk._internal.transport import Transport
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
from claude_agent_sdk._version import __version__
from claude_agent_sdk.types import _configure_can_use_tool

logger = logging.getLogger(__name__)

LINE_LIMIT = 64 * 1024 * 1024


def launch(options: ClaudeAgentOptions) -> tuple[list[str], dict[str, str]]:
    """The command and environment the SDK itself would start the CLI with.

    shortcut: leans on the SDK's private command builder, pinned by the lockfile; a test runs it
    against the installed SDK, so an upgrade that moves it fails there first.
    """
    # The prompt only matters to a CLI the SDK spawns itself; this one takes input over the socket.
    cli = SubprocessCLITransport(prompt="", options=_configure_can_use_tool(options))
    env = {
        "CLAUDE_CODE_ENTRYPOINT": "sdk-py",
        **options.env,
        "CLAUDE_AGENT_SDK_VERSION": __version__,
        # The SDK waits for the CLI's idle signal before closing stdin; it asks for it so.
        "CLAUDE_CODE_SDK_READS_SESSION_STATE": "1",
    }
    if options.cwd:
        env["PWD"] = str(options.cwd)
    return cli._build_command(), env


async def _ask(socket: Path, request: dict[str, object]) -> dict[str, Any]:
    reader, writer = await asyncio.open_unix_connection(str(socket))
    try:
        writer.write(json.dumps(request).encode() + b"\n")
        await writer.drain()
        answer: dict[str, Any] = json.loads(await reader.readline())
        return answer
    finally:
        writer.close()


async def alive(socket: Path) -> set[str]:
    """Sessions whose CLI outlived the last restart; none when the host is not running."""
    try:
        answer = await _ask(socket, {"op": "list"})
    except (OSError, ValueError) as error:
        logger.warning("sessions host not reachable at %s: %r", socket, error)
        return set()
    return {str(key) for key in answer["keys"]}


async def kill(socket: Path, key: str) -> None:
    await _ask(socket, {"op": "kill", "key": key})


class HostTransport(Transport):
    """The SDK's view of a CLI the host runs: closing detaches, the process lives on."""

    def __init__(self, socket: Path, key: str, options: ClaudeAgentOptions) -> None:
        self._socket = socket
        self._key = key
        self._options = options
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        # True when the CLI was already running: the session picked up where it was.
        self.reattached = False

    async def connect(self) -> None:
        argv, env = launch(self._options)
        header = {
            "op": "open",
            "key": self._key,
            "argv": argv,
            "cwd": str(self._options.cwd),
            "env": env,
        }
        try:
            self._reader, self._writer = await asyncio.open_unix_connection(
                str(self._socket), limit=LINE_LIMIT
            )
            self._writer.write(json.dumps(header).encode() + b"\n")
            await self._writer.drain()
            line = await self._reader.readline()
        except OSError as error:
            await self.close()
            raise CLIConnectionError("sessions host not reachable") from error
        answer = json.loads(line or b"{}")
        if "attached" not in answer:
            await self.close()
            raise CLIConnectionError(f"sessions host refused: {answer.get('error', 'no answer')}")
        self.reattached = bool(answer["attached"])

    async def write(self, data: str) -> None:
        if self._writer is None:
            raise CLIConnectionError("not connected to the sessions host")
        self._writer.write(data.encode())
        await self._writer.drain()

    async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        if self._reader is None:
            return
        while line := await self._reader.readline():
            if line.strip():
                yield json.loads(line)

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            self._writer = None

    def is_ready(self) -> bool:
        return self._writer is not None

    async def end_input(self) -> None:
        """The session's input stays open: the CLI outlives this connection."""

    async def kill(self) -> None:
        await kill(self._socket, self._key)
