import os
import subprocess
from pathlib import Path

import pytest

from cockpit.server.release import STALE_SECONDS, Releases, Version, running_release

MAIN = "df706b9f8c20aaaabbbbccccddddeeeeffff0000\trefs/heads/main\n"


class FakeGit:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.options: list[dict[str, object]] = []
        self.fail = False

    def __call__(self, args: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        self.options.append(options)
        if self.fail:
            raise subprocess.CalledProcessError(128, args)
        return subprocess.CompletedProcess(args, 0, stdout=MAIN)


@pytest.fixture
def git(monkeypatch: pytest.MonkeyPatch) -> FakeGit:
    fake = FakeGit()
    monkeypatch.setattr(subprocess, "run", fake)
    return fake


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class TestReleases:
    @pytest.fixture
    def clock(self) -> Clock:
        return Clock()

    @pytest.fixture
    def sut(self, tmp_path: Path, clock: Clock) -> Releases:
        return Releases(live=tmp_path, repo=Path("/repo"), running="d12b673761cf", clock=clock)

    def _state(self, live: Path, text: str, mtime: float) -> None:
        path = live / "deploy-state"
        path.write_text(text)
        os.utime(path, (mtime, mtime))

    def test_should_report_running_and_main(self, sut: Releases, git: FakeGit) -> None:
        assert sut.version() == Version(
            running="d12b673761cf", latest="df706b9f8c20", updating=False, last_failed=False
        )
        assert git.calls == [
            ["/usr/bin/git", "-C", "/repo", "ls-remote", "origin", "refs/heads/main"]
        ]
        assert git.options == [{"capture_output": True, "check": True, "text": True, "timeout": 15}]

    def test_should_ask_github_once_per_ttl(
        self, sut: Releases, git: FakeGit, clock: Clock
    ) -> None:
        sut.version()
        clock.now += 59.9
        sut.version()
        assert len(git.calls) == 1
        clock.now += 0.1
        sut.version()
        assert len(git.calls) == 2

    def test_should_keep_last_answer_when_github_fails(
        self, sut: Releases, git: FakeGit, clock: Clock, caplog: pytest.LogCaptureFixture
    ) -> None:
        sut.version()
        git.fail = True
        clock.now += 61

        assert sut.version().latest == "df706b9f8c20"
        [record] = caplog.records
        assert record.getMessage() == "could not ask GitHub for main"
        assert record.exc_info is not None

    def test_should_not_know_main_when_github_never_answered(
        self, sut: Releases, git: FakeGit
    ) -> None:
        git.fail = True

        assert sut.version().latest is None

    def test_should_report_update_in_progress(
        self, sut: Releases, git: FakeGit, tmp_path: Path, clock: Clock
    ) -> None:
        self._state(tmp_path, "updating \n", clock.now - STALE_SECONDS)

        assert sut.version().updating is True

    def test_should_ignore_update_that_died(
        self, sut: Releases, git: FakeGit, tmp_path: Path, clock: Clock
    ) -> None:
        self._state(tmp_path, "updating \n", clock.now - STALE_SECONDS - 1)

        assert sut.version().updating is False

    def test_should_report_failed_update(
        self, sut: Releases, git: FakeGit, tmp_path: Path, clock: Clock
    ) -> None:
        self._state(tmp_path, "failed c11f6a108449\n", clock.now)

        version = sut.version()
        assert (version.updating, version.last_failed) == (False, True)

    def test_should_report_nothing_after_success(
        self, sut: Releases, git: FakeGit, tmp_path: Path, clock: Clock
    ) -> None:
        self._state(tmp_path, "ok df706b9f8c20\n", clock.now)

        version = sut.version()
        assert (version.updating, version.last_failed) == (False, False)


class TestRunningRelease:
    def test_should_read_release_from_service_folder(self) -> None:
        cwd = Path("/home/u/.local/share/cockpit/releases/d12b673761cf/api")

        assert running_release(cwd) == "d12b673761cf"

    def test_should_be_none_in_development_checkout(self) -> None:
        assert running_release(Path("/home/u/Documents/dev/cockpit/api")) is None
