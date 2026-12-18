import json
import logging
import stat
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from cockpit.app.agent_files import SETTINGS_LIMIT, load_descriptor
from cockpit.app.settings_schema import Section
from cockpit.core.errors import SettingsNotSupportedError

logger = logging.getLogger(__name__)


class AgentSettings(BaseModel):
    sections: list[Section]
    values: dict[str, Any]
    unreadable: bool = False


def _read_values(path: Path) -> dict[str, Any]:
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("not a regular file")
    with path.open("rb") as file:
        data = file.read(SETTINGS_LIMIT + 1)
    if len(data) > SETTINGS_LIMIT:
        raise ValueError("larger than the settings limit")
    values = json.loads(data)
    if not isinstance(values, dict):
        raise ValueError("not a JSON object")
    return values


class GetAgentSettings:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def __call__(self, agent_id: str) -> AgentSettings:
        descriptor = load_descriptor(self._folder, agent_id)
        path = descriptor.settings_path
        if path is None:
            raise SettingsNotSupportedError
        sections = descriptor.settings_sections
        try:
            return AgentSettings(sections=sections, values=_read_values(path))
        except FileNotFoundError:
            return AgentSettings(sections=sections, values={})
        except (OSError, ValueError) as error:
            logger.warning("agent %s settings unreadable: %s", agent_id, error)
            return AgentSettings(sections=sections, values={}, unreadable=True)
