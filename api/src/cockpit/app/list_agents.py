from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from cockpit.app.agent_files import build_agent, descriptor_ids, to_agent
from cockpit.core.errors import AgentNotFoundError
from cockpit.core.models import Agent


class ListAgents:
    """The agents that left a valid descriptor in the folder, by name."""

    def __init__(self, folder: Path, now: Callable[[], datetime]) -> None:
        self._folder = folder
        self._now = now

    def __call__(self) -> list[Agent]:
        found = []
        for agent_id in descriptor_ids(self._folder):
            try:
                found.append(to_agent(build_agent(self._folder, agent_id, self._now())))
            except AgentNotFoundError:
                continue
        return sorted(found, key=lambda a: a.name)
