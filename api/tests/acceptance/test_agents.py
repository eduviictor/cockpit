import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fakes import FakeAgent, InMemoryStore
from fastapi.testclient import TestClient

from cockpit.app.registry import SessionRegistry
from cockpit.server.app import create_app

LOCAL = "http://127.0.0.1:8787"
LIMIT = 20 * 1024


def iso(moment: datetime) -> str:
    return moment.isoformat()


def midnight() -> datetime:
    return datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)


def earlier_today() -> datetime:
    start = midnight()
    return start + (datetime.now().astimezone() - start) / 2


def item(moment: datetime, **extra: object) -> dict[str, object]:
    return {
        "sent_at": iso(moment),
        "seen_at": iso(moment),
        "author": "Ana",
        "place": "#ops",
        "link": "https://example.test/m/1",
        "summary": "Deploy falhou",
        "category": "incident",
        **extra,
    }


class Workspace:
    def __init__(self, root: Path) -> None:
        self.dir = root / "agents"
        self.home = root / "home"
        self.home.mkdir()

    def descriptor(self, agent_id: str, **fields: object) -> dict[str, object]:
        self.dir.mkdir(exist_ok=True)
        body: dict[str, object] = {
            "name": agent_id.title(),
            "state": str(self.home / f"{agent_id}-state.json"),
        }
        body.update(fields)
        (self.dir / f"{agent_id}.json").write_text(json.dumps(body))
        return body

    def state(self, agent_id: str, **fields: object) -> None:
        body: dict[str, object] = {
            "last_run": iso(datetime.now().astimezone()),
            "failing_since": None,
            "items": {},
        }
        body.update(fields)
        (self.home / f"{agent_id}-state.json").write_text(json.dumps(body))


@pytest.fixture
def ws(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return Workspace(tmp_path)


@pytest.fixture
def sut(ws: Workspace) -> TestClient:
    registry = SessionRegistry(FakeAgent(), InMemoryStore(), lambda: datetime.now().astimezone())
    return TestClient(create_app(registry, agents_dir=ws.dir), base_url=LOCAL)


class TestAgentsApi:
    def test_should_list_agent_with_file_name_as_id(self, sut: TestClient, ws: Workspace) -> None:
        ws.descriptor("edith", name="Edith", description="Vigia o Slack.", interval_minutes=10)
        ws.state("edith")

        body = sut.get("/api/agents").json()

        assert [(a["id"], a["name"], a["description"], a["interval_minutes"]) for a in body] == [
            ("edith", "Edith", "Vigia o Slack.", 10)
        ]

    def test_should_list_nothing_when_agents_dir_is_missing(self, sut: TestClient) -> None:
        response = sut.get("/api/agents")

        assert (response.status_code, response.json()) == (200, [])

    def test_should_skip_broken_descriptor_and_keep_the_others(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith")
        ws.state("edith")
        (ws.dir / "quebrado.json").write_text("{not json")

        assert [a["id"] for a in sut.get("/api/agents").json()] == ["edith"]

    def test_should_list_agents_ordered_by_name(self, sut: TestClient, ws: Workspace) -> None:
        ws.descriptor("a-last", name="Zeta")
        ws.descriptor("z-first", name="Alfa")

        assert [a["name"] for a in sut.get("/api/agents").json()] == ["Alfa", "Zeta"]

    def test_should_report_ok_when_last_run_is_recent(self, sut: TestClient, ws: Workspace) -> None:
        ws.descriptor("edith", interval_minutes=15)
        ws.state("edith", last_run=iso(datetime.now().astimezone() - timedelta(minutes=5)))

        assert sut.get("/api/agents/edith").json()["status"] == "ok"

    def test_should_report_stopped_when_last_run_is_older_than_twice_the_interval(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith", interval_minutes=15)
        ws.state("edith", last_run=iso(datetime.now().astimezone() - timedelta(minutes=31)))

        assert sut.get("/api/agents/edith").json()["status"] == "stopped"

    def test_should_report_stopped_when_there_is_no_last_run(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith")
        ws.state("edith", last_run=None)

        assert sut.get("/api/agents/edith").json()["status"] == "stopped"

    def test_should_report_failing_when_failing_since_is_set(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        since = iso(datetime.now().astimezone() - timedelta(minutes=3))
        ws.descriptor("edith")
        ws.state("edith", failing_since=since)

        body = sut.get("/api/agents/edith").json()

        # compare instants: a UTC machine serializes the offset as "Z", not "+00:00"
        assert body["status"] == "failing"
        assert datetime.fromisoformat(body["failing_since"]) == datetime.fromisoformat(since)

    def test_should_report_failing_when_state_file_is_unreadable(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith")
        (ws.home / "edith-state.json").write_text("{corrompido")

        assert sut.get("/api/agents/edith").json()["status"] == "failing"

    def test_should_count_alerts_and_seen_only_since_local_midnight(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        today = earlier_today()
        old = midnight() - timedelta(hours=1)
        ws.descriptor("edith")
        ws.state(
            "edith",
            items={
                "a": item(today, alerted_at=iso(today)),
                "b": item(today),
                "c": item(old, alerted_at=iso(old)),
            },
        )

        body = sut.get("/api/agents/edith").json()

        assert (body["alerts_today"], body["seen_today"]) == (1, 2)

    def test_should_include_older_alert_only_in_seven_day_window(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        three_days = midnight() - timedelta(days=3) + timedelta(hours=12)
        ws.descriptor("edith")
        ws.state("edith", items={"a": item(three_days, alerted_at=iso(three_days))})

        week = sut.get("/api/agents/edith", params={"days": 7}).json()["alerts"]
        day = sut.get("/api/agents/edith", params={"days": 1}).json()["alerts"]
        default = sut.get("/api/agents/edith").json()["alerts"]

        assert (len(week), day, default) == (1, [], [])

    def test_should_return_alerts_newest_first_with_public_fields(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        newer = earlier_today()
        older = newer - timedelta(minutes=10)
        ws.descriptor("edith")
        ws.state(
            "edith",
            items={
                "old": item(older, alerted_at=iso(older), summary="velho"),
                "new": item(newer, alerted_at=iso(newer), summary="novo"),
            },
        )

        alerts = sut.get("/api/agents/edith").json()["alerts"]

        assert [a["summary"] for a in alerts] == ["novo", "velho"]
        assert set(alerts[0]) == {"sent_at", "author", "place", "link", "summary", "category"}

    @pytest.mark.parametrize("days", [3, 0, 8, "x"])
    def test_should_refuse_days_other_than_one_or_seven(
        self, sut: TestClient, ws: Workspace, days: object
    ) -> None:
        ws.descriptor("edith")
        ws.state("edith")

        assert sut.get("/api/agents/edith", params={"days": str(days)}).status_code in (400, 422)

    def test_should_save_rules_creating_the_folder_and_return_them_on_next_get(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        rules = ws.home / "novo" / "regras.md"
        ws.descriptor("edith", rules=str(rules))
        ws.state("edith")

        saved = sut.post("/api/agents/edith/rules", json={"text": "ignore #random\n"})

        assert saved.status_code == 204
        assert rules.read_text() == "ignore #random\n"
        assert sut.get("/api/agents/edith").json()["rules"] == "ignore #random\n"

    def test_should_return_null_rules_when_descriptor_declares_none(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith")
        ws.state("edith")

        assert sut.get("/api/agents/edith").json()["rules"] is None

    def test_should_return_empty_rules_when_file_does_not_exist_yet(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith", rules=str(ws.home / "regras.md"))
        ws.state("edith")

        assert sut.get("/api/agents/edith").json()["rules"] == ""

    @pytest.mark.parametrize("agent_id", ["..%2Fescape", "Edith", "..%2F..%2Fetc", "a_b"])
    def test_should_answer_not_found_and_write_nothing_for_invalid_id(
        self, sut: TestClient, ws: Workspace, agent_id: str, tmp_path: Path
    ) -> None:
        ws.descriptor("edith", rules=str(ws.home / "regras.md"))
        (tmp_path / "escape.json").write_text(
            json.dumps({"name": "X", "state": "s", "rules": str(tmp_path / "pwned.md")})
        )
        before = sorted(p.name for p in tmp_path.rglob("*"))

        response = sut.post(f"/api/agents/{agent_id}/rules", json={"text": "x"})

        assert response.status_code == 404
        # an encoded slash never reaches the route: the router answers 404 before the agent code runs
        if "%2F" not in agent_id:
            assert response.json() == {"error": "agent_not_found"}
        assert sorted(p.name for p in tmp_path.rglob("*")) == before

    def test_should_answer_not_found_for_unknown_agent(self, sut: TestClient) -> None:
        response = sut.get("/api/agents/nao-existe")

        assert (response.status_code, response.json()) == (404, {"error": "agent_not_found"})

    def test_should_refuse_rules_above_20kb_and_keep_file_intact(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        rules = ws.home / "regras.md"
        rules.write_text("original")
        ws.descriptor("edith", rules=str(rules))
        ws.state("edith")

        response = sut.post("/api/agents/edith/rules", json={"text": "a" * (LIMIT + 1)})

        assert (response.status_code, response.json()) == (400, {"error": "rules_too_large"})
        assert rules.read_text() == "original"

    def test_should_accept_rules_of_exactly_20kb(self, sut: TestClient, ws: Workspace) -> None:
        rules = ws.home / "regras.md"
        ws.descriptor("edith", rules=str(rules))
        ws.state("edith")

        response = sut.post("/api/agents/edith/rules", json={"text": "a" * LIMIT})

        assert response.status_code == 204
        assert len(rules.read_bytes()) == LIMIT

    def test_should_measure_rules_limit_in_utf8_bytes(self, sut: TestClient, ws: Workspace) -> None:
        rules = ws.home / "regras.md"
        ws.descriptor("edith", rules=str(rules))
        ws.state("edith")

        response = sut.post("/api/agents/edith/rules", json={"text": "é" * (LIMIT // 2 + 1)})

        assert (response.status_code, response.json()) == (400, {"error": "rules_too_large"})
        assert not rules.exists()

    def test_should_refuse_rules_for_agent_that_declares_none(
        self, sut: TestClient, ws: Workspace
    ) -> None:
        ws.descriptor("edith")
        ws.state("edith")

        response = sut.post("/api/agents/edith/rules", json={"text": "x"})

        assert (response.status_code, response.json()) == (409, {"error": "rules_not_supported"})
