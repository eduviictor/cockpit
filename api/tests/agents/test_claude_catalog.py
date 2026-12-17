import dataclasses
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import SDKSessionInfo
from fakes import NOW

from cockpit.agents import claude_catalog
from cockpit.agents.claude_catalog import (
    ClaudeTerminalCatalog,
    TerminalProcess,
    _account_of,
    _session_arg,
    live_ids,
    running_terminals,
    running_terminals_macos,
    to_session,
)
from cockpit.agents.claude_sdk import account_env
from cockpit.core.models import Account, Origin, Session, SessionStatus

MS = int(NOW.timestamp() * 1000)


def session(sid: str, cwd: str, minutes: int, account: Account = Account.WORK) -> Session:
    at = NOW - timedelta(minutes=minutes)
    return Session(
        id=sid,
        title=sid,
        cwd=cwd,
        account=account,
        status=SessionStatus.PAUSED,
        created_at=at,
        updated_at=at,
    )


def info(sid: str, cwd: str | None, minutes: int = 0, **over: str) -> SDKSessionInfo:
    return SDKSessionInfo(
        session_id=sid,
        summary=over.get("summary", ""),
        last_modified=MS - minutes * 60_000,
        custom_title=over.get("custom_title"),
        first_prompt=over.get("first_prompt"),
        cwd=cwd,
        created_at=MS - 3_600_000,
    )


def fake_process(
    proc: Path,
    pid: int,
    cwd: Path,
    *,
    comm: str = "claude",
    ppid: int = 1,
    args: tuple[str, ...] = ("claude",),
    config_dir: str | None = None,
) -> None:
    entry = proc / str(pid)
    entry.mkdir()
    (entry / "stat").write_text(f"{pid} ({comm}) S {ppid} 1 1 0")
    (entry / "cmdline").write_bytes("\0".join(args).encode() + b"\0")
    env = ["HOME=/home/x", *([f"CLAUDE_CONFIG_DIR={config_dir}"] if config_dir else [])]
    (entry / "environ").write_bytes("\0".join(env).encode())
    (entry / "cwd").symlink_to(cwd)


class TestSessionArg:
    @pytest.mark.parametrize(
        ("args", "expected"),
        [
            ([], None),
            (["--resume"], None),
            (["--resume", "abc"], "abc"),
            (["--model", "x", "--resume", "abc"], "abc"),
            (["--verbose", "-r", "ghi", "tail"], "ghi"),
        ],
    )
    def test_should_find_the_session_flag(self, args: list[str], expected: str | None) -> None:
        assert _session_arg(args) == expected


class TestAccountOf:
    def test_should_map_config_dirs(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))

        assert _account_of(str(tmp_path / ".claude-work")) is Account.WORK
        assert _account_of(str(tmp_path / "other")) is Account.PERSONAL
        assert _account_of(None) is Account.PERSONAL

    def test_should_give_the_cli_folder_to_the_default_account(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(claude_catalog, "DEFAULT_ACCOUNT", Account.WORK)

        assert _account_of(None) == Account.WORK


class TestLiveIds:
    def test_should_mark_newest_sessions_per_folder_by_process_count(self) -> None:
        sessions = [
            session("old", "/a", 30),
            session("new", "/a", 1),
            session("mid", "/a", 10),
            session("other", "/b", 1),
        ]
        processes = [TerminalProcess(account=Account.WORK, cwd="/a")] * 2

        assert live_ids(processes, sessions) == {"new", "mid"}

    def test_should_mark_named_session_and_not_count_it_for_its_folder(self) -> None:
        sessions = [session("named", "/a", 30), session("new", "/a", 1)]
        processes = [TerminalProcess(account=Account.WORK, cwd="/a", session_id="named")]

        assert live_ids(processes, sessions) == {"named"}

    def test_should_separate_accounts(self) -> None:
        sessions = [session("w", "/a", 1), session("p", "/a", 1, Account.PERSONAL)]
        processes = [TerminalProcess(account=Account.PERSONAL, cwd="/a")]

        assert live_ids(processes, sessions) == {"p"}

    def test_should_be_empty_without_processes(self) -> None:
        assert live_ids([], [session("a", "/a", 1)]) == set()


class TestRunningTerminals:
    def test_should_read_terminal_processes(self, tmp_path: Path) -> None:
        proc, work = tmp_path / "proc", tmp_path / "w"
        proc.mkdir()
        work.mkdir()
        fake_process(proc, 10, work)
        fake_process(proc, 11, work, args=("claude", "--resume", "abc"))
        fake_process(proc, 12, work, args=("claude", "--resume=def"))
        fake_process(proc, 13, work, args=("claude", "-r", "ghi"))
        fake_process(proc, 14, work, args=("claude", "--session-id", "jkl"))
        fake_process(proc, 15, work, args=("claude", "--resume"))

        found = running_terminals(proc, own_pid=999)

        assert sorted((p.session_id or "") for p in found) == ["", "", "abc", "def", "ghi", "jkl"]
        assert {p.cwd for p in found} == {str(work.resolve())}

    def test_should_survive_odd_bytes_and_vanished_entries(self, tmp_path: Path) -> None:
        proc = tmp_path / "proc"
        proc.mkdir()
        (proc / "1").mkdir()
        fake_process(proc, 2, tmp_path)
        (proc / "2" / "cmdline").write_bytes(b"claude\0--resume\0ab\xffc\0")
        (proc / "2" / "environ").write_bytes(b"OPTS=a=b\0BAD=\xff\0")

        found = running_terminals(proc, own_pid=999)

        assert [p.session_id for p in found] == ["ab\ufffdc"]

    def test_should_skip_own_children_other_programs_and_chrome_host(self, tmp_path: Path) -> None:
        proc = tmp_path / "proc"
        proc.mkdir()
        fake_process(proc, 20, tmp_path, ppid=999)
        fake_process(proc, 21, tmp_path, comm="node")
        fake_process(proc, 22, tmp_path, args=("claude", "--chrome-native-host"))
        (proc / "self").mkdir()
        (proc / "23").mkdir()

        assert running_terminals(proc, own_pid=999) == []

    def test_should_read_account_from_config_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / ".claude-work").mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        fake_process(proc, 30, tmp_path, config_dir=str(tmp_path / ".claude-work"))
        fake_process(proc, 31, tmp_path, config_dir=str(tmp_path / ".claude"))
        fake_process(proc, 32, tmp_path)

        accounts = sorted(p.account for p in running_terminals(proc, own_pid=999))

        assert accounts == [Account.PERSONAL, Account.PERSONAL, Account.WORK]


class FakePs:
    """Answers ps and lsof the way macOS prints them."""

    def __init__(self, table: str, commands: str = "", cwds: str = "") -> None:
        self.answers = {"-axo": table, "-E": commands, "-a": cwds}
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        return self.answers[args[1]]


class TestRunningTerminalsMacos:
    def test_should_read_terminal_processes(self, tmp_path: Path) -> None:
        ps = FakePs(
            "    1     0 /sbin/launchd\n 1824  1479 claude\n 1900  1479 /opt/homebrew/bin/claude\n",
            f"1824 claude --resume abc FOO=1\n1900 claude --session-id def HOME={tmp_path}\n",
            f"p1824\nfcwd\nn{tmp_path}\np1900\nfcwd\nn{tmp_path}\n",
        )

        found = running_terminals_macos(own_pid=999, run=ps)

        assert [(p.session_id, p.cwd) for p in found] == [
            ("abc", str(tmp_path.resolve())),
            ("def", str(tmp_path.resolve())),
        ]
        assert ps.calls == [
            ["/bin/ps", "-axo", "pid=,ppid=,comm="],
            ["/bin/ps", "-E", "-ww", "-o", "pid=,command=", "-p", "1824,1900"],
            ["/usr/sbin/lsof", "-a", "-d", "cwd", "-p", "1824,1900", "-Fn"],
        ]

    def test_should_read_account_from_config_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        home = tmp_path / "a=b"
        monkeypatch.setenv("HOME", str(home))
        (home / ".claude-work").mkdir(parents=True)
        ps = FakePs(
            " 30 1 claude\n 31 1 claude\n",
            f"30 claude CLAUDE_CONFIG_DIR={home / '.claude-work'} OPTS=x=y\n31 claude\n",
            f"p30\nn{tmp_path}\np31\nn{tmp_path}\n",
        )

        accounts = [p.account for p in running_terminals_macos(own_pid=999, run=ps)]

        assert accounts == [Account.WORK, Account.PERSONAL]

    def test_should_skip_own_children_vanished_and_chrome_host(self, tmp_path: Path) -> None:
        ps = FakePs(
            " 20 999 claude\n 21 1 node\n 22 1 claude\n 23 1 claude\n 24 1 claude\n 25 1 claude\n",
            "20 claude\n21 node\n22 claude --chrome-native-host\n23 claude\n25 claude\n",
            f"p20\nn{tmp_path}\np21\nn{tmp_path}\np22\nn{tmp_path}\np24\nn{tmp_path}\np25\nfcwd\n",
        )

        assert running_terminals_macos(own_pid=999, run=ps) == []

    def test_should_find_claude_under_a_path_with_spaces(self, tmp_path: Path) -> None:
        ps = FakePs(" 40 1 /Applications/My Tools/claude\n", "40 claude\n", f"p40\nn{tmp_path}\n")

        assert [p.cwd for p in running_terminals_macos(own_pid=999, run=ps)] == [
            str(tmp_path.resolve())
        ]

    def test_should_not_look_further_without_claude(self) -> None:
        ps = FakePs(" 1 0 /sbin/launchd\n")

        assert running_terminals_macos(own_pid=999, run=ps) == []
        assert len(ps.calls) == 1


class TestToSession:
    def test_should_build_paused_terminal_session(self, tmp_path: Path) -> None:
        got = to_session(info("c1", str(tmp_path), custom_title="  Título  "), Account.WORK)

        assert got == Session(
            id="c1",
            title="Título",
            cwd=str(tmp_path),
            account=Account.WORK,
            status=SessionStatus.PAUSED,
            claude_session_id="c1",
            created_at=NOW - timedelta(hours=1),
            updated_at=NOW,
            origin=Origin.TERMINAL,
        )

    @pytest.mark.parametrize(
        ("over", "expected"),
        [
            ({"summary": "Resumo", "first_prompt": "Primeira"}, "Resumo"),
            ({"first_prompt": "Primeira"}, "Primeira"),
            ({}, "pasta"),
            ({"summary": "   "}, "pasta"),
            ({"summary": "x" * 80}, "x" * 60),
        ],
    )
    def test_should_pick_title(self, tmp_path: Path, over: dict[str, Any], expected: str) -> None:
        folder = tmp_path / "pasta"
        folder.mkdir()

        got = to_session(dataclasses.replace(info("c1", str(folder)), **over), Account.WORK)

        assert got is not None
        assert got.title == expected

    def test_should_fall_back_to_update_time_without_creation(self, tmp_path: Path) -> None:
        got = to_session(
            dataclasses.replace(info("c1", str(tmp_path)), created_at=None), Account.WORK
        )

        assert got is not None
        assert got.created_at == NOW

    @pytest.mark.parametrize("cwd", [None, "", "/nao/existe"])
    def test_should_skip_missing_folder(self, cwd: str | None) -> None:
        assert to_session(info("c1", cwd), Account.WORK) is None


class TestClaudeTerminalCatalog:
    def test_should_scan_both_accounts_recent_first_with_live_flag(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[str | None] = []

        def fake_list() -> list[SDKSessionInfo]:
            config = os.environ.get("CLAUDE_CONFIG_DIR")
            seen.append(config)
            if config:
                return [
                    info("w-old", str(tmp_path), 60 * 24 * 14 + 1),
                    info("w-edge", str(tmp_path), 60 * 24 * 14),
                    info("w1", str(tmp_path), 5),
                ]
            return [info("p1", str(tmp_path), 1), info("p2", str(tmp_path), 3)]

        monkeypatch.setattr(claude_catalog, "list_sessions", fake_list)
        proc = tmp_path / "proc"
        proc.mkdir()
        fake_process(proc, 40, tmp_path)
        fake_process(proc, 41, tmp_path, ppid=999)
        sut = ClaudeTerminalCatalog(lambda: NOW, proc=proc, own_pid=999)

        got = sut.scan()

        assert [s.id for s in got] == ["w1", "w-edge", "p1", "p2"]
        assert [s.live_in_terminal for s in got] == [False, False, True, False]
        assert seen[0] is not None
        assert seen[0].endswith(".claude-work")
        assert seen[1] is None

    def test_should_cap_sessions_per_account(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        many = [info(f"s{i}", str(tmp_path), i) for i in range(40)]
        monkeypatch.setattr(claude_catalog, "list_sessions", lambda: many)
        sut = ClaudeTerminalCatalog(lambda: NOW, proc=tmp_path, own_pid=999)

        got = sut.scan()

        assert len(got) == 60
        assert [s.id for s in got[:3]] == ["s0", "s1", "s2"]

    def test_should_default_to_real_proc_and_own_pid(self) -> None:
        sut = ClaudeTerminalCatalog(lambda: datetime.now(UTC))

        assert sut._proc == Path("/proc")
        assert sut._own_pid == os.getpid()

    def test_should_scan_only_the_accounts_of_this_machine(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(claude_catalog, "ACCOUNTS", [Account.WORK])
        monkeypatch.setattr(claude_catalog, "list_sessions", lambda: [info("s1", str(tmp_path), 1)])
        sut = ClaudeTerminalCatalog(lambda: NOW, proc=tmp_path, own_pid=999)

        assert [(s.id, s.account) for s in sut.scan()] == [("s1", Account.WORK)]

    def test_should_ask_ps_on_macos_without_its_own_children(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[int] = []

        def fake_ps(own_pid: int) -> list[TerminalProcess]:
            asked.append(own_pid)
            return []

        monkeypatch.setattr(claude_catalog, "_ON_MACOS", True)
        monkeypatch.setattr(claude_catalog, "running_terminals_macos", fake_ps)
        monkeypatch.setattr(claude_catalog, "list_sessions", lambda: [])
        sut = ClaudeTerminalCatalog(lambda: NOW, proc=tmp_path / "no-proc", own_pid=999)

        sut.scan()

        assert asked == [999]


def stored(account: Account, claude: str | None) -> Session:
    return Session(
        id="s1",
        title="s1",
        cwd="/srv/project",
        account=account,
        status=SessionStatus.PAUSED,
        claude_session_id=claude,
        created_at=NOW,
        updated_at=NOW,
    )


class TestForget:
    @pytest.fixture
    def deleted(self, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
        calls: list[tuple[str, str | None]] = []

        def fake_delete(session_id: str, directory: str | None = None) -> None:
            calls.append((session_id, os.environ.get("CLAUDE_CONFIG_DIR")))
            if session_id == "gone":
                raise FileNotFoundError(session_id)

        monkeypatch.setattr(claude_catalog, "delete_session", fake_delete)
        return calls

    @pytest.fixture
    def sut(self) -> ClaudeTerminalCatalog:
        return ClaudeTerminalCatalog(lambda: NOW)

    def test_should_delete_the_history_in_the_session_account(
        self, sut: ClaudeTerminalCatalog, deleted: list[tuple[str, str | None]]
    ) -> None:
        sut.forget(stored(Account.WORK, "c1"))
        with account_env(Account.WORK):
            work = os.environ.get("CLAUDE_CONFIG_DIR")
        assert deleted == [("c1", work)]

    def test_should_take_a_history_already_gone(
        self,
        sut: ClaudeTerminalCatalog,
        deleted: list[tuple[str, str | None]],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO, logger=claude_catalog.__name__):
            sut.forget(stored(Account.WORK, "gone"))
        assert [d[0] for d in deleted] == ["gone"]
        assert caplog.messages == ["history of s1 was already gone"]

    def test_should_skip_a_session_that_never_ran(
        self, sut: ClaudeTerminalCatalog, deleted: list[tuple[str, str | None]]
    ) -> None:
        sut.forget(stored(Account.WORK, None))
        assert deleted == []
