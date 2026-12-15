import asyncio
import codecs
import contextlib
import os
import re
import signal
from collections.abc import Awaitable, Callable
from typing import cast

BASH = "/bin/bash"
_CHUNK = 4096
_GRACE_SECONDS = 3
# The cockpit's own wiring must not reach the person's commands.
_HIDDEN = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CONFIG_DIR"}
# Colours, cursor moves and the like: the conversation shows plain text.
_ESCAPES = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")


def _hidden(name: str) -> bool:
    return name in _HIDDEN or name.startswith("COCKPIT_")


def plain(text: str) -> str:
    return _ESCAPES.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


class BashShell:
    async def run(self, command: str, cwd: str, output: Callable[[str], Awaitable[None]]) -> int:
        process = await asyncio.create_subprocess_exec(  # nosec B603 - the person's own command, by design
            BASH,
            "-c",
            command,
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={k: v for k, v in os.environ.items() if not _hidden(k)},
            # Its own process group: stopping it also stops what it started.
            start_new_session=True,
        )
        stream = cast(asyncio.StreamReader, process.stdout)  # stdout=PIPE above
        try:
            # A chunk may end in the middle of a character.
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            while chunk := await stream.read(_CHUNK):
                if text := decoder.decode(chunk):
                    await output(plain(text))
            return await process.wait()
        except asyncio.CancelledError:
            await _stop(process)
            raise


async def _stop(process: asyncio.subprocess.Process) -> None:
    for sent in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, sent)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(process.wait(), _GRACE_SECONDS)
            return
