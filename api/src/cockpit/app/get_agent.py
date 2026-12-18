import logging
import stat
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from cockpit.app.agent_files import RULES_LIMIT, build_agent, load_descriptor
from cockpit.core.models import AgentDetail

logger = logging.getLogger(__name__)


def _read_rules(path: Path) -> str:
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("not a regular file")
    with path.open("rb") as file:
        data = file.read(RULES_LIMIT + 1)
    if len(data) > RULES_LIMIT:
        raise ValueError("larger than the rules limit")
    return data.decode("utf-8")


class GetAgent:
    def __init__(self, folder: Path, now: Callable[[], datetime]) -> None:
        self._folder = folder
        self._now = now

    def __call__(self, agent_id: str, days: int) -> AgentDetail:
        detail = build_agent(self._folder, agent_id, self._now(), days)
        path = load_descriptor(self._folder, agent_id).rules_path
        if path is None:
            return detail
        try:
            detail.rules = _read_rules(path)
        except FileNotFoundError:
            detail.rules = ""
        except (OSError, ValueError) as error:
            logger.warning("agent %s rules unreadable: %s", agent_id, error)
            detail.rules = ""
            detail.rules_unreadable = True
        return detail
