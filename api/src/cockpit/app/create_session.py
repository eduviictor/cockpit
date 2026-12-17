import re
import unicodedata
import uuid
from collections.abc import Sequence
from pathlib import Path

from cockpit.app.registry import SessionRegistry
from cockpit.core.errors import InvalidFolderError, NotARepoError
from cockpit.core.models import Account, Image, Session, SessionStatus, Upload
from cockpit.core.ports import Workspace

_TITLE_LIMIT = 60
_SLUG_LIMIT = 40


def slug(text: str) -> str:
    """A branch-safe name: "Corrige o Webhook!" -> "corrige-o-webhook"."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:_SLUG_LIMIT].strip("-")


class CreateSession:
    def __init__(self, registry: SessionRegistry, workspace: Workspace | None = None) -> None:
        self._registry = registry
        self._workspace = workspace

    async def __call__(
        self,
        cwd: str,
        account: Account,
        prompt: str,
        title: str | None = None,
        isolated: bool = False,
        images: Sequence[Image] = (),
        files: Sequence[Upload] = (),
        request_id: str | None = None,
    ) -> Session:
        if request_id is not None and (created := self._registry.created_for(request_id)):
            return created
        folder = Path(cwd).expanduser()
        if not folder.is_dir():
            raise InvalidFolderError(cwd)
        session_id = uuid.uuid4().hex[:12]
        name = (title or prompt).strip()[:_TITLE_LIMIT] or folder.name
        resolved = str(folder.resolve())
        if isolated:
            # Never removed by the cockpit: the branch may hold work nobody merged yet.
            resolved = await self._isolate(resolved, f"{slug(name) or 'sessao'}-{session_id[:6]}")
        now = self._registry.now()
        session = Session(
            id=session_id,
            title=name,
            cwd=resolved,
            account=account,
            status=SessionStatus.RUNNING,
            created_at=now,
            updated_at=now,
        )
        # shortcut: a repeat that lands while the first one builds its worktree still makes a second
        # session (the start registers it synchronously, so only isolated ones have that window).
        return await self._registry.start(session, prompt, images, files, request_id)

    async def _isolate(self, cwd: str, name: str) -> str:
        if self._workspace is None:
            raise NotARepoError(cwd)
        return await self._workspace.worktree(cwd, name)
