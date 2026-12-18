import contextlib
import logging
import os
import re
import stat
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    Field,
    ValidationError,
    field_validator,
)

from cockpit.app.settings_schema import Section, unique_sections
from cockpit.core.errors import AgentNotFoundError
from cockpit.core.models import Agent, AgentAlert, AgentDetail, AgentStatus

logger = logging.getLogger(__name__)

_ID = re.compile(r"[a-z0-9-]+")
RULES_LIMIT = 20 * 1024
SETTINGS_LIMIT = 64 * 1024
_STATE_LIMIT = 10 * 1024 * 1024


def _absolute(raw: str) -> str:
    # expanduser raises RuntimeError for an unknown ~user.
    if "\0" in raw:
        raise ValueError("invalid path")
    try:
        path = Path(raw).expanduser()
    except RuntimeError as error:
        raise ValueError("invalid path") from error
    if not path.is_absolute():
        raise ValueError("path must be absolute or start with ~")
    return str(path)


class Descriptor(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    state: str = Field(min_length=1)
    rules: str | None = Field(default=None, min_length=1)
    rules_hint: str = ""
    interval_minutes: int = Field(default=15, ge=1)
    settings: str | None = Field(default=None, min_length=1)
    settings_sections: Annotated[list[Section], AfterValidator(unique_sections)] = []

    @field_validator("state", "rules", "settings")
    @classmethod
    def _absolute_path(cls, raw: str | None) -> str | None:
        return None if raw is None else _absolute(raw)

    @property
    def rules_path(self) -> Path | None:
        return Path(self.rules) if self.rules else None

    @property
    def settings_path(self) -> Path | None:
        return Path(self.settings) if self.settings else None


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
    path = Path(descriptor.state)
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > _STATE_LIMIT:
            raise ValueError("not a regular file or too large")
        return _State.model_validate_json(path.read_bytes())
    except (OSError, ValueError) as error:
        logger.warning("agent state %s unreadable: %s", descriptor.state, error)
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
    return datetime.combine(day, time.min).astimezone()


def build_agent(folder: Path, agent_id: str, now: datetime, days: int = 1) -> AgentDetail:
    descriptor = load_descriptor(folder, agent_id)
    found = _read_state(descriptor)
    state = found or _State()
    today = midnight(now)
    return AgentDetail(
        id=agent_id,
        name=descriptor.name,
        description=descriptor.description,
        status=_status(descriptor, found, now),
        last_run=state.last_run,
        failing_since=state.failing_since,
        interval_minutes=descriptor.interval_minutes,
        alerts_today=len(_alerted_since(state.items, today)),
        seen_today=sum(1 for i in state.items if i.seen_at and i.seen_at >= today),
        alerts=[
            AgentAlert.model_validate(i, from_attributes=True)
            for i in _alerted_since(state.items, midnight(now, days - 1))
        ],
        rules=None,
        has_settings=descriptor.settings is not None,
        rules_hint=descriptor.rules_hint,
    )


def _alerted_since(items: list[_Item], start: datetime) -> list[_Item]:
    alerted = [i for i in items if i.alerted_at is not None and i.alerted_at >= start]
    return sorted(alerted, key=lambda i: i.alerted_at or i.sent_at, reverse=True)


def to_agent(detail: AgentDetail) -> Agent:
    return Agent.model_validate(detail, from_attributes=True)


def write_atomic(path: Path, data: bytes) -> None:
    # A symlinked file keeps its link: the target is the one rewritten.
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
