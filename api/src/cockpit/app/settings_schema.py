import math
import re
from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, Field, model_validator

from cockpit.core.errors import InvalidSettingsError

_KEY = r"^[a-z][a-z0-9_]{0,39}$"
_CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_WEEKDAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
TEXT_LIMIT = 200
LONGTEXT_LIMIT = 4000
TAGS_LIMIT = 50
TAG_LIMIT = 100
LIST_LIMIT = 100


class FieldType(StrEnum):
    TEXT = "text"
    LONGTEXT = "longtext"
    NUMBER = "number"
    TOGGLE = "toggle"
    CHOICE = "choice"
    MULTI = "multi"
    TAGS = "tags"
    TIME_WINDOW = "time_window"
    WEEKDAYS = "weekdays"
    LIST = "list"


class Option(BaseModel):
    value: str
    label: str


class _BaseField(BaseModel):
    key: str = Field(pattern=_KEY)
    label: str = Field(min_length=1)
    type: FieldType
    help: str = ""
    optional: bool = False
    options: list[Option] = []
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _options_for_choices(self) -> Self:
        if self.type in (FieldType.CHOICE, FieldType.MULTI) and not self.options:
            raise ValueError("options are required")
        return self


class ItemField(_BaseField):
    @model_validator(mode="after")
    def _no_nested_list(self) -> Self:
        if self.type is FieldType.LIST:
            raise ValueError("list cannot be nested")
        return self


class SettingField(_BaseField):
    item: list[ItemField] = []

    @model_validator(mode="after")
    def _item_for_list(self) -> Self:
        if self.type is FieldType.LIST:
            if not self.item:
                raise ValueError("item is required")
            _unique(f.key for f in self.item)
        return self


class Section(BaseModel):
    key: str = Field(pattern=_KEY)
    title: str = Field(min_length=1)
    help: str = ""
    source: bool = False
    fields: list[SettingField]

    @model_validator(mode="after")
    def _unique_keys(self) -> Self:
        keys = [f.key for f in self.fields]
        _unique(keys)
        if self.source and "enabled" in keys:
            raise ValueError("enabled is reserved in a source section")
        return self


def _unique(keys: Any) -> None:  # noqa: ANN401
    seen = list(keys)
    if len(seen) != len(set(seen)):
        raise ValueError("duplicate key")


def unique_sections(sections: list[Section]) -> list[Section]:
    _unique(s.key for s in sections)
    return sections


def _strings(value: Any, allowed: set[str] | None = None) -> bool:  # noqa: ANN401
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return False
    return len(set(value)) == len(value) and (allowed is None or set(value) <= allowed)


def _number(field: _BaseField, value: Any) -> bool:  # noqa: ANN401
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return False
    return (field.min is None or value >= field.min) and (field.max is None or value <= field.max)


def _tags(_field: _BaseField, value: Any) -> bool:  # noqa: ANN401
    if not isinstance(value, list) or len(value) > TAGS_LIMIT:
        return False
    return all(isinstance(v, str) and len(v) <= TAG_LIMIT for v in value)


def _window(_field: _BaseField, value: Any) -> bool:  # noqa: ANN401
    if not isinstance(value, dict) or set(value) != {"start", "end"}:
        return False
    return all(isinstance(v, str) and _CLOCK.fullmatch(v) for v in value.values())


def _text(limit: int) -> Callable[[_BaseField, Any], bool]:
    return lambda _field, value: isinstance(value, str) and len(value) <= limit


def _choice(field: _BaseField, value: Any) -> bool:  # noqa: ANN401
    return isinstance(value, str) and value in {o.value for o in field.options}


def _multi(field: _BaseField, value: Any) -> bool:  # noqa: ANN401
    return _strings(value, {o.value for o in field.options})


_CHECKS: dict[FieldType, Callable[[_BaseField, Any], bool]] = {
    FieldType.TEXT: _text(TEXT_LIMIT),
    FieldType.LONGTEXT: _text(LONGTEXT_LIMIT),
    FieldType.NUMBER: _number,
    FieldType.TOGGLE: lambda _field, value: isinstance(value, bool),
    FieldType.CHOICE: _choice,
    FieldType.MULTI: _multi,
    FieldType.TAGS: _tags,
    FieldType.TIME_WINDOW: _window,
    FieldType.WEEKDAYS: lambda _field, value: _strings(value, _WEEKDAYS),
}


def _validate_list(field: SettingField, value: Any, path: str) -> None:  # noqa: ANN401
    if not isinstance(value, list) or len(value) > LIST_LIMIT:
        raise InvalidSettingsError(path)
    for index, entry in enumerate(value):
        _validate_object(field.item, entry, f"{path}.{index}")


def _validate_field(field: _BaseField, value: Any, path: str) -> None:  # noqa: ANN401
    if value is None and field.optional:
        return
    if isinstance(field, SettingField) and field.type is FieldType.LIST:
        _validate_list(field, value, path)
    elif value is None or not _CHECKS[field.type](field, value):
        raise InvalidSettingsError(path)


def _validate_object(fields: Sequence[_BaseField], obj: Any, path: str) -> None:  # noqa: ANN401
    if not isinstance(obj, dict):
        raise InvalidSettingsError(path)
    by_key = {f.key: f for f in fields}
    for key, value in obj.items():
        field = by_key.get(key)
        if field is None:
            raise InvalidSettingsError(f"{path}.{key}")
        _validate_field(field, value, f"{path}.{key}")


def _validate_section(section: Section, block: Any, path: str) -> None:  # noqa: ANN401
    if not isinstance(block, dict):
        raise InvalidSettingsError(path)
    if section.source and "enabled" in block:
        if not isinstance(block["enabled"], bool):
            raise InvalidSettingsError(f"{path}.enabled")
        block = {k: v for k, v in block.items() if k != "enabled"}
    _validate_object(section.fields, block, path)


def validate_values(sections: list[Section], values: dict[str, Any]) -> None:
    by_key = {s.key: s for s in sections}
    for key, block in values.items():
        section = by_key.get(key)
        if section is None:
            raise InvalidSettingsError(key)
        _validate_section(section, block, key)
