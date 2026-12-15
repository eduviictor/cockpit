from pathlib import Path

from cockpit.app.registry import SessionRegistry
from cockpit.core.errors import ArtifactNotFoundError

_LIMIT = 10 * 1024 * 1024


class ReadArtifact:
    """An HTML page the session wrote, only from inside the session's folder."""

    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    def __call__(self, session_id: str, path: str) -> bytes:
        folder = Path(self._registry.get(session_id).cwd).resolve()
        try:
            # resolve() follows symlinks, so a link inside the folder cannot point outside it.
            file = (folder / path).resolve()
            if (
                not file.is_relative_to(folder)
                or file.suffix.lower() != ".html"
                or not file.is_file()
                or file.stat().st_size > _LIMIT
            ):
                raise ArtifactNotFoundError(path)
            return file.read_bytes()
        # A null byte, a name too long or a file it may not read: none is a page to show.
        except (OSError, ValueError) as error:
            raise ArtifactNotFoundError(path) from error
