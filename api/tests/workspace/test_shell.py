import asyncio
import os
import time
from pathlib import Path

import pytest

from cockpit.workspace import shell
from cockpit.workspace.shell import BashShell, plain


async def collect(sut: BashShell, command: str, cwd: Path) -> tuple[str, int]:
    printed: list[str] = []

    async def take(text: str) -> None:
        printed.append(text)

    code = await sut.run(command, str(cwd), take)
    return "".join(printed), code


@pytest.fixture
def sut() -> BashShell:
    return BashShell()


class TestBashShell:
    def test_should_hand_over_both_outputs_and_the_exit_code(
        self, sut: BashShell, tmp_path: Path
    ) -> None:
        got = asyncio.run(collect(sut, "echo um; echo dois >&2; exit 3", tmp_path))
        assert got == ("um\ndois\n", 3)

    def test_should_run_in_the_folder(self, sut: BashShell, tmp_path: Path) -> None:
        assert asyncio.run(collect(sut, "pwd", tmp_path)) == (f"{tmp_path}\n", 0)

    def test_should_keep_the_cockpit_wiring_out_of_the_command(
        self, sut: BashShell, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("COCKPIT_HOST_SOCKET", "/run/host.sock")
        monkeypatch.setenv("COCKPIT_DEPLOY", "/srv/deploy.sh")
        monkeypatch.setenv("CLAUDECODE", "1")
        monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "sdk-py")
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/home/x/.claude-work")
        monkeypatch.setenv("KEPT", "sim")
        command = (
            'echo "${COCKPIT_HOST_SOCKET:-a}${COCKPIT_DEPLOY:-b}${CLAUDECODE:-c}'
            '${CLAUDE_CODE_ENTRYPOINT:-d}${CLAUDE_CONFIG_DIR:-e}$KEPT"'
        )
        assert asyncio.run(collect(sut, command, tmp_path)) == ("abcdesim\n", 0)

    def test_should_not_wait_for_input(self, sut: BashShell, tmp_path: Path) -> None:
        assert asyncio.run(collect(sut, "cat; echo fim", tmp_path)) == ("fim\n", 0)

    def test_should_stop_the_command_and_what_it_started(
        self, sut: BashShell, tmp_path: Path
    ) -> None:
        pid_file = tmp_path / "child.pid"
        command = (
            "python3 -c 'import time; time.sleep(60)' & echo $! > child.pid; echo pronto; wait"
        )

        async def scenario() -> int:
            ready = asyncio.Event()

            async def take(text: str) -> None:
                ready.set()

            task = asyncio.create_task(sut.run(command, str(tmp_path), take))
            await asyncio.wait_for(ready.wait(), 5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            return int(pid_file.read_text())

        child = asyncio.run(scenario())
        for _ in range(50):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        pytest.fail("the child process survived the stop")

    def test_should_show_a_broken_character_instead_of_failing(
        self, sut: BashShell, tmp_path: Path
    ) -> None:
        assert asyncio.run(collect(sut, r"printf 'a\xffb'", tmp_path)) == ("a\ufffdb", 0)

    def test_should_kill_a_command_that_ignores_the_stop(
        self, sut: BashShell, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shell, "_GRACE_SECONDS", 0.2)
        command = "trap '' TERM; echo pronto; while :; do read -t 1 < /dev/zero; done"

        async def scenario() -> float:
            ready = asyncio.Event()

            async def take(text: str) -> None:
                ready.set()

            task = asyncio.create_task(sut.run(command, str(tmp_path), take))
            await asyncio.wait_for(ready.wait(), 5)
            started = time.monotonic()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 5)
            return time.monotonic() - started

        assert asyncio.run(scenario()) < 2


class TestPlain:
    @pytest.mark.parametrize(
        ("raw", "shown"),
        [
            ("\x1b[31mvermelho\x1b[0m\n", "vermelho\n"),
            ("a\r\nb\rc", "a\nb\nc"),
            ("\x1b]0;título\x07texto", "texto"),
            ("sem nada", "sem nada"),
        ],
    )
    def test_should_leave_plain_text(self, raw: str, shown: str) -> None:
        assert plain(raw) == shown
