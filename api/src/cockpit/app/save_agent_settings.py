import json
from pathlib import Path
from typing import Any

from cockpit.app.agent_files import SETTINGS_LIMIT, load_descriptor, write_atomic
from cockpit.app.settings_schema import validate_values
from cockpit.core.errors import InvalidSettingsError, SettingsNotSupportedError


class SaveAgentSettings:
    """Writes only the settings file the agent declared, after checking it against its schema."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def __call__(self, agent_id: str, values: dict[str, Any]) -> None:
        descriptor = load_descriptor(self._folder, agent_id)
        path = descriptor.settings_path
        if path is None:
            raise SettingsNotSupportedError
        validate_values(descriptor.settings_sections, values)
        data = json.dumps(values, ensure_ascii=False, indent=2).encode()
        if len(data) > SETTINGS_LIMIT:
            raise InvalidSettingsError("values")
        write_atomic(path, data)
