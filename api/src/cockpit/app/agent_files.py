import logging
import re
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field, ValidationError, field_validator

from cockpit.core.errors import AgentNotFoundError
from cockpit.core.models import Agent, AgentAlert, AgentDetail, AgentStatus

logger = logging.getLogger(__name__)

_ID = re.compile(r"[a-z0-9-]+")


class Descriptor(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    state: str = Field(min_length=1)
    rules: str | None = Field(default=None, min_length=1)
    interval_minutes: int = Field(default=15, ge=1)

    @property
    def rules_path(self) -> Path | None:
        return Path(self.rules).expanduser() if self.rules else None


class _Item(BaseModel):
    sent_at: AwareDatetime
    seen_at: AwareDatetime | None = None
    alerted_at: AwareDatetime | None = None
    author: str = ""
    place: str = ""
    link: str = ""
    summary: str = ""
    category: str = ""


class _State(BaseModel):
    last_run: AwareDatetime | None = None
    failing_since: AwareDatetime | None = None
    items: list[_Item] = []

    @field_validator("items", mode="before")
    @classmethod
    def _skip_invalid(cls, raw: Any) -> list[_Item]:  # noqa: ANN401
        if not isinstance(raw, dict):
            raise ValueError("items must be an object")
        valid = []
        for key, item in raw.items():
            try:
                valid.append(_Item.model_validate(item))
            except ValidationError:
                logger.warning("agent item %s ignored: invalid", key)
        return valid


def is_valid_id(agent_id: str) -> bool:
    return _ID.fullmatch(agent_id) is not None


def load_descriptor(folder: Path, agent_id: str) -> Descriptor:
    # Checked before any disk access: the id becomes part of a path.
    if not is_valid_id(agent_id):
        raise AgentNotFoundError
    try:
        return Descriptor.model_validate_json((folder / f"{agent_id}.json").read_bytes())
    except OSError as error:
        raise AgentNotFoundError from error
    except ValidationError as error:
        logger.warning("agent descriptor %s ignored: invalid", agent_id)
        raise AgentNotFoundError from error


def descriptor_ids(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.json") if is_valid_id(p.stem))


def _read_state(descriptor: Descriptor) -> _State | None:
    try:
        return _State.model_validate_json(Path(descriptor.state).expanduser().read_bytes())
    except (OSError, ValidationError):
        logger.warning("agent state %s unreadable", descriptor.state)
        return None


def _status(descriptor: Descriptor, state: _State | None, now: datetime) -> AgentStatus:
    if state is None or state.failing_since is not None:
        return AgentStatus.FAILING
    limit = timedelta(minutes=2 * descriptor.interval_minutes)
    if state.last_run is None or now - state.last_run > limit:
        return AgentStatus.STOPPED
    return AgentStatus.OK


def midnight(now: datetime, days_back: int = 0) -> datetime:
    day = now.date() - timedelta(days=days_back)
    return datetime.combine(day, time.min, tzinfo=now.tzinfo).astimezone()


def build_agent(folder: Path, agent_id: str, now: datetime, days: int = 1) -> AgentDetail:
    descriptor = load_descriptor(folder, agent_id)
    state = _read_state(descriptor)
    items = state.items if state else []
    today = midnight(now)
    since = midnight(now, days - 1)
    alerted = sorted(
        (i for i in items if i.alerted_at is not None and i.alerted_at >= since),
        key=lambda i: i.alerted_at or i.sent_at,
        reverse=True,
    )
    return AgentDetail(
        id=agent_id,
        name=descriptor.name,
        description=descriptor.description,
        status=_status(descriptor, state, now),
        last_run=state.last_run if state else None,
        failing_since=state.failing_since if state else None,
        interval_minutes=descriptor.interval_minutes,
        alerts_today=sum(1 for i in items if i.alerted_at and i.alerted_at >= today),
        seen_today=sum(1 for i in items if i.seen_at and i.seen_at >= today),
        alerts=[AgentAlert.model_validate(i, from_attributes=True) for i in alerted],
        rules=None,
    )


def to_agent(detail: AgentDetail) -> Agent:
    return Agent.model_validate(detail, from_attributes=True)
