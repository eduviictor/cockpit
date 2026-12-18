from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from cockpit.app.agent_files import build_agent, load_descriptor
from cockpit.core.models import AgentDetail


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
            detail.rules = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            detail.rules = ""
        return detail
