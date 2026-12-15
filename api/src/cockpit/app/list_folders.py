from pathlib import Path

from cockpit.core.errors import InvalidFolderError
from cockpit.core.models import FolderListing

_LIMIT = 500


class ListFolders:
    """Subfolders a new session can start in, never above the home folder."""

    def __init__(self, home: Path) -> None:
        self._home = home.resolve()

    def __call__(self, path: str | None = None) -> FolderListing:
        folder = Path(path).expanduser().resolve() if path else self._home
        if not folder.is_relative_to(self._home) or not folder.is_dir():
            raise InvalidFolderError(path)
        return FolderListing(
            path=str(folder),
            parent=None if folder == self._home else str(folder.parent),
            folders=_subfolders(folder),
        )


def _subfolders(folder: Path) -> list[str]:
    try:
        names = [e.name for e in folder.iterdir() if e.is_dir() and not e.name.startswith(".")]
    except PermissionError as error:
        raise InvalidFolderError(str(folder)) from error
    return sorted(names, key=str.casefold)[:_LIMIT]
