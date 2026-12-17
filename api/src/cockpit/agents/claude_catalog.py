import logging
import os
import platform
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from claude_agent_sdk import SDKSessionInfo, delete_session, list_sessions
from pydantic import BaseModel

from cockpit.agents.claude_sdk import ACCOUNTS, CONFIG_DIRS, DEFAULT_ACCOUNT, account_env
from cockpit.core.models import Account, Origin, Session, SessionStatus

logger = logging.getLogger(__name__)

_MAX_AGE = timedelta(days=14)
_PER_ACCOUNT = 30
_TITLE_LIMIT = 60
_RESUME_FLAGS = ("--resume", "-r", "--session-id")
_ON_MACOS = platform.system() == "Darwin"

type Run = Callable[[list[str]], str]


class TerminalProcess(BaseModel):
    account: Account
    cwd: str
    session_id: str | None = None


def _real(path: str) -> str:
    return os.path.realpath(path)


def _account_of(config_dir: str | None) -> Account:
    for account, folder in CONFIG_DIRS.items():
        if config_dir and _real(config_dir) == _real(str(Path(folder).expanduser())):
            return account
    return DEFAULT_ACCOUNT


def _session_arg(args: list[str]) -> str | None:
    for index, arg in enumerate(args):
        flag, _, value = arg.partition("=")
        if flag not in _RESUME_FLAGS:
            continue
        if value:
            return value
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _read_process(entry: Path, own_pid: int) -> TerminalProcess | None:
    stat = (entry / "stat").read_text()
    comm = stat[stat.index("(") + 1 : stat.rindex(")")]
    ppid = int(stat[stat.rindex(")") + 2 :].split()[1])
    if comm != "claude" or ppid == own_pid:
        return None
    args = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")
    if "--chrome-native-host" in args:
        return None
    env = dict(
        line.split("=", 1)
        for line in (entry / "environ").read_bytes().decode(errors="replace").split("\0")
        if "=" in line
    )
    return TerminalProcess(
        account=_account_of(env.get("CLAUDE_CONFIG_DIR")),
        cwd=_real(str((entry / "cwd").readlink())),
        session_id=_session_arg(args[1:]),
    )


def running_terminals(proc: Path, own_pid: int) -> list[TerminalProcess]:
    """`claude` processes the cockpit did not start (Linux /proc)."""
    found: list[TerminalProcess] = []
    for entry in sorted(proc.glob("[0-9]*")):
        try:
            process = _read_process(entry, own_pid)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue  # the process ended or belongs to someone else
        if process is not None:
            found.append(process)
    return found


def _stdout(args: list[str]) -> str:
    # lsof exits 1 when one of the processes is gone; the others are still printed.
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout  # noqa: S603  # nosec B603


def running_terminals_macos(own_pid: int, run: Run = _stdout) -> list[TerminalProcess]:
    """`claude` processes the cockpit did not start, read with ps and lsof (macOS has no /proc)."""
    pids = _claude_pids(run(["/bin/ps", "-axo", "pid=,ppid=,comm="]), own_pid)
    if not pids:
        return []
    joined = ",".join(pids)
    # -E appends the environment to the arguments, space separated like them.
    commands = _by_pid(run(["/bin/ps", "-E", "-ww", "-o", "pid=,command=", "-p", joined]))
    cwds = _lsof_cwds(run(["/usr/sbin/lsof", "-a", "-d", "cwd", "-p", joined, "-Fn"]))
    found = (_macos_process(commands.get(pid, "").split(), cwds.get(pid)) for pid in pids)
    return [process for process in found if process is not None]


def _claude_pids(table: str, own_pid: int) -> list[str]:
    pids = []
    for line in table.splitlines():
        fields = line.split(None, 2)
        if (
            len(fields) == 3
            and Path(fields[2].strip()).name == "claude"
            and int(fields[1]) != own_pid
        ):
            pids.append(fields[0])
    return pids


def _by_pid(output: str) -> dict[str, str]:
    return dict(parts for line in output.splitlines() if len(parts := line.split(None, 1)) == 2)


def _macos_process(words: list[str], cwd: str | None) -> TerminalProcess | None:
    if not words or cwd is None or "--chrome-native-host" in words:
        return None  # the process ended, or it is Chrome's bridge
    # Flags like --resume=x land here too; only CLAUDE_CONFIG_DIR is read.
    env = dict(word.split("=", 1) for word in words[1:] if "=" in word)
    return TerminalProcess(
        account=_account_of(env.get("CLAUDE_CONFIG_DIR")),
        cwd=_real(cwd),
        session_id=_session_arg(words[1:]),
    )


def _lsof_cwds(output: str) -> dict[str, str]:
    cwds: dict[str, str] = {}
    pid = ""
    for line in output.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n") and pid:
            cwds[pid] = line[1:]
    return cwds


def _folder(account: Account, cwd: str) -> tuple[Account, str]:
    return account, _real(cwd)


def live_ids(processes: Iterable[TerminalProcess], sessions: Iterable[Session]) -> set[str]:
    """Ids still open in a terminal: named by --resume, else the newest ones of that folder."""
    processes, sessions = list(processes), list(sessions)
    named = {p.session_id for p in processes if p.session_id}
    unnamed = Counter(_folder(p.account, p.cwd) for p in processes if not p.session_id)
    rest = [s for s in sessions if s.id not in named]
    return {s.id for s in sessions if s.id in named} | _newest_per_folder(rest, unnamed)


def _newest_per_folder(sessions: list[Session], slots: Counter[tuple[Account, str]]) -> set[str]:
    picked: set[str] = set()
    for session in sorted(sessions, key=lambda s: s.updated_at, reverse=True):
        key = _folder(session.account, session.cwd)
        if slots[key] > 0:
            slots[key] -= 1
            picked.add(session.id)
    return picked


def _when(millis: int | None) -> datetime | None:
    return datetime.fromtimestamp(millis / 1000, UTC) if millis else None


def to_session(info: SDKSessionInfo, account: Account) -> Session | None:
    if not info.cwd or not Path(info.cwd).is_dir():
        return None
    updated = _when(info.last_modified) or datetime.now(UTC)
    title = info.custom_title or info.summary or info.first_prompt or Path(info.cwd).name
    return Session(
        id=info.session_id,
        title=title.strip()[:_TITLE_LIMIT] or Path(info.cwd).name,
        cwd=info.cwd,
        account=account,
        status=SessionStatus.PAUSED,
        claude_session_id=info.session_id,
        created_at=_when(info.created_at) or updated,
        updated_at=updated,
        origin=Origin.TERMINAL,
    )


class ClaudeTerminalCatalog:
    def __init__(
        self, now: Callable[[], datetime], proc: Path = Path("/proc"), own_pid: int | None = None
    ) -> None:
        self._now = now
        self._proc = proc
        self._own_pid = os.getpid() if own_pid is None else own_pid

    def _recent(self, account: Account) -> list[Session]:
        with account_env(account):
            infos = list_sessions()
        oldest = self._now() - _MAX_AGE
        sessions = [s for info in infos if (s := to_session(info, account)) is not None]
        recent = [s for s in sessions if s.updated_at >= oldest]
        return sorted(recent, key=lambda s: s.updated_at, reverse=True)[:_PER_ACCOUNT]

    def _terminals(self) -> list[TerminalProcess]:
        if _ON_MACOS and not self._proc.is_dir():
            return running_terminals_macos(self._own_pid)
        return running_terminals(self._proc, self._own_pid)

    def forget(self, session: Session) -> None:
        if session.claude_session_id is None:
            return
        with account_env(session.account):
            try:
                delete_session(session.claude_session_id)
            except FileNotFoundError:
                logger.info("history of %s was already gone", session.id)

    def scan(self) -> list[Session]:
        sessions = [s for account in ACCOUNTS for s in self._recent(account)]
        live = live_ids(self._terminals(), sessions)
        for session in sessions:
            session.live_in_terminal = session.id in live
        return sessions
