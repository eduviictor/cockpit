import contextlib
import os
import stat
import tempfile
from pathlib import Path

from cockpit.app.agent_files import RULES_LIMIT, load_descriptor
from cockpit.core.errors import InvalidRulesError, RulesNotSupportedError, RulesTooLargeError


class SaveAgentRules:
    """Writes only the rules file the agent declared, never anything else."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def __call__(self, agent_id: str, text: str) -> None:
        path = load_descriptor(self._folder, agent_id).rules_path
        if path is None:
            raise RulesNotSupportedError
        try:
            data = text.encode()
        except UnicodeEncodeError as error:
            raise InvalidRulesError from error
        if len(data) > RULES_LIMIT:
            raise RulesTooLargeError
        # A symlinked rules file keeps its link: the target is the one rewritten.
        path = path.resolve()
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(data)
            Path(tmp).chmod(mode)
            Path(tmp).replace(path)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(tmp).unlink()
            raise
