import contextlib
import os
import tempfile
from pathlib import Path

from cockpit.app.agent_files import load_descriptor
from cockpit.core.errors import RulesNotSupportedError, RulesTooLargeError

_LIMIT = 20 * 1024


class SaveAgentRules:
    """Writes only the rules file the agent declared, never anything else."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def __call__(self, agent_id: str, text: str) -> None:
        path = load_descriptor(self._folder, agent_id).rules_path
        if path is None:
            raise RulesNotSupportedError
        data = text.encode()
        if len(data) > _LIMIT:
            raise RulesTooLargeError
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(data)
            Path(tmp).replace(path)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(tmp).unlink()
            raise
