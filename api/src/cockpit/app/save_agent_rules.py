from pathlib import Path

from cockpit.app.agent_files import RULES_LIMIT, load_descriptor, write_atomic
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
        write_atomic(path, data)
