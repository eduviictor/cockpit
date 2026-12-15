import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence

from cockpit.core.errors import NotARepoError, WorktreeUnavailableError
from cockpit.core.models import ChangedFile, Changes, Checks, FileChange, PullRequest

logger = logging.getLogger(__name__)

GIT = "/usr/bin/git"
GH = "/usr/bin/gh"
_TIMEOUT_SECONDS = 15
_CODES = {"?": FileChange.UNTRACKED, "A": FileChange.ADDED, "D": FileChange.DELETED}
_FAILED = {"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
_PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}

# Runs a command in a folder; returns its stdout, or None when it failed.
type Run = Callable[[Sequence[str], str], Awaitable[str | None]]


async def run(command: Sequence[str], cwd: str) -> str | None:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        logger.warning("could not start %s", command[0], exc_info=True)
        return None
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), _TIMEOUT_SECONDS)
    except TimeoutError:
        process.kill()
        logger.warning("%s timed out in %s", command[0], cwd)
        return None
    return stdout.decode(errors="replace") if process.returncode == 0 else None


def parse_status(porcelain: str) -> list[tuple[str, FileChange]]:
    """`git status --porcelain=v1 -z`: "XY path", and a rename carries its old path next."""
    entries = porcelain.split("\0")
    files = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if "R" in code:
            files.append((path, FileChange.RENAMED))
            index += 1
            continue
        change = next((_CODES[c] for c in code if c in _CODES), FileChange.MODIFIED)
        files.append((path, change))
    return files


def parse_numstat(numstat: str) -> dict[str, tuple[int | None, int | None]]:
    """`git diff --numstat -z --no-renames HEAD`: "added\tremoved\tpath", "-" for binary."""
    counts: dict[str, tuple[int | None, int | None]] = {}
    for entry in numstat.split("\0"):
        parts = entry.split("\t", 2)
        if len(parts) != 3:
            continue
        added, removed, path = parts
        counts[path] = (_count(added), _count(removed))
    return counts


def _count(raw: str) -> int | None:
    return int(raw) if raw.isdigit() else None


def parse_pr(raw: str) -> PullRequest | None:
    try:
        data = json.loads(raw)
        return PullRequest(
            number=data["number"],
            url=data["url"],
            state=data["state"],
            checks=_checks(data.get("statusCheckRollup") or []),
        )
    except (ValueError, KeyError, TypeError):
        return None


def _checks(rollup: list[dict[str, object]]) -> Checks | None:
    results = {str(c.get("conclusion") or c.get("state") or "PENDING") for c in rollup}
    if not results:
        return None
    if results & _FAILED:
        return Checks.FAIL
    return Checks.OK if results <= _PASSED else Checks.PENDING


class GitWorkspace:
    def __init__(self, runner: Run = run) -> None:
        self._run = runner

    async def changes(self, cwd: str) -> Changes:
        branch = await self._run([GIT, "rev-parse", "--abbrev-ref", "HEAD"], cwd)
        status = await self._run([GIT, "status", "--porcelain=v1", "-z"], cwd)
        if status is None:
            return Changes(repo=False)
        numstat = await self._run([GIT, "diff", "--numstat", "-z", "--no-renames", "HEAD"], cwd)
        counts = parse_numstat(numstat or "")
        files = [
            ChangedFile(
                path=path,
                change=change,
                added=counts.get(path, (None, None))[0],
                removed=counts.get(path, (None, None))[1],
            )
            for path, change in parse_status(status)
        ]
        pr = await self._run(
            [GH, "pr", "view", "--json", "number,url,state,statusCheckRollup"], cwd
        )
        return Changes(
            repo=True,
            branch=branch.strip() if branch else None,
            files=files,
            pr=parse_pr(pr) if pr else None,
        )

    async def worktree(self, cwd: str, name: str) -> str:
        top = await self._run([GIT, "rev-parse", "--show-toplevel"], cwd)
        if top is None:
            raise NotARepoError(cwd)
        repo = top.strip()
        path = f"{repo}/.claude/worktrees/{name}"
        added = await self._run([GIT, "worktree", "add", "-b", f"cockpit/{name}", path], repo)
        if added is None:
            raise WorktreeUnavailableError(path)
        return path
