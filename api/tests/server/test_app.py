import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fakes import FakeAgent, FakeShell, FakeWorkspace, InMemoryPushSubscriptions, InMemoryStore
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from cockpit.app.registry import SessionEvent, SessionRegistry, TextEvent
from cockpit.core.errors import WorktreeUnavailableError
from cockpit.core.models import (
    Account,
    McpServer,
    McpStatus,
    PlanUsage,
    PushSubscription,
    Session,
    SessionStatus,
    UsageWindow,
)
from cockpit.server.app import Remote, create_app
from cockpit.storage.attachments import FolderAttachments

LOCAL = "http://127.0.0.1:8787"


@pytest.fixture
def sut() -> TestClient:
    registry = SessionRegistry(
        FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC)
    )
    return TestClient(create_app(registry), base_url=LOCAL)


class TestLocalOnly:
    def test_should_list_sessions_for_local_host(self, sut: TestClient) -> None:
        assert sut.get("/api/sessions").json() == []

    def test_should_refuse_foreign_host(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions", headers={"host": "evil.example"})

        assert (response.status_code, response.json()) == (403, {"error": "forbidden"})

    @pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
    def test_should_not_expose_api_docs(self, sut: TestClient, path: str) -> None:
        assert sut.get(path).status_code == 404

    def test_should_name_the_app(self, sut: TestClient) -> None:
        assert sut.app.title == "cockpit"  # type: ignore[attr-defined]

    def test_should_refuse_foreign_host_forwarded_by_proxy(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions", headers={"x-forwarded-host": "evil.example:3000"})

        assert response.status_code == 403

    def test_should_accept_local_host_forwarded_by_proxy(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions", headers={"x-forwarded-host": "127.0.0.1:3000"})

        assert response.status_code == 200

    def test_should_strip_only_the_port_from_host(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions", headers={"x-forwarded-host": "127.0.0.1:x:3000"})

        assert response.status_code == 403

    def test_should_refuse_foreign_origin(self, sut: TestClient) -> None:
        response = sut.post(
            "/api/sessions/x/pause", json={}, headers={"origin": "https://evil.example"}
        )

        assert response.status_code == 403

    def test_should_refuse_form_post(self, sut: TestClient) -> None:
        response = sut.post(
            "/api/sessions/x/pause", content="a=1", headers={"content-type": "text/plain"}
        )

        assert response.status_code == 403

    def test_should_accept_local_web_origin(self, sut: TestClient) -> None:
        response = sut.post(
            "/api/sessions/x/pause", json={}, headers={"origin": "http://localhost:3000"}
        )

        assert response.status_code == 404


class TestErrors:
    def test_should_map_missing_session_without_internal_text(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions/nope/conversation")

        assert response.status_code == 404
        assert response.json() == {"error": "session_not_found"}

    def test_should_map_invalid_folder(self, sut: TestClient) -> None:
        response = sut.post(
            "/api/sessions", json={"cwd": "/no/such/dir", "account": "work", "prompt": "oi"}
        )

        assert response.status_code == 400
        assert response.json() == {"error": "invalid_folder"}


REMOTE = Remote(
    host="pc.tailnet.ts.net", origin="https://pc.tailnet.ts.net:10000", login="dono@example.com"
)
VIA_TAILSCALE = {
    "x-forwarded-host": "pc.tailnet.ts.net:10000",
    "tailscale-user-login": "dono@example.com",
}


def _registry() -> SessionRegistry:
    return SessionRegistry(FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC))


class TestRemoteAccess:
    @pytest.fixture
    def sut(self) -> TestClient:
        return TestClient(create_app(_registry(), remote=lambda: REMOTE), base_url=LOCAL)

    def test_should_accept_owner_through_tailscale(self, sut: TestClient) -> None:
        assert sut.get("/api/sessions", headers=VIA_TAILSCALE).status_code == 200

    def test_should_accept_owner_with_remote_origin(self, sut: TestClient) -> None:
        headers = {**VIA_TAILSCALE, "origin": "https://pc.tailnet.ts.net:10000"}

        assert sut.post("/api/sessions/x/pause", json={}, headers=headers).status_code == 404

    @pytest.mark.parametrize("login", [None, "outro@example.com", ""])
    def test_should_refuse_anyone_but_the_owner(self, sut: TestClient, login: str | None) -> None:
        headers = {"x-forwarded-host": "pc.tailnet.ts.net:10000"}
        if login is not None:
            headers["tailscale-user-login"] = login

        response = sut.get("/api/sessions", headers=headers)

        assert (response.status_code, response.json()) == (403, {"error": "forbidden"})

    def test_should_refuse_foreign_origin(self, sut: TestClient) -> None:
        headers = {**VIA_TAILSCALE, "origin": "https://evil.example"}

        assert sut.post("/api/sessions/x/pause", json={}, headers=headers).status_code == 403

    def test_should_refuse_other_forwarded_host(self, sut: TestClient) -> None:
        headers = {**VIA_TAILSCALE, "x-forwarded-host": "evil.example"}

        assert sut.get("/api/sessions", headers=headers).status_code == 403

    def test_should_refuse_remote_host_without_proxy(self, sut: TestClient) -> None:
        headers = {"host": "pc.tailnet.ts.net", "tailscale-user-login": "dono@example.com"}

        assert sut.get("/api/sessions", headers=headers).status_code == 403

    def test_should_refuse_remote_post_without_json(self, sut: TestClient) -> None:
        response = sut.post("/api/sessions/x/pause", content="a=1", headers=VIA_TAILSCALE)

        assert response.status_code == 403

    def test_should_keep_local_access_without_login(self, sut: TestClient) -> None:
        assert sut.get("/api/sessions").status_code == 200

    def test_should_refuse_tailscale_headers_when_remote_is_off(self) -> None:
        sut = TestClient(create_app(_registry()), base_url=LOCAL)

        assert sut.get("/api/sessions", headers=VIA_TAILSCALE).status_code == 403

    def test_should_accept_owner_once_tailscale_comes_up(self) -> None:
        answers: list[Remote | None] = [None, REMOTE]
        sut = TestClient(create_app(_registry(), remote=lambda: answers.pop(0)), base_url=LOCAL)

        statuses = [sut.get("/api/sessions", headers=VIA_TAILSCALE).status_code for _ in range(2)]

        assert statuses == [403, 200]

    def test_should_not_ask_tailscale_for_local_requests(self) -> None:
        asked: list[str] = []

        def remote() -> Remote | None:
            asked.append("remote")
            return REMOTE

        sut = TestClient(create_app(_registry(), remote=remote), base_url=LOCAL)

        assert (sut.get("/api/sessions").status_code, asked) == (200, [])


class TestUpdate:
    def test_should_update_after_answering(self) -> None:
        calls: list[str] = []
        with TestClient(
            create_app(_registry(), update=lambda: calls.append("update")), base_url=LOCAL
        ) as sut:
            response = sut.post("/api/update", json={})
            assert (response.status_code, response.json(), calls) == (202, {"ok": True}, [])
            sut.portal.call(asyncio.sleep, 0.6)  # type: ignore[union-attr]

        assert calls == ["update"]

    def test_should_say_when_not_supervised(self, sut: TestClient) -> None:
        response = sut.post("/api/update", json={})

        assert (response.status_code, response.json()) == (404, {"error": "not_supervised"})


class TestHostNames:
    def test_should_treat_missing_host_as_empty(self) -> None:
        from starlette.requests import Request

        from cockpit.server.app import _host_names

        assert _host_names(Request({"type": "http", "headers": []})) == [""]


class TestVersion:
    def test_should_be_empty_outside_the_service(self, sut: TestClient) -> None:
        response = sut.get("/api/version")

        assert (response.status_code, response.json()) == (200, None)

    def test_should_report_release_versions(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from cockpit.server.release import Releases, Version

        expected = Version(running="a", latest="b", updating=True, last_failed=False)
        releases = Releases(live=Path("/x"), repo=Path("/r"), running="a")
        monkeypatch.setattr(releases, "version", lambda: expected)
        sut = TestClient(create_app(_registry(), releases=releases), base_url=LOCAL)

        assert sut.get("/api/version").json() == expected.model_dump()


class TestUpdateWhileUpdating:
    def test_should_refuse_a_second_update(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from cockpit.server.release import Releases, Version

        calls: list[str] = []
        releases = Releases(live=Path("/x"), repo=Path("/r"), running="a")
        monkeypatch.setattr(
            releases,
            "version",
            lambda: Version(running="a", latest="b", updating=True, last_failed=False),
        )
        sut = TestClient(
            create_app(_registry(), update=lambda: calls.append("u"), releases=releases),
            base_url=LOCAL,
        )

        response = sut.post("/api/update", json={})

        assert (response.status_code, response.json(), calls) == (
            409,
            {"error": "update_in_progress"},
            [],
        )

    def test_should_update_when_idle(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from cockpit.server.release import Releases, Version

        releases = Releases(live=Path("/x"), repo=Path("/r"), running="a")
        monkeypatch.setattr(
            releases,
            "version",
            lambda: Version(running="a", latest="b", updating=False, last_failed=False),
        )
        sut = TestClient(
            create_app(_registry(), update=lambda: None, releases=releases), base_url=LOCAL
        )

        assert sut.post("/api/update", json={}).status_code == 202


class TestEvents:
    def test_should_forbid_proxies_from_buffering_the_stream(self, sut: TestClient) -> None:
        # Next gzips proxied responses unless told not to, and gzip holds events back.
        app: FastAPI = sut.app  # type: ignore[assignment]
        route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path == "/api/events")
        response = asyncio.run(route.endpoint())

        assert response.headers["cache-control"] == "no-cache, no-transform"

    def test_should_ping_the_page_while_idle(
        self, sut: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("cockpit.server.app._KEEPALIVE_SECONDS", 0.01)
        app: FastAPI = sut.app  # type: ignore[assignment]
        route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path == "/api/events")

        async def first_chunk() -> object:
            response = await route.endpoint()
            stream = response.body_iterator
            try:
                return await anext(stream)
            finally:
                await stream.aclose()

        assert asyncio.run(first_chunk()) == "event: ping\ndata: {}\n\n"

    def test_should_send_the_text_being_written_under_its_own_name(
        self, sut: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        queue: asyncio.Queue[SessionEvent | TextEvent] = asyncio.Queue()
        queue.put_nowait(TextEvent(session_id="a", text="Olá\n", start=True))
        monkeypatch.setattr(SessionRegistry, "subscribe", lambda _: queue)
        app: FastAPI = sut.app  # type: ignore[assignment]
        route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path == "/api/events")

        async def first_chunk() -> object:
            response = await route.endpoint()
            stream = response.body_iterator
            try:
                return await anext(stream)
            finally:
                await stream.aclose()

        assert asyncio.run(first_chunk()) == (
            'event: text\ndata: {"session_id":"a","text":"Olá\\n","start":true}\n\n'
        )


class TestNoDocs:
    @pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
    def test_should_not_publish_api_docs(self, sut: TestClient, path: str) -> None:
        assert sut.get(path).status_code == 404


class TestNewMessage:
    @pytest.mark.parametrize(
        "images",
        [
            [{"media_type": "application/pdf", "data": "aGk="}],
            [{"media_type": "image/png", "data": ""}],
            [{"media_type": "image/png", "data": "aGk="}] * 6,
        ],
    )
    def test_should_refuse_bad_images(self, sut: TestClient, images: list[object]) -> None:
        response = sut.post("/api/sessions/nope/messages", json={"text": "oi", "images": images})

        assert response.status_code == 422


class TestAttachments:
    @pytest.fixture
    def agent(self) -> FakeAgent:
        return FakeAgent()

    @pytest.fixture
    def sut(self, agent: FakeAgent, tmp_path: Path) -> TestClient:
        at = datetime(2026, 12, 6, tzinfo=UTC)
        session = Session(
            id="a",
            title="a",
            cwd=str(tmp_path),
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            claude_session_id="c1",
            created_at=at,
            updated_at=at,
        )
        store = FolderAttachments(tmp_path / "anexos")
        registry = SessionRegistry(agent, InMemoryStore([session]), lambda: at, attachments=store)
        client = TestClient(create_app(registry), base_url=LOCAL)
        client.post("/api/sessions/a/resume", json={})
        return client

    def test_should_save_a_file_and_show_it(self, sut: TestClient, tmp_path: Path) -> None:
        body = {"text": "lê", "files": [{"name": "nota.txt", "data": "b2k="}]}
        assert sut.post("/api/sessions/a/messages", json=body).status_code == 200
        shown = sut.get("/api/sessions/a/conversation").json()[-1]
        assert [f["name"] for f in shown["files"]] == ["nota.txt"]
        assert Path(shown["files"][0]["path"]).read_bytes() == b"oi"

    def test_should_attach_files_to_a_new_session(
        self, sut: TestClient, agent: FakeAgent, tmp_path: Path
    ) -> None:
        body = {
            "cwd": str(tmp_path),
            "account": "personal",
            "prompt": "resume",
            "files": [{"name": "a.pdf", "data": "b2k="}],
            "images": [{"media_type": "image/png", "data": "aGk="}],
        }
        assert sut.post("/api/sessions", json=body).status_code == 200
        said = agent.handles[-1].sent[0]
        assert said.startswith("resume\n<attached-file>")
        assert said.endswith("a.pdf</attached-file>")
        assert len(agent.handles[-1].images[0]) == 1

    @pytest.mark.parametrize(
        "body",
        [
            {
                "files": [{"name": "a.txt", "data": "b2k="}] * 3,
                "images": [{"media_type": "image/png", "data": "aGk="}] * 3,
            },
            {"files": [{"name": "", "data": "b2k="}]},
            {"files": [{"name": "a.txt", "data": ""}]},
        ],
    )
    def test_should_refuse_bad_attachments(self, sut: TestClient, body: dict[str, object]) -> None:
        response = sut.post("/api/sessions/a/messages", json={"text": "oi", **body})
        assert response.status_code == 422


class TestSendNow:
    @pytest.fixture
    def agent(self) -> FakeAgent:
        return FakeAgent()

    @pytest.fixture
    def sut(self, agent: FakeAgent) -> TestClient:
        at = datetime(2026, 12, 6, tzinfo=UTC)
        session = Session(
            id="a",
            title="a",
            cwd="/srv",
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            claude_session_id="c1",
            created_at=at,
            updated_at=at,
        )
        registry = SessionRegistry(agent, InMemoryStore([session]), lambda: at)
        client = TestClient(create_app(registry), base_url=LOCAL)
        client.post("/api/sessions/a/resume", json={})
        return client

    def test_should_pass_the_now_flag_to_the_cli(self, sut: TestClient, agent: FakeAgent) -> None:
        sut.post("/api/sessions/a/messages", json={"text": "segue"})
        response = sut.post("/api/sessions/a/messages", json={"text": "para", "now": True})

        assert response.status_code == 200
        assert (agent.handles[0].sent, agent.handles[0].nows) == (["segue", "para"], [False, True])


class TestCommands:
    @pytest.fixture
    def shell(self) -> FakeShell:
        return FakeShell()

    @pytest.fixture
    def sut(self, shell: FakeShell) -> TestClient:
        at = datetime(2026, 12, 6, tzinfo=UTC)
        session = Session(
            id="a",
            title="a",
            cwd="/srv",
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            claude_session_id="c1",
            created_at=at,
            updated_at=at,
        )
        registry = SessionRegistry(FakeAgent(), InMemoryStore([session]), lambda: at, shell=shell)
        client = TestClient(create_app(registry), base_url=LOCAL)
        client.post("/api/sessions/a/resume", json={})
        return client

    def test_should_run_a_command_and_show_it(self, sut: TestClient, shell: FakeShell) -> None:
        assert sut.post("/api/sessions/a/commands", json={"command": "ls"}).status_code == 200
        shown = sut.get("/api/sessions/a/conversation").json()[-1]
        assert (shown["kind"], shown["text"], shown["run"]["running"]) == ("command", "ls", False)
        assert shell.ran == [("ls", "/srv")]
        stop = sut.post(f"/api/sessions/a/commands/{shown['run']['id']}/stop", json={})
        assert stop.status_code == 200

    @pytest.mark.parametrize("command", ["", "x" * 10_001])
    def test_should_refuse_an_empty_or_huge_command(self, sut: TestClient, command: str) -> None:
        response = sut.post("/api/sessions/a/commands", json={"command": command})
        assert response.status_code == 422


class TestSettings:
    @pytest.fixture
    def agent(self) -> FakeAgent:
        return FakeAgent()

    @pytest.fixture
    def sut(self, agent: FakeAgent) -> TestClient:
        at = datetime(2026, 12, 6, tzinfo=UTC)
        session = Session(
            id="a",
            title="a",
            cwd="/srv",
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            claude_session_id="c1",
            created_at=at,
            updated_at=at,
        )
        registry = SessionRegistry(agent, InMemoryStore([session]), lambda: at)
        return TestClient(create_app(registry), base_url=LOCAL)

    def test_should_change_permission_mode(self, sut: TestClient) -> None:
        response = sut.post("/api/sessions/a/mode", json={"mode": "acceptEdits"})

        assert response.status_code == 200
        assert response.json()["permission_mode"] == "acceptEdits"

    def test_should_change_and_reset_model(self, sut: TestClient) -> None:
        assert sut.post("/api/sessions/a/model", json={"model": "opus"}).json()["model"] == "opus"
        assert sut.post("/api/sessions/a/model", json={"model": None}).json()["model"] is None

    def test_should_mark_a_session_seen(self, sut: TestClient) -> None:
        response = sut.post("/api/sessions/a/seen", json={})
        assert response.status_code == 200
        assert response.json()["seen_at"] is not None
        assert "seen" in response.json()

    def test_should_change_and_reset_effort(self, sut: TestClient) -> None:
        assert sut.post("/api/sessions/a/effort", json={"effort": "max"}).json()["effort"] == "max"
        assert sut.post("/api/sessions/a/effort", json={"effort": None}).json()["effort"] is None

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("mode", {"mode": "bypassPermissions"}),
            ("model", {"model": "gpt"}),
            ("effort", {"effort": "auto"}),
        ],
    )
    def test_should_refuse_settings_outside_the_list(
        self, sut: TestClient, path: str, body: dict[str, str]
    ) -> None:
        assert sut.post(f"/api/sessions/a/{path}", json=body).status_code == 422

    def test_should_restart_and_list_mcp_servers(self, sut: TestClient, agent: FakeAgent) -> None:
        assert sut.get("/api/sessions/a/mcp").json() == []
        sut.post("/api/sessions/a/resume", json={})
        agent.handles[0].servers = [McpServer(name="jira", status=McpStatus.NEEDS_AUTH)]

        assert sut.get("/api/sessions/a/mcp").json() == [
            {"name": "jira", "status": "needs-auth", "error": None}
        ]
        assert sut.post("/api/sessions/a/restart", json={}).json()["status"] == "waiting"
        assert len(agent.handles) == 2

    def test_should_answer_conflict_when_the_cli_refuses(
        self, sut: TestClient, agent: FakeAgent
    ) -> None:
        sut.post("/api/sessions/a/resume", json={})
        agent.handles[0].refuse_settings = True

        response = sut.post("/api/sessions/a/mode", json={"mode": "auto"})

        assert response.status_code == 409
        assert response.json() == {"error": "setting_unavailable"}


class TestAnswers:
    @pytest.fixture
    def sut(self) -> TestClient:
        at = datetime(2026, 12, 6, tzinfo=UTC)
        session = Session(
            id="a",
            title="a",
            cwd="/srv",
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            created_at=at,
            updated_at=at,
        )
        registry = SessionRegistry(FakeAgent(), InMemoryStore([session]), lambda: at)
        return TestClient(create_app(registry), base_url=LOCAL)

    def test_should_answer_conflict_without_a_question(self, sut: TestClient) -> None:
        response = sut.post("/api/sessions/a/answers", json={"request_id": "r1", "answers": {}})

        assert response.status_code == 409
        assert response.json() == {"error": "stale_permission"}

    def test_should_refuse_answers_that_are_not_text(self, sut: TestClient) -> None:
        body = {"request_id": "r1", "answers": {"Qual?": 1}}

        assert sut.post("/api/sessions/a/answers", json=body).status_code == 422


class FakeUsage:
    async def read(self, account: Account) -> list[PlanUsage]:
        return [PlanUsage(account=account, window=UsageWindow.SEVEN_DAY, used_pct=42.5)]


class TestPlanUsage:
    def test_should_list_both_accounts(self) -> None:
        sut = TestClient(create_app(_registry(), usage=FakeUsage()), base_url=LOCAL)
        assert sut.get("/api/usage").json() == [
            {"account": "personal", "window": "seven_day", "used_pct": 42.5, "resets_at": None},
            {"account": "work", "window": "seven_day", "used_pct": 42.5, "resets_at": None},
        ]

    def test_should_list_nothing_without_a_source(self, sut: TestClient) -> None:
        assert sut.get("/api/usage").json() == []


class TestChanges:
    def test_should_say_no_repo_without_a_workspace(self, sut: TestClient) -> None:
        assert sut.get("/api/sessions/a/changes").json() == {
            "repo": False,
            "branch": None,
            "files": [],
            "pr": None,
        }


SUBSCRIPTION = {"endpoint": "https://web.push.apple.com/abc", "p256dh": "pk", "auth": "au"}


class TestPush:
    @pytest.fixture
    def subscriptions(self) -> InMemoryPushSubscriptions:
        return InMemoryPushSubscriptions()

    @pytest.fixture
    def sut(self, subscriptions: InMemoryPushSubscriptions) -> TestClient:
        app = create_app(_registry(), push_key="BKEY", subscriptions=subscriptions)
        return TestClient(app, base_url=LOCAL)

    def test_should_give_the_public_key(self, sut: TestClient) -> None:
        assert sut.get("/api/push/key").json() == {"key": "BKEY"}

    def test_should_store_and_drop_a_device(
        self, sut: TestClient, subscriptions: InMemoryPushSubscriptions
    ) -> None:
        added = sut.post("/api/push/subscribe", json=SUBSCRIPTION)
        stored = subscriptions.all()
        removed = sut.post("/api/push/unsubscribe", json={"endpoint": SUBSCRIPTION["endpoint"]})

        assert (added.status_code, removed.status_code) == (204, 204)
        assert stored == [PushSubscription(**SUBSCRIPTION)]
        assert subscriptions.all() == []

    @pytest.mark.parametrize(
        "body",
        [
            {**SUBSCRIPTION, "endpoint": "http://evil.local/x"},
            {**SUBSCRIPTION, "auth": ""},
            {"endpoint": "https://web.push.apple.com/abc"},
        ],
    )
    def test_should_refuse_a_bad_subscription(self, sut: TestClient, body: dict[str, str]) -> None:
        assert sut.post("/api/push/subscribe", json=body).status_code == 422


class TestPushOff:
    def test_should_have_no_key(self, sut: TestClient) -> None:
        assert sut.get("/api/push/key").json() is None

    @pytest.mark.parametrize(
        ("path", "body"),
        [("/api/push/subscribe", SUBSCRIPTION), ("/api/push/unsubscribe", {"endpoint": "x"})],
    )
    def test_should_refuse_to_store(self, sut: TestClient, path: str, body: dict[str, str]) -> None:
        response = sut.post(path, json=body)

        assert (response.status_code, response.json()) == (404, {"error": "not_supervised"})


class TestFolders:
    def test_should_list_the_folders_under_home(self, tmp_path: Path) -> None:
        (tmp_path / "dev").mkdir()
        sut = TestClient(create_app(_registry(), home=tmp_path), base_url=LOCAL)
        assert sut.get("/api/folders").json() == {
            "path": str(tmp_path),
            "parent": None,
            "folders": ["dev"],
        }

    def test_should_refuse_a_folder_outside_home(self, tmp_path: Path) -> None:
        sut = TestClient(create_app(_registry(), home=tmp_path), base_url=LOCAL)
        response = sut.get("/api/folders", params={"path": "/etc"})
        assert response.status_code == 400
        assert response.json() == {"error": "invalid_folder"}


class TestArchiveAndRename:
    @pytest.fixture
    def sut(self, tmp_path: Path) -> TestClient:
        client = TestClient(create_app(_registry()), base_url=LOCAL)
        body = {"cwd": str(tmp_path), "account": "work", "prompt": "Oi"}
        self.id = client.post("/api/sessions", json=body).json()["id"]
        return client

    def test_should_archive_and_bring_back(self, sut: TestClient) -> None:
        url = f"/api/sessions/{self.id}/archive"
        assert sut.post(url, json={"archived": True}).json()["archived"] is True
        assert sut.post(url, json={"archived": False}).json()["archived"] is False

    def test_should_pin_and_unpin(self, sut: TestClient) -> None:
        url = f"/api/sessions/{self.id}/pin"
        assert sut.post(url, json={"pinned": True}).json()["pinned"] is True
        assert sut.post(url, json={"pinned": False}).json()["pinned"] is False

    def test_should_say_delete_needs_the_history(self, sut: TestClient) -> None:
        response = sut.delete(f"/api/sessions/{self.id}")
        assert (response.status_code, response.json()) == (404, {"error": "not_supervised"})

    def test_should_rename_with_a_trimmed_title(self, sut: TestClient) -> None:
        response = sut.post(f"/api/sessions/{self.id}/title", json={"title": "  Novo nome  "})
        assert response.json()["title"] == "Novo nome"

    @pytest.mark.parametrize("title", ["", "   ", "x" * 61])
    def test_should_refuse_a_blank_or_long_title(self, sut: TestClient, title: str) -> None:
        response = sut.post(f"/api/sessions/{self.id}/title", json={"title": title})
        assert response.status_code == 422


class TestCreateIsolated:
    def test_should_refuse_isolation_outside_git(self, tmp_path: Path) -> None:
        sut = TestClient(create_app(_registry()), base_url=LOCAL)
        body = {"cwd": str(tmp_path), "account": "work", "prompt": "Oi", "isolated": True}
        response = sut.post("/api/sessions", json=body)
        assert (response.status_code, response.json()) == (400, {"error": "not_a_repo"})

    def test_should_start_in_the_worktree(self, tmp_path: Path) -> None:
        sut = TestClient(create_app(_registry(), workspace=FakeWorkspace()), base_url=LOCAL)
        body = {"cwd": str(tmp_path), "account": "work", "prompt": "Oi", "isolated": True}
        assert "/.claude/worktrees/oi-" in sut.post("/api/sessions", json=body).json()["cwd"]

    def test_should_say_when_the_worktree_fails(self, tmp_path: Path) -> None:
        failing = FakeWorkspace(worktree_error=WorktreeUnavailableError("x"))
        sut = TestClient(create_app(_registry(), workspace=failing), base_url=LOCAL)
        body = {"cwd": str(tmp_path), "account": "work", "prompt": "Oi", "isolated": True}
        assert sut.post("/api/sessions", json=body).status_code == 409


class TestAccounts:
    @pytest.fixture
    def sut(self) -> TestClient:
        registry = SessionRegistry(
            FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC)
        )
        return TestClient(create_app(registry, accounts=[Account.WORK]), base_url=LOCAL)

    def test_should_list_the_accounts_of_this_machine(self, sut: TestClient) -> None:
        assert sut.get("/api/accounts").json() == ["work"]

    def test_should_refuse_an_account_this_machine_lacks(
        self, sut: TestClient, tmp_path: Path
    ) -> None:
        body = {"cwd": str(tmp_path), "account": "personal", "prompt": "oi"}

        response = sut.post("/api/sessions", json=body)

        assert (response.status_code, response.json()) == (400, {"error": "unknown_account"})

    def test_should_offer_both_accounts_by_default(self) -> None:
        registry = SessionRegistry(
            FakeAgent(), InMemoryStore(), lambda: datetime(2026, 12, 6, tzinfo=UTC)
        )
        sut = TestClient(create_app(registry), base_url=LOCAL)

        assert sut.get("/api/accounts").json() == ["work", "personal"]


class TestArtifact:
    @pytest.fixture
    def sut(self, tmp_path: Path) -> TestClient:
        (tmp_path / "page.html").write_text("<p>oi</p>")
        session = Session(
            id="a",
            title="a",
            cwd=str(tmp_path),
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            created_at=datetime(2026, 12, 15, tzinfo=UTC),
            updated_at=datetime(2026, 12, 15, tzinfo=UTC),
        )
        registry = SessionRegistry(
            FakeAgent(), InMemoryStore([session]), lambda: datetime(2026, 12, 15, tzinfo=UTC)
        )
        return TestClient(create_app(registry), base_url=LOCAL)

    def test_should_serve_the_page_sandboxed(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions/a/artifact", params={"path": "page.html"})

        assert response.status_code == 200
        assert response.text == "<p>oi</p>"
        assert response.headers["content-type"] == "text/html; charset=utf-8"
        assert response.headers["content-security-policy"] == "sandbox allow-scripts"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-store"

    def test_should_not_serve_a_file_outside_the_folder(self, sut: TestClient) -> None:
        response = sut.get("/api/sessions/a/artifact", params={"path": "../x.html"})

        assert (response.status_code, response.json()) == (404, {"error": "artifact_not_found"})

    def test_should_refuse_the_sandboxed_page_calling_the_api(self, sut: TestClient) -> None:
        # A sandboxed page has no origin: the browser sends "null".
        response = sut.get("/api/sessions", headers={"origin": "null"})

        assert response.status_code == 403


class TestCreateSessionOnce:
    @pytest.fixture
    def sut(self) -> TestClient:
        return TestClient(create_app(_registry()), base_url=LOCAL)

    def test_should_answer_a_repeated_request_with_the_same_session(
        self, sut: TestClient, tmp_path: Path
    ) -> None:
        body = {"cwd": str(tmp_path), "account": "work", "prompt": "Oi", "request_id": "r1"}

        first = sut.post("/api/sessions", json=body).json()
        again = sut.post("/api/sessions", json=body).json()

        assert again["id"] == first["id"]
        assert [s["id"] for s in sut.get("/api/sessions").json()] == [first["id"]]

    def test_should_refuse_an_overlong_request_id(self, sut: TestClient, tmp_path: Path) -> None:
        body = {"cwd": str(tmp_path), "account": "work", "prompt": "Oi", "request_id": "x" * 65}

        assert sut.post("/api/sessions", json=body).status_code == 422


class ForgettingCatalog:
    def __init__(self) -> None:
        self.forgotten: list[str] = []

    def scan(self) -> list[Session]:
        return []

    def forget(self, session: Session) -> None:
        self.forgotten.append(session.id)


class TestDelete:
    @pytest.fixture
    def catalog(self) -> ForgettingCatalog:
        return ForgettingCatalog()

    @pytest.fixture
    def sut(self, catalog: ForgettingCatalog, tmp_path: Path) -> TestClient:
        at = datetime(2026, 12, 6, tzinfo=UTC)
        paused = Session(
            id="p1",
            title="p1",
            cwd=str(tmp_path),
            account=Account.WORK,
            status=SessionStatus.PAUSED,
            claude_session_id="c1",
            created_at=at,
            updated_at=at,
        )
        registry = SessionRegistry(FakeAgent(), InMemoryStore([paused]), lambda: at)
        self.id = "p1"
        return TestClient(create_app(registry, catalog=catalog), base_url=LOCAL)

    def test_should_delete_once_and_then_say_it_is_gone(
        self, sut: TestClient, catalog: ForgettingCatalog
    ) -> None:
        assert sut.delete(f"/api/sessions/{self.id}").status_code == 204
        assert catalog.forgotten == [self.id]
        again = sut.delete(f"/api/sessions/{self.id}")
        assert (again.status_code, again.json()) == (404, {"error": "session_not_found"})
        assert catalog.forgotten == [self.id]

    def test_should_close_an_open_session_and_delete_it(
        self, sut: TestClient, catalog: ForgettingCatalog
    ) -> None:
        assert sut.post(f"/api/sessions/{self.id}/resume", json={}).status_code == 200
        assert sut.delete(f"/api/sessions/{self.id}").status_code == 204
        assert catalog.forgotten == [self.id]
