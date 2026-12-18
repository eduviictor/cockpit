import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import uvicorn
from fakes import FakeAgent, InMemoryStore
from fastapi.testclient import TestClient

from cockpit.app.agent_files import midnight
from cockpit.app.registry import SessionRegistry
from cockpit.server import main as main_module
from cockpit.server.app import create_app
from cockpit.server.main import agents_dir_from_env

LOCAL = "http://127.0.0.1:8787"


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def _item(**fields: str) -> dict[str, str]:
    return {"sent_at": _iso(datetime.now().astimezone()), "summary": "x", **fields}


class AgentFolder:
    def __init__(self, root: Path) -> None:
        self.descriptors = root / "descriptors"
        self.state = root / "state.json"
        self.rules = root / "nested" / "rules.md"

    def declare(self, agent_id: str = "edith", **fields: object) -> None:
        self.descriptors.mkdir(parents=True, exist_ok=True)
        body = {"name": "Edith", "state": str(self.state), "rules": str(self.rules), **fields}
        body = {k: v for k, v in body.items() if v is not None}
        (self.descriptors / f"{agent_id}.json").write_text(json.dumps(body))

    def write_state(self, **fields: object) -> None:
        self.state.write_text(json.dumps(fields))


@pytest.fixture
def folder(tmp_path: Path) -> AgentFolder:
    return AgentFolder(tmp_path)


@pytest.fixture
def sut(folder: AgentFolder, tmp_path: Path) -> TestClient:
    registry = SessionRegistry(
        FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC)
    )
    app = create_app(registry, home=tmp_path, agents_dir=folder.descriptors)
    return TestClient(app, base_url=LOCAL)


def _now() -> datetime:
    return datetime.now().astimezone()


def _midnight() -> datetime:
    return _now().replace(hour=0, minute=0, second=0, microsecond=0)


class TestListAgents:
    def test_should_list_nothing_without_the_folder(self, sut: TestClient) -> None:
        assert sut.get("/api/agents").json() == []

    def test_should_list_agents_by_name(self, sut: TestClient, folder: AgentFolder) -> None:
        folder.declare("b", name="Zed")
        folder.declare("a", name="Ana")
        folder.write_state(last_run=_iso(_now()), items={})

        names = [a["name"] for a in sut.get("/api/agents").json()]

        assert names == ["Ana", "Zed"]

    def test_should_skip_an_invalid_descriptor_and_keep_the_rest(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare("good")
        (folder.descriptors / "bad.json").write_text("{not json")
        (folder.descriptors / "nameless.json").write_text('{"state": "/x"}')

        assert [a["id"] for a in sut.get("/api/agents").json()] == ["good"]

    def test_should_apply_descriptor_defaults(self, sut: TestClient, folder: AgentFolder) -> None:
        folder.declare(rules=None)
        folder.write_state(last_run=_iso(_now()), items={})

        agent = sut.get("/api/agents").json()[0]

        assert (agent["description"], agent["interval_minutes"]) == ("", 15)


class TestStatus:
    def _status(self, sut: TestClient) -> str:
        return str(sut.get("/api/agents").json()[0]["status"])

    def test_should_be_ok_with_a_recent_run(self, sut: TestClient, folder: AgentFolder) -> None:
        folder.declare(interval_minutes=10)
        folder.write_state(last_run=_iso(_now() - timedelta(minutes=19)), items={})

        assert self._status(sut) == "ok"

    def test_should_be_stopped_after_twice_the_interval(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare(interval_minutes=10)
        folder.write_state(last_run=_iso(_now() - timedelta(minutes=21)), items={})

        assert self._status(sut) == "stopped"

    def test_should_be_stopped_without_last_run(self, sut: TestClient, folder: AgentFolder) -> None:
        folder.declare()
        folder.write_state(items={})

        assert self._status(sut) == "stopped"

    def test_should_be_failing_when_failing_since_is_set(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        since = _iso(_now() - timedelta(hours=1))
        folder.write_state(last_run=_iso(_now()), failing_since=since, items={})

        agent = sut.get("/api/agents").json()[0]

        assert agent["status"] == "failing"
        assert agent["failing_since"] is not None

    @pytest.mark.parametrize("content", [None, "{broken", '{"last_run": "not a date"}'])
    def test_should_be_failing_when_the_state_is_unreadable(
        self, sut: TestClient, folder: AgentFolder, content: str | None
    ) -> None:
        folder.declare()
        if content is not None:
            folder.state.write_text(content)

        assert self._status(sut) == "failing"


class TestCounts:
    def test_should_count_only_items_since_local_midnight(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        today = _iso(_now())
        yesterday = _iso(_midnight() - timedelta(minutes=1))
        folder.write_state(
            last_run=today,
            items={
                "1": _item(alerted_at=today, seen_at=today),
                "2": _item(alerted_at=yesterday, seen_at=yesterday),
                "3": _item(seen_at=today),
                "bad": {"summary": "no sent_at"},
            },
        )

        agent = sut.get("/api/agents").json()[0]

        assert (agent["alerts_today"], agent["seen_today"]) == (1, 2)


class TestGetAgent:
    @pytest.fixture
    def seeded(self, folder: AgentFolder) -> None:
        folder.declare()
        base = _midnight()
        folder.write_state(
            last_run=_iso(_now()),
            items={
                "new": _item(alerted_at=_iso(base + timedelta(minutes=2)), summary="new"),
                "old": _item(alerted_at=_iso(base + timedelta(minutes=1)), summary="old"),
                "week": _item(alerted_at=_iso(base - timedelta(days=6)), summary="week"),
                "ancient": _item(
                    alerted_at=_iso(base - timedelta(days=7, minutes=-1) - timedelta(minutes=2)),
                    summary="ancient",
                ),
            },
        )

    def _summaries(self, sut: TestClient, query: str = "") -> list[str]:
        return [a["summary"] for a in sut.get(f"/api/agents/edith{query}").json()["alerts"]]

    @pytest.mark.usefixtures("seeded")
    def test_should_return_today_alerts_newest_first_by_default(self, sut: TestClient) -> None:
        assert self._summaries(sut) == ["new", "old"]

    @pytest.mark.usefixtures("seeded")
    def test_should_return_seven_days_since_midnight_six_days_ago(self, sut: TestClient) -> None:
        assert self._summaries(sut, "?days=7") == ["new", "old", "week"]

    @pytest.mark.usefixtures("seeded")
    def test_should_reject_days_other_than_one_or_seven(self, sut: TestClient) -> None:
        assert sut.get("/api/agents/edith?days=3").status_code == 422

    def test_should_answer_agent_not_found_for_an_unknown_id(self, sut: TestClient) -> None:
        response = sut.get("/api/agents/ghost")

        assert (response.status_code, response.json()) == (404, {"error": "agent_not_found"})

    def test_should_return_null_rules_for_an_agent_without_rules(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare(rules=None)
        folder.write_state(last_run=_iso(_now()), items={})

        assert sut.get("/api/agents/edith").json()["rules"] is None

    def test_should_return_empty_rules_while_the_file_does_not_exist(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()

        assert sut.get("/api/agents/edith").json()["rules"] == ""


class TestSaveRules:
    def test_should_write_the_declared_file_and_return_it_on_the_next_get(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()

        response = sut.post("/api/agents/edith/rules", json={"text": "ignore bots\nação"})

        assert response.status_code == 204
        assert folder.rules.read_text(encoding="utf-8") == "ignore bots\nação"
        assert sut.get("/api/agents/edith").json()["rules"] == "ignore bots\nação"
        assert [p.name for p in folder.rules.parent.iterdir()] == ["rules.md"]

    def test_should_refuse_an_id_outside_the_pattern_without_touching_the_disk(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        (folder.descriptors.parent / "evil.json").write_text(
            json.dumps(
                {"name": "E", "state": "/x", "rules": str(folder.descriptors.parent / "pwn")}
            )
        )

        response = sut.post("/api/agents/evil.x/rules", json={"text": "x"})
        upper = sut.post("/api/agents/Edith/rules", json={"text": "x"})

        assert (response.status_code, response.json()) == (404, {"error": "agent_not_found"})
        assert (upper.status_code, upper.json()) == (404, {"error": "agent_not_found"})
        assert not (folder.descriptors.parent / "pwn").exists()

    def test_should_refuse_text_above_20_kb_in_utf8_bytes(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        folder.rules.parent.mkdir()
        folder.rules.write_text("before")

        too_big = sut.post("/api/agents/edith/rules", json={"text": "ç" * (10 * 1024 + 1)})
        limit = sut.post("/api/agents/edith/rules", json={"text": "a" * 20 * 1024})

        assert (too_big.status_code, too_big.json()) == (400, {"error": "rules_too_large"})
        assert limit.status_code == 204

    def test_should_keep_the_file_untouched_when_the_text_is_too_large(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        folder.rules.parent.mkdir()
        folder.rules.write_text("before")

        sut.post("/api/agents/edith/rules", json={"text": "a" * (20 * 1024 + 1)})

        assert folder.rules.read_text() == "before"

    def test_should_refuse_an_agent_without_rules(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare(rules=None)

        response = sut.post("/api/agents/edith/rules", json={"text": "x"})

        assert (response.status_code, response.json()) == (409, {"error": "rules_not_supported"})


class TestAgentsDirFromEnv:
    def test_should_use_the_env_folder_with_home_expanded(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("COCKPIT_AGENTS_DIR", "~/lab")

        assert agents_dir_from_env() == tmp_path / "lab"

    def test_should_fall_back_to_the_default_folder_when_unset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("COCKPIT_AGENTS_DIR", raising=False)

        assert agents_dir_from_env() is None


class TestDescriptorPaths:
    @pytest.mark.parametrize(
        "bad",
        ["relative/state.json", "~nouser_x/a", "/tmp/with\x00nul"],  # noqa: S108
    )
    @pytest.mark.parametrize("field", ["state", "rules"])
    def test_should_skip_an_agent_with_an_unusable_path_and_list_the_others(
        self, sut: TestClient, folder: AgentFolder, field: str, bad: str
    ) -> None:
        folder.declare("good")
        folder.declare("broken", **{field: bad})

        response = sut.get("/api/agents")

        assert response.status_code == 200
        assert [a["id"] for a in response.json()] == ["good"]

    def test_should_expand_the_home_in_declared_paths(
        self, sut: TestClient, folder: AgentFolder, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HOME", str(folder.state.parent))
        folder.declare(state="~/state.json", rules="~/rules.md")
        folder.write_state(last_run=_iso(_now()), items={})

        assert sut.get("/api/agents").json()[0]["status"] == "ok"


class TestRulesHint:
    def test_should_return_the_hint_with_the_agent(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare(rules_hint="One line per channel.")

        assert sut.get("/api/agents/edith").json()["rules_hint"] == "One line per channel."

    def test_should_default_the_hint_to_empty(self, sut: TestClient, folder: AgentFolder) -> None:
        folder.declare()

        assert sut.get("/api/agents/edith").json()["rules_hint"] == ""


class TestSaveRulesFile:
    def test_should_keep_the_symlink_and_write_the_target(
        self, sut: TestClient, folder: AgentFolder, tmp_path: Path
    ) -> None:
        target = tmp_path / "real.md"
        target.write_text("old")
        folder.rules.parent.mkdir()
        folder.rules.symlink_to(target)
        folder.declare()

        sut.post("/api/agents/edith/rules", json={"text": "new"})

        assert folder.rules.is_symlink()
        assert target.read_text() == "new"

    def test_should_keep_the_mode_of_an_existing_file(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.rules.parent.mkdir()
        folder.rules.write_text("old")
        folder.rules.chmod(0o640)
        folder.declare()

        sut.post("/api/agents/edith/rules", json={"text": "new"})

        assert folder.rules.stat().st_mode & 0o777 == 0o640

    def test_should_create_a_new_file_private_to_the_user(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()

        sut.post("/api/agents/edith/rules", json={"text": "new"})

        assert folder.rules.stat().st_mode & 0o777 == 0o600

    def test_should_refuse_text_that_cannot_be_encoded(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()

        response = sut.post(
            "/api/agents/edith/rules",
            content=b'{"text": "bad \\ud800"}',
            headers={"content-type": "application/json"},
        )

        assert (response.status_code, response.json()) == (400, {"error": "invalid_rules"})
        assert not folder.rules.exists()


class TestUnreadableRules:
    @pytest.fixture
    def declared(self, folder: AgentFolder) -> AgentFolder:
        folder.declare()
        folder.rules.parent.mkdir()
        return folder

    def _get(self, sut: TestClient) -> dict[str, object]:
        response = sut.get("/api/agents/edith")
        assert response.status_code == 200
        return dict(response.json())

    def test_should_flag_a_rules_path_that_is_a_directory(
        self, sut: TestClient, declared: AgentFolder
    ) -> None:
        declared.rules.mkdir()

        body = self._get(sut)

        assert (body["rules"], body["rules_unreadable"]) == ("", True)

    def test_should_flag_a_rules_file_without_permission(
        self, sut: TestClient, declared: AgentFolder
    ) -> None:
        declared.rules.write_text("x")
        declared.rules.chmod(0)

        assert self._get(sut)["rules_unreadable"] is True

    def test_should_flag_a_rules_file_that_is_not_utf8(
        self, sut: TestClient, declared: AgentFolder
    ) -> None:
        declared.rules.write_bytes(b"\xff\xfe\x00")

        assert self._get(sut)["rules_unreadable"] is True

    def test_should_flag_a_rules_file_above_the_limit(
        self, sut: TestClient, declared: AgentFolder
    ) -> None:
        declared.rules.write_text("a" * (20 * 1024 + 1))

        assert self._get(sut)["rules_unreadable"] is True

    def test_should_not_flag_a_readable_or_missing_rules_file(
        self, sut: TestClient, declared: AgentFolder
    ) -> None:
        assert self._get(sut)["rules_unreadable"] is False
        declared.rules.write_text("ok")
        assert self._get(sut)["rules_unreadable"] is False

    def test_should_log_the_reason(
        self, sut: TestClient, declared: AgentFolder, caplog: pytest.LogCaptureFixture
    ) -> None:
        declared.rules.write_bytes(b"\xff")

        self._get(sut)

        assert "rules unreadable" in caplog.text


class TestUnreadableState:
    def test_should_be_failing_when_the_state_is_not_a_regular_file(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        folder.state.mkdir()

        assert sut.get("/api/agents").json()[0]["status"] == "failing"

    def test_should_be_failing_when_the_state_is_above_10_mb(
        self, sut: TestClient, folder: AgentFolder
    ) -> None:
        folder.declare()
        folder.state.write_text(" " * (10 * 1024 * 1024 + 1))

        assert sut.get("/api/agents").json()[0]["status"] == "failing"

    def test_should_log_why_the_state_is_unreadable(
        self, sut: TestClient, folder: AgentFolder, caplog: pytest.LogCaptureFixture
    ) -> None:
        folder.declare()
        folder.state.write_text('{"last_run": "not a date"}')

        sut.get("/api/agents")

        assert "last_run" in caplog.text


class TestMidnight:
    @pytest.fixture
    def berlin(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
        monkeypatch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield
        monkeypatch.undo()
        time.tzset()

    @pytest.mark.usefixtures("berlin")
    def test_should_use_the_offset_of_the_day_itself_across_a_dst_change(self) -> None:
        now = datetime(2026, 4, 2, 12).astimezone()

        assert midnight(now, 6).utcoffset() == timedelta(hours=1)
        assert midnight(now).utcoffset() == timedelta(hours=2)


class TestDefaultFolder:
    def test_should_read_descriptors_from_the_agents_folder_under_the_home(
        self, tmp_path: Path
    ) -> None:
        folder = tmp_path / ".config" / "agents"
        folder.mkdir(parents=True)
        (folder / "edith.json").write_text(
            json.dumps({"name": "Edith", "state": str(tmp_path / "s.json")})
        )
        registry = SessionRegistry(
            FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC)
        )
        client = TestClient(create_app(registry, home=tmp_path), base_url=LOCAL)

        assert [a["id"] for a in client.get("/api/agents").json()] == ["edith"]


class TestMainWiresAgentsDir:
    def test_should_pass_the_folder_from_the_environment_to_the_app(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        captured: list[dict[str, object]] = []

        def fake_create_app(*_args: object, **kwargs: object) -> object:
            captured.append(kwargs)
            return object()

        monkeypatch.setenv("COCKPIT_AGENTS_DIR", str(tmp_path / "lab"))
        monkeypatch.setattr(main_module, "create_app", fake_create_app)
        monkeypatch.setattr(uvicorn, "run", lambda *_a, **_k: None)

        main_module.main()

        assert captured[0]["agents_dir"] == tmp_path / "lab"
