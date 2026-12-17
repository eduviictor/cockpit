import re
import shutil
import uuid
from pathlib import Path

from cockpit.core.models import AttachedFile

# Control characters and separators: a name must not reach outside its folder.
_UNSAFE = re.compile(r"[\x00-\x1f\x7f/\\]")
# Under the 255 bytes a file name may take on disk: accents and emoji take several each.
_NAME_BYTES = 200
_EXTENSION_BYTES = 16


def safe_name(name: str) -> str:
    cleaned = _UNSAFE.sub("_", name).strip()
    if cleaned in ("", ".", ".."):
        return "anexo"
    if len(cleaned.encode()) <= _NAME_BYTES:
        return cleaned
    extension = Path(cleaned).suffix
    stem = cleaned.removesuffix(extension)
    if len(extension.encode()) > _EXTENSION_BYTES:
        stem, extension = cleaned, ""
    room = _NAME_BYTES - len(extension.encode())
    return stem.encode()[:room].decode(errors="ignore") + extension


# shortcut: only deleting a session clears its attachments (archiving keeps them); add a cleanup if
# the folder grows.
class FolderAttachments:
    def __init__(self, root: Path) -> None:
        self._root = root
        # Claude is told to read this folder when it starts: it must exist by then.
        root.mkdir(mode=0o700, parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def save(self, session_id: str, name: str, content: bytes) -> AttachedFile:
        # A folder per file: two attachments may share a name and both must stay.
        folder = self._root / session_id / uuid.uuid4().hex[:8]
        folder.mkdir(mode=0o700, parents=True)
        path = folder / safe_name(name)
        path.write_bytes(content)
        return AttachedFile(name=path.name, path=str(path))

    def delete(self, session_id: str) -> None:
        folder = self._root / session_id
        # An id is never a path, but a bad one must not reach outside the root.
        # "" and "." collapse to the root itself; ".." is the one name that stays a child.
        if folder.parent != self._root or session_id == "..":
            raise ValueError(f"not a session id: {session_id!r}")
        if folder.is_dir():
            shutil.rmtree(folder)
