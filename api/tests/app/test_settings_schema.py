import pytest
from pydantic import ValidationError

from cockpit.app.settings_schema import Section, unique_sections


def field(key: str) -> dict[str, object]:
    return {"key": key, "label": key, "type": "text"}


def reason(error: ValidationError) -> str:
    return str(error.errors()[0]["ctx"]["error"])


class TestUniqueKeys:
    def test_should_name_a_repeated_field_key(self) -> None:
        with pytest.raises(ValidationError) as caught:
            Section.model_validate(
                {"key": "geral", "title": "Geral", "fields": [field("a"), field("a")]}
            )

        assert reason(caught.value) == "duplicate key"

    def test_should_name_a_repeated_item_key(self) -> None:
        lista = {"key": "itens", "label": "Itens", "type": "list", "item": [field("b"), field("b")]}

        with pytest.raises(ValidationError) as caught:
            Section.model_validate({"key": "geral", "title": "Geral", "fields": [lista]})

        assert reason(caught.value) == "duplicate key"

    def test_should_refuse_a_repeated_section_key(self) -> None:
        section = Section.model_validate({"key": "geral", "title": "Geral", "fields": [field("a")]})

        with pytest.raises(ValueError, match=r"^duplicate key$"):
            unique_sections([section, section])
