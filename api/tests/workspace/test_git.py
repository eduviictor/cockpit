import asyncio
import json
import logging
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from cockpit.core.errors import NotARepoError, WorktreeUnavailableError
from cockpit.core.models import ChangedFile, Changes, Checks, FileChange, PullRequest
from cockpit.workspace import git
from cockpit.workspace.git import GH, GIT, GitWorkspace, parse_numstat, parse_pr, parse_status, run

PR = {
    "number": 24,
    "url": "https://github.com/eduviictor/cockpit/pull/24",
    "state": "OPEN",
    "statusCheckRollup": [
        {"conclusion": "SUCCESS", "status": "COMPLETED"},
        {"conclusion": "", "status": "IN_PROGRESS"},
        {"state": "SUCCESS"},
    ],
}


class TestParseStatus:
    def test_should_read_each_kind_of_change(self) -> None:
        porcelain = (
            " M src/a.py\0A  src/b.py\0 D old.py\0?? notes.md\0R  new.py\0was.py\0MM both.py\0"
        )
        assert parse_status(porcelain) == [
            ("src/a.py", FileChange.MODIFIED),
            ("src/b.py", FileChange.ADDED),
            ("old.py", FileChange.DELETED),
            ("notes.md", FileChange.UNTRACKED),
            ("new.py", FileChange.RENAMED),
            ("both.py", FileChange.MODIFIED),
        ]

    def test_should_read_nothing_from_a_clean_tree(self) -> None:
        assert parse_status("") == []

    def test_should_read_a_one_letter_path(self) -> None:
        assert parse_status("?? a\0") == [("a", FileChange.UNTRACKED)]

    def test_should_keep_reading_after_a_short_entry(self) -> None:
        assert parse_status("x\0 M a.py\0") == [("a.py", FileChange.MODIFIED)]


class TestParseNumstat:
    def test_should_count_lines_and_skip_binaries(self) -> None:
        assert parse_numstat("12\t3\tsrc/a.py\0-\t-\tlogo.png\0bad\0") == {
            "src/a.py": (12, 3),
            "logo.png": (None, None),
        }

    def test_should_keep_tabs_and_spaces_inside_the_path(self) -> None:
        assert parse_numstat("junk\x001\t2\t a\tb.py\0") == {" a\tb.py": (1, 2)}


class TestParsePr:
    def test_should_read_the_pr_and_wait_for_running_checks(self) -> None:
        assert parse_pr(json.dumps(PR)) == PullRequest(
            number=24,
            url="https://github.com/eduviictor/cockpit/pull/24",
            state="OPEN",
            checks=Checks.PENDING,
        )

    @pytest.mark.parametrize(
        ("rollup", "checks"),
        [
            (
                [{"conclusion": "SUCCESS"}, {"conclusion": "SKIPPED"}, {"state": "SUCCESS"}],
                Checks.OK,
            ),
            (
                [{"conclusion": "SUCCESS"}, {"conclusion": "FAILURE"}, {"status": "QUEUED"}],
                Checks.FAIL,
            ),
            ([{"state": "ERROR"}], Checks.FAIL),
            (
                [{"conclusion": "SUCCESS"}, {"conclusion": "NEUTRAL"}, {"conclusion": "SKIPPED"}],
                Checks.OK,
            ),
            ([], None),
            (None, None),
        ],
    )
    def test_should_sum_up_the_checks(self, rollup: object, checks: Checks | None) -> None:
        pr = parse_pr(json.dumps({**PR, "statusCheckRollup": rollup}))
        assert pr is not None
        assert pr.checks is checks

    @pytest.mark.parametrize("raw", ["not json", "[]", json.dumps({"number": 1})])
    def test_should_read_no_pr_from_unexpected_output(self, raw: str) -> None:
        assert parse_pr(raw) is None


BRANCH = f"{GIT} rev-parse --abbrev-ref HEAD"
STATUS = f"{GIT} status --porcelain=v1 -z"
NUMSTAT = f"{GIT} diff --numstat -z --no-renames HEAD"
TOP = f"{GIT} rev-parse --show-toplevel"
PR_VIEW = f"{GH} pr view --json number,url,state,statusCheckRollup"


class FakeRun:
    def __init__(self, outputs: dict[str, str | None]) -> None:
        self.outputs = outputs
        self.calls: list[tuple[tuple[str, ...], str]] = []

    async def __call__(self, command: Sequence[str], cwd: str) -> str | None:
        self.calls.append((tuple(command), cwd))
        return self.outputs.get(" ".join(command))


class TestGitWorkspace:
    def test_should_join_status_counts_branch_and_pr(self) -> None:
        runner = FakeRun(
            {
                BRANCH: "feat/x\n",
                STATUS: " M a.py\0?? b.py\0",
                NUMSTAT: "4\t1\ta.py\0",
                PR_VIEW: json.dumps(PR),
            }
        )
        changes = asyncio.run(GitWorkspace(runner).changes("/srv/repo"))
        assert changes.repo is True
        assert changes.branch == "feat/x"
        assert changes.files == [
            ChangedFile(path="a.py", change=FileChange.MODIFIED, added=4, removed=1),
            ChangedFile(path="b.py", change=FileChange.UNTRACKED),
        ]
        assert changes.pr is not None
        assert changes.pr.number == 24
        assert {cwd for _, cwd in runner.calls} == {"/srv/repo"}

    def test_should_say_when_the_folder_is_not_a_repo(self) -> None:
        runner = FakeRun({})
        assert asyncio.run(GitWorkspace(runner).changes("/srv/plain")) == Changes(repo=False)
        assert len(runner.calls) == 2

    def test_should_show_changes_without_branch_counts_or_pr(self) -> None:
        runner = FakeRun({STATUS: " M a.py\0"})
        changes = asyncio.run(GitWorkspace(runner).changes("/srv/repo"))
        assert changes == Changes(
            repo=True, files=[ChangedFile(path="a.py", change=FileChange.MODIFIED)]
        )


class TestWorktree:
    def test_should_add_a_worktree_on_its_own_branch_at_the_repo_top(self) -> None:
        runner = FakeRun(
            {
                TOP: "/srv/repo\n",
                f"{GIT} worktree add -b cockpit/fix-1 /srv/repo/.claude/worktrees/fix-1": "",
            }
        )
        path = asyncio.run(GitWorkspace(runner).worktree("/srv/repo/api", "fix-1"))
        assert path == "/srv/repo/.claude/worktrees/fix-1"
        assert [cwd for _, cwd in runner.calls] == ["/srv/repo/api", "/srv/repo"]

    def test_should_refuse_a_folder_outside_git(self) -> None:
        with pytest.raises(NotARepoError, match="/srv/plain"):
            asyncio.run(GitWorkspace(FakeRun({})).worktree("/srv/plain", "fix-1"))

    def test_should_say_when_git_refuses_the_worktree(self) -> None:
        runner = FakeRun({TOP: "/srv/repo\n"})
        with pytest.raises(WorktreeUnavailableError, match="worktrees/fix-1"):
            asyncio.run(GitWorkspace(runner).worktree("/srv/repo", "fix-1"))

    def test_should_create_a_real_worktree(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        for command in (
            ["init", "-q"],
            [
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@t",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "x",
            ],
        ):
            subprocess.run([GIT, *command], cwd=repo, check=True)  # noqa: S603
        path = asyncio.run(GitWorkspace().worktree(str(repo), "fix-1"))
        assert Path(path, ".git").exists()
        branch = asyncio.run(run([GIT, "branch", "--show-current"], path))
        assert branch == "cockpit/fix-1\n"


class TestRun:
    def test_should_return_the_output_of_a_command_that_worked(self, tmp_path: Path) -> None:
        assert asyncio.run(run(["/bin/echo", "oi"], str(tmp_path))) == "oi\n"

    def test_should_return_nothing_when_the_command_fails(self, tmp_path: Path) -> None:
        assert asyncio.run(run(["/bin/false"], str(tmp_path))) is None

    def test_should_log_a_command_that_cannot_start(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            assert asyncio.run(run(["/no/such/tool"], str(tmp_path))) is None
        assert caplog.records[0].getMessage() == "could not start /no/such/tool"
        assert caplog.records[0].exc_info

    def test_should_run_in_the_given_folder(self, tmp_path: Path) -> None:
        assert asyncio.run(run(["/bin/pwd"], str(tmp_path))) == f"{tmp_path}\n"

    def test_should_silence_the_command_errors(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        assert (
            asyncio.run(run(["/bin/sh", "-c", "echo oops >&2; echo ok"], str(tmp_path))) == "ok\n"
        )
        assert capfd.readouterr().err == ""

    def test_should_survive_output_that_is_not_utf8(self, tmp_path: Path) -> None:
        assert asyncio.run(run(["/usr/bin/printf", "\\377"], str(tmp_path))) == "\ufffd"

    def test_should_stop_a_command_that_hangs(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setattr(git, "_TIMEOUT_SECONDS", 0.1)
        with caplog.at_level(logging.WARNING):
            assert asyncio.run(run(["/bin/sleep", "5"], str(tmp_path))) is None
        assert caplog.records[0].getMessage() == f"/bin/sleep timed out in {tmp_path}"
