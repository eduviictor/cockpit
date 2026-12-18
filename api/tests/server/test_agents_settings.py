import json
import logging
import os
import stat
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeAgent, InMemoryStore
from fastapi.testclient import TestClient

from cockpit.app.registry import SessionRegistry
from cockpit.server.app import create_app

LOCAL = "http://127.0.0.1:8787"
DAYS = [{"value": d, "label": d} for d in ("mon", "tue")]
OPTIONS = [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]
SECTIONS: list[dict[str, Any]] = [
    {
        "key": "common",
        "title": "Common",
        "help": "All sources.",
        "fields": [
            {"key": "days", "label": "Days", "type": "weekdays"},
            {"key": "hours", "label": "Hours", "type": "time_window", "optional": True},
            {"key": "volume", "label": "Volume", "type": "number", "min": 0, "max": 10},
            {"key": "loud", "label": "Loud", "type": "toggle"},
            {"key": "mode", "label": "Mode", "type": "choice", "options": OPTIONS},
        ],
    },
    {
        "key": "mail",
        "title": "E-mail",
        "source": True,
        "fields": [
            {"key": "watch", "label": "Watch", "type": "multi", "options": OPTIONS},
            {"key": "name", "label": "Name", "type": "text"},
            {
                "key": "folders",
                "label": "Folders",
                "type": "list",
                "item": [
                    {"key": "folder", "label": "Folder", "type": "text"},
                    {"key": "senders", "label": "Senders", "type": "tags", "optional": True},
                    {"key": "rule", "label": "Rule", "type": "longtext"},
                ],
            },
        ],
    },
]
GOOD: dict[str, Any] = {
    "common": {
        "days": ["mon", "tue"],
        "hours": {"start": "08:00", "end": "19:00"},
        "volume": 3.5,
        "loud": False,
        "mode": "a",
    },
    "mail": {
        "enabled": True,
        "watch": ["a", "b"],
        "name": "x",
        "folders": [{"folder": "inbox", "senders": None, "rule": "warn on bills"}],
    },
}


class Folder:
    def __init__(self, root: Path) -> None:
        self.descriptors = root / "descriptors"
        self.settings = root / "nested" / "settings.json"

    def declare(self, **fields: object) -> None:
        self.descriptors.mkdir(parents=True, exist_ok=True)
        body = {
            "name": "Vigia",
            "state": "/nowhere/state.json",
            "settings": str(self.settings),
            "settings_sections": SECTIONS,
            **fields,
        }
        body = {k: v for k, v in body.items() if v is not None}
        (self.descriptors / "vigia.json").write_text(json.dumps(body))


@pytest.fixture
def folder(tmp_path: Path) -> Folder:
    return Folder(tmp_path)


@pytest.fixture
def sut(folder: Folder, tmp_path: Path) -> TestClient:
    folder.declare()
    registry = SessionRegistry(
        FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC)
    )
    app = create_app(registry, home=tmp_path, agents_dir=folder.descriptors)
    return TestClient(app, base_url=LOCAL)


def _post(sut: TestClient, values: dict[str, Any]) -> Any:  # noqa: ANN401
    return sut.post("/api/agents/vigia/settings", json={"values": values})


def _with(path: list[Any], value: object) -> dict[str, Any]:
    values = deepcopy(GOOD)
    node = values
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return values


class TestGetAgentSettings:
    def test_should_return_schema_and_empty_values_while_the_file_does_not_exist(
        self, sut: TestClient
    ) -> None:
        body = sut.get("/api/agents/vigia/settings").json()

        assert [s["key"] for s in body["sections"]] == ["common", "mail"]
        assert body["sections"][1]["source"] is True
        assert body["sections"][0]["fields"][2]["max"] == 10
        assert (body["values"], body["unreadable"]) == ({}, False)

    def test_should_return_saved_values_on_the_next_get(
        self, sut: TestClient, folder: Folder
    ) -> None:
        response = _post(sut, GOOD)

        assert response.status_code == 204
        assert json.loads(folder.settings.read_text()) == GOOD
        assert sut.get("/api/agents/vigia/settings").json()["values"] == GOOD

    def test_should_refuse_an_agent_without_settings(self, sut: TestClient, folder: Folder) -> None:
        folder.declare(settings=None, settings_sections=None)

        get = sut.get("/api/agents/vigia/settings")
        post = _post(sut, {})

        assert (get.status_code, get.json()) == (409, {"error": "settings_not_supported"})
        assert post.status_code == 409
        assert sut.get("/api/agents/vigia").json()["has_settings"] is False
        assert sut.get("/api/agents").json()[0]["has_settings"] is False

    def test_should_flag_has_settings_on_the_list_and_the_detail(self, sut: TestClient) -> None:
        assert sut.get("/api/agents/vigia").json()["has_settings"] is True
        assert sut.get("/api/agents").json()[0]["has_settings"] is True

    def test_should_return_404_for_an_unknown_agent(self, sut: TestClient) -> None:
        assert sut.get("/api/agents/nope/settings").status_code == 404

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            ("{broken", "Expecting"),
            ("[1]", "not a JSON object"),
            (" " * (64 * 1024 + 1), "larger than the settings limit"),
        ],
    )
    def test_should_flag_unreadable_with_the_reason_in_the_log(
        self,
        sut: TestClient,
        folder: Folder,
        caplog: pytest.LogCaptureFixture,
        content: str,
        reason: str,
    ) -> None:
        folder.settings.parent.mkdir()
        folder.settings.write_text(content)

        with caplog.at_level(logging.WARNING):
            body = sut.get("/api/agents/vigia/settings").json()

        assert (body["values"], body["unreadable"]) == ({}, True)
        assert "agent vigia settings unreadable: " in caplog.text
        assert reason in caplog.text

    def test_should_read_a_file_of_exactly_the_limit(self, sut: TestClient, folder: Folder) -> None:
        folder.settings.parent.mkdir()
        head = '{"common": {}}'
        folder.settings.write_text(head + " " * (64 * 1024 - len(head)))

        body = sut.get("/api/agents/vigia/settings").json()

        assert (body["values"], body["unreadable"]) == ({"common": {}}, False)

    def test_should_flag_unreadable_when_the_path_is_not_a_regular_file(
        self, sut: TestClient, folder: Folder, caplog: pytest.LogCaptureFixture
    ) -> None:
        folder.settings.mkdir(parents=True)

        with caplog.at_level(logging.WARNING):
            body = sut.get("/api/agents/vigia/settings").json()

        assert body["unreadable"] is True
        assert "not a regular file" in caplog.text

    def test_should_ignore_only_the_agent_with_an_invalid_schema(
        self, sut: TestClient, folder: Folder
    ) -> None:
        bad = [{"key": "k", "title": "K", "fields": [{"key": "f", "label": "F", "type": "choice"}]}]
        (folder.descriptors / "ok.json").write_text(json.dumps({"name": "Ok", "state": "/x"}))
        folder.declare(settings_sections=bad)

        ids = [a["id"] for a in sut.get("/api/agents").json()]

        assert ids == ["ok"]


class TestInvalidSchema:
    @pytest.mark.parametrize(
        "section",
        [
            {"key": "Bad", "title": "T", "fields": []},
            {"key": "k" * 41, "title": "T", "fields": []},
            {"key": "k", "title": "", "fields": []},
            {"key": "k", "title": "T", "fields": [{"key": "f", "label": "", "type": "text"}]},
            {"key": "k", "title": "T", "fields": [{"key": "f", "label": "F", "type": "nope"}]},
            {"key": "k", "title": "T", "fields": [{"key": "f", "label": "F", "type": "multi"}]},
            {"key": "k", "title": "T", "fields": [{"key": "f", "label": "F", "type": "list"}]},
            {
                "key": "k",
                "title": "T",
                "fields": [
                    {"key": "f", "label": "F", "type": "text"},
                    {"key": "f", "label": "G", "type": "text"},
                ],
            },
            {
                "key": "k",
                "title": "T",
                "source": True,
                "fields": [{"key": "enabled", "label": "F", "type": "toggle"}],
            },
            {
                "key": "k",
                "title": "T",
                "fields": [
                    {
                        "key": "f",
                        "label": "F",
                        "type": "list",
                        "item": [
                            {
                                "key": "g",
                                "label": "G",
                                "type": "list",
                                "item": [{"key": "h", "label": "H", "type": "text"}],
                            }
                        ],
                    }
                ],
            },
            {
                "key": "k",
                "title": "T",
                "fields": [
                    {
                        "key": "f",
                        "label": "F",
                        "type": "list",
                        "item": [
                            {"key": "g", "label": "G", "type": "text"},
                            {"key": "g", "label": "H", "type": "text"},
                        ],
                    }
                ],
            },
        ],
    )
    def test_should_ignore_the_descriptor(
        self,
        sut: TestClient,
        folder: Folder,
        caplog: pytest.LogCaptureFixture,
        section: dict[str, Any],
    ) -> None:
        folder.declare(settings_sections=[section])

        with caplog.at_level(logging.WARNING):
            response = sut.get("/api/agents/vigia/settings")

        assert response.status_code == 404
        assert "agent descriptor vigia ignored" in caplog.text

    def test_should_ignore_a_descriptor_with_duplicate_section_keys(
        self, sut: TestClient, folder: Folder
    ) -> None:
        folder.declare(settings_sections=[SECTIONS[0], SECTIONS[0]])

        assert sut.get("/api/agents/vigia/settings").status_code == 404

    def test_should_accept_key_of_exactly_forty_characters(
        self, sut: TestClient, folder: Folder
    ) -> None:
        folder.declare(settings_sections=[{"key": "k" * 40, "title": "T", "fields": []}])

        assert sut.get("/api/agents/vigia/settings").status_code == 200

    @pytest.mark.parametrize("path", ["~", "relative/settings.json"])
    def test_should_ignore_a_non_absolute_settings_path(
        self, sut: TestClient, folder: Folder, path: str
    ) -> None:
        folder.declare(settings=path)

        expected = 200 if path == "~" else 404
        assert sut.get("/api/agents/vigia/settings").status_code == expected

    def test_should_expand_the_home_in_the_settings_path(
        self, sut: TestClient, folder: Folder, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        folder.declare(settings="~/s.json")

        assert _post(sut, {}).status_code == 204
        assert (tmp_path / "s.json").exists()


class TestSaveAgentSettings:
    @pytest.mark.parametrize(
        ("path", "value", "field"),
        [
            (["common", "days"], ["mon", "mon"], "common.days"),
            (["common", "days"], ["xyz"], "common.days"),
            (["common", "days"], "mon", "common.days"),
            (["common", "days"], [["mon"]], "common.days"),
            (["common", "days"], None, "common.days"),
            (["common", "hours"], {"start": "24:00", "end": "19:00"}, "common.hours"),
            (["common", "hours"], {"start": "08:60", "end": "19:00"}, "common.hours"),
            (["common", "hours"], {"start": "8:00", "end": "19:00"}, "common.hours"),
            (["common", "hours"], {"start": "08:00"}, "common.hours"),
            (["common", "hours"], {"start": "08:00", "end": "19:00", "x": "1"}, "common.hours"),
            (["common", "hours"], {"start": 8, "end": 9}, "common.hours"),
            (["common", "hours"], "08:00", "common.hours"),
            (["common", "volume"], "3", "common.volume"),
            (["common", "volume"], True, "common.volume"),
            (["common", "volume"], -0.1, "common.volume"),
            (["common", "volume"], 10.1, "common.volume"),
            (["common", "volume"], None, "common.volume"),
            (["common", "loud"], "yes", "common.loud"),
            (["common", "loud"], 1, "common.loud"),
            (["common", "mode"], "c", "common.mode"),
            (["common", "mode"], ["a"], "common.mode"),
            (["common", "mode"], 1, "common.mode"),
            (["common", "unknown"], 1, "common.unknown"),
            (["mail", "watch"], ["a", "a"], "mail.watch"),
            (["mail", "watch"], ["c"], "mail.watch"),
            (["mail", "watch"], "a", "mail.watch"),
            (["mail", "name"], "x" * 201, "mail.name"),
            (["mail", "name"], 1, "mail.name"),
            (["mail", "enabled"], "yes", "mail.enabled"),
            (["mail", "enabled"], None, "mail.enabled"),
            (["mail", "folders"], "x", "mail.folders"),
            (["mail", "folders"], None, "mail.folders"),
            (["mail", "folders"], [{"folder": "i"}] * 101, "mail.folders"),
            (["mail", "folders"], ["x"], "mail.folders.0"),
            (["mail", "folders"], [{"folder": "i", "other": 1}], "mail.folders.0.other"),
            (["mail", "folders", 0, "rule"], "x" * 4001, "mail.folders.0.rule"),
            (["mail", "folders", 0, "rule"], None, "mail.folders.0.rule"),
            (["mail", "folders", 0, "senders"], "a", "mail.folders.0.senders"),
            (["mail", "folders", 0, "senders"], [1], "mail.folders.0.senders"),
            (["mail", "folders", 0, "senders"], ["x" * 101], "mail.folders.0.senders"),
            (["mail", "folders", 0, "senders"], ["x"] * 51, "mail.folders.0.senders"),
            (["common"], [], "common"),
            (["common"], {"mode": "z"}, "common.mode"),
            (["ghost"], {}, "ghost"),
        ],
    )
    def test_should_refuse_an_invalid_value_naming_the_field_and_write_nothing(
        self, sut: TestClient, folder: Folder, path: list[Any], value: object, field: str
    ) -> None:
        response = _post(sut, _with(path, value))

        assert (response.status_code, response.json()) == (
            400,
            {"error": "invalid_settings", "field": field},
        )
        assert not folder.settings.exists()

    def test_should_refuse_enabled_outside_a_source_block(self, sut: TestClient) -> None:
        response = _post(sut, {"common": {"enabled": True}})

        assert response.json()["field"] == "common.enabled"

    def test_should_refuse_a_body_without_values(self, sut: TestClient) -> None:
        assert sut.post("/api/agents/vigia/settings", json={}).status_code == 422

    @pytest.mark.parametrize(
        ("path", "value"),
        [
            (["common", "hours"], None),
            (["common", "hours"], {"start": "23:59", "end": "00:00"}),
            (["common", "days"], []),
            (["common", "volume"], 0),
            (["common", "volume"], 10),
            (["common", "volume"], 10.0),
            (["mail", "name"], "x" * 200),
            (["mail", "folders", 0, "rule"], "x" * 4000),
            (["mail", "folders", 0, "senders"], ["x" * 100] * 50),
            (["mail", "folders"], [{"folder": "i"}] * 100),
            (["mail", "folders"], []),
            (["mail", "enabled"], False),
        ],
    )
    def test_should_accept_values_at_the_exact_limits(
        self, sut: TestClient, path: list[Any], value: object
    ) -> None:
        assert _post(sut, _with(path, value)).status_code == 204

    def test_should_accept_an_empty_object(self, sut: TestClient, folder: Folder) -> None:
        assert _post(sut, {}).status_code == 204
        assert json.loads(folder.settings.read_text()) == {}

    def test_should_keep_non_ascii_text_readable_in_the_file(
        self, sut: TestClient, folder: Folder
    ) -> None:
        _post(sut, _with(["mail", "name"], "ação"))

        assert "ação" in folder.settings.read_text(encoding="utf-8")

    def test_should_refuse_values_above_64_kb_and_write_nothing(
        self, sut: TestClient, folder: Folder
    ) -> None:
        folder.settings.parent.mkdir()
        folder.settings.write_text("before")
        folders = [{"folder": "i", "rule": "x" * 4000}] * 17

        response = _post(sut, _with(["mail", "folders"], folders))

        assert (response.status_code, response.json()["error"]) == (400, "invalid_settings")
        assert folder.settings.read_text() == "before"

    def test_should_follow_a_symlink_and_keep_the_link(
        self, sut: TestClient, folder: Folder, tmp_path: Path
    ) -> None:
        target = tmp_path / "real.json"
        target.write_text("{}")
        folder.settings.parent.mkdir()
        folder.settings.symlink_to(target)

        _post(sut, GOOD)

        assert folder.settings.is_symlink()
        assert json.loads(target.read_text()) == GOOD

    def test_should_keep_the_file_mode_and_create_new_files_private(
        self, sut: TestClient, folder: Folder
    ) -> None:
        _post(sut, {})
        created = stat.S_IMODE(folder.settings.stat().st_mode)
        folder.settings.chmod(0o640)

        _post(sut, GOOD)

        assert created == 0o600
        assert stat.S_IMODE(folder.settings.stat().st_mode) == 0o640

    def test_should_leave_no_temporary_file_after_saving(
        self, sut: TestClient, folder: Folder
    ) -> None:
        _post(sut, GOOD)

        assert [p.name for p in folder.settings.parent.iterdir()] == ["settings.json"]

    def test_should_clean_the_temporary_file_when_the_write_fails(
        self, sut: TestClient, folder: Folder, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*_args: object, **_kwargs: object) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(os, "fdopen", boom)
        client = TestClient(sut.app, base_url=LOCAL, raise_server_exceptions=False)

        response = client.post("/api/agents/vigia/settings", json={"values": GOOD})

        assert response.status_code == 500
        assert [p.name for p in folder.settings.parent.iterdir()] == []
