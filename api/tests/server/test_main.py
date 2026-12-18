import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI

from cockpit.agents.claude_catalog import ClaudeTerminalCatalog
from cockpit.agents.claude_sdk import ACCOUNTS, CONFIG_DIRS
from cockpit.push.web_push import WebPushNotifier
from cockpit.server import main as main_module
from cockpit.server import tailscale
from cockpit.server.app import Remote
from cockpit.server.release import Releases
from cockpit.storage.attachments import FolderAttachments
from cockpit.storage.json_push import JsonPushSubscriptions
from cockpit.usage.claude_oauth import ClaudeOAuthUsage
from cockpit.workspace.git import GitWorkspace
from cockpit.workspace.shell import BashShell


class UvicornSpy:
    def __init__(self) -> None:
        self.calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def __call__(self, *args: object, **kwargs: object) -> None:
        self.calls.append((args, kwargs))


@pytest.fixture(autouse=True)
def isolated_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # main() creates the VAPID key and the subscriptions file: never in the real home.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    # A mutant that skips XDG falls back to HOME: keep that inside tmp_path too.
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> UvicornSpy:
    spy = UvicornSpy()
    monkeypatch.setattr(uvicorn, "run", spy)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    return spy


class TestNow:
    def test_should_return_current_time_in_utc(self) -> None:
        before = datetime.now(UTC)
        value = main_module.now()
        after = datetime.now(UTC)
        assert value.tzinfo is UTC
        assert value.utcoffset() == timedelta(0)
        assert before <= value <= after


class TestMain:
    def test_should_serve_app_on_localhost_only(self, spy: UvicornSpy) -> None:
        main_module.main()
        assert len(spy.calls) == 1
        args, kwargs = spy.calls[0]
        assert len(args) == 1
        assert isinstance(args[0], FastAPI)
        assert kwargs == {
            "host": "127.0.0.1",
            "port": 8787,
            "log_level": "info",
            "timeout_graceful_shutdown": 3,
        }

    def test_should_drop_inherited_claude_variables(
        self, spy: UvicornSpy, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import os

        for name in ("CLAUDE_CONFIG_DIR", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
            monkeypatch.setenv(name, "x")
        monkeypatch.setenv("UNRELATED_VAR", "keep")
        main_module.main()
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
            assert name not in os.environ
        assert os.environ["UNRELATED_VAR"] == "keep"

    def test_should_not_fail_when_claude_variables_are_absent(
        self, spy: UvicornSpy, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
            monkeypatch.delenv(name, raising=False)
        main_module.main()
        assert len(spy.calls) == 1

    def test_should_configure_info_logging(
        self, spy: UvicornSpy, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kw: captured.append(kw))
        main_module.main()
        assert captured == [{"level": logging.INFO}]


class TestWiring:
    def test_should_wire_registry_and_discovery(
        self, spy: UvicornSpy, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        from cockpit.agents.claude_catalog import ClaudeTerminalCatalog
        from cockpit.agents.claude_sdk import ClaudeSdkAgent
        from cockpit.app.discover_sessions import DiscoverSessions
        from cockpit.app.registry import SessionRegistry

        captured: list[tuple[SessionRegistry, DiscoverSessions]] = []

        def fake_create_app(
            registry: SessionRegistry, discover: DiscoverSessions, **_: object
        ) -> FastAPI:
            captured.append((registry, discover))
            return FastAPI()

        monkeypatch.setattr(main_module, "create_app", fake_create_app)

        main_module.main()

        registry, discover = captured[0]
        assert isinstance(registry, SessionRegistry)
        assert isinstance(registry.now(), datetime)
        assert isinstance(registry._agent, ClaudeSdkAgent)
        assert registry._agent._now is main_module.now
        attachments = registry._attachments
        assert isinstance(attachments, FolderAttachments)
        assert attachments.root == tmp_path / "cockpit" / "anexos"
        assert registry._agent._readable == [attachments.root]
        assert isinstance(registry._shell, BashShell)
        assert isinstance(discover, DiscoverSessions)
        assert discover._registry is registry
        catalog = discover._catalog
        assert isinstance(catalog, ClaudeTerminalCatalog)
        assert catalog._now is main_module.now
        notifier = registry._notifier
        assert isinstance(notifier, WebPushNotifier)
        assert notifier._key is not None
        assert isinstance(notifier._subscriptions, JsonPushSubscriptions)
        # The spy points XDG_DATA_HOME at tmp_path itself.
        assert notifier._subscriptions._path == tmp_path / "cockpit" / "push.json"


class TestSessionsHost:
    @pytest.fixture
    def asked(self, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        asked: list[Path] = []

        async def fake_alive(socket: Path) -> set[str]:
            asked.append(socket)
            return {"a", "stray"}

        monkeypatch.setattr(main_module, "alive", fake_alive)
        return asked

    @pytest.fixture
    def killed(self, monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, str]]:
        killed: list[tuple[Path, str]] = []

        async def fake_kill(socket: Path, key: str) -> None:
            killed.append((socket, key))

        monkeypatch.setattr(main_module, "kill", fake_kill)
        return killed

    def wired(self, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: ANN401
        captured: list[Any] = []
        monkeypatch.setattr(
            main_module, "create_app", lambda registry, *_, **__: captured.append(registry)
        )
        main_module.main()
        return captured[0]

    def test_should_run_sessions_in_the_host_and_ask_which_survived(
        self,
        spy: UvicornSpy,
        monkeypatch: pytest.MonkeyPatch,
        asked: list[Path],
        killed: list[tuple[Path, str]],
        tmp_path: Path,
    ) -> None:
        from cockpit.core.models import Account, Session, SessionStatus
        from cockpit.storage.json_store import JsonSessionStore

        session = Session(
            id="a",
            title="t",
            cwd="/w",
            account=Account.PERSONAL,
            status=SessionStatus.RUNNING,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        JsonSessionStore(tmp_path / "cockpit" / "sessions.json").save([session])
        monkeypatch.setenv("COCKPIT_HOST_SOCKET", "/run/h.sock")
        registry = self.wired(monkeypatch)
        assert registry._agent._host == Path("/run/h.sock")
        assert asked == [Path("/run/h.sock")]
        assert registry._alive == {"a"}
        assert killed == [(Path("/run/h.sock"), "stray")]

    def test_should_run_sessions_itself_without_a_host(
        self,
        spy: UvicornSpy,
        monkeypatch: pytest.MonkeyPatch,
        asked: list[Path],
        killed: list[tuple[Path, str]],
    ) -> None:
        monkeypatch.delenv("COCKPIT_HOST_SOCKET", raising=False)
        registry = self.wired(monkeypatch)
        assert registry._agent._host is None
        assert (asked, killed) == ([], [])


class TestConfigDir:
    def test_should_use_xdg_config_home(self, tmp_path: Path) -> None:
        assert main_module.config_dir() == tmp_path / "config" / "cockpit"

    def test_should_fall_back_to_home_config(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("XDG_CONFIG_HOME")
        monkeypatch.setenv("HOME", str(tmp_path))

        assert main_module.config_dir() == tmp_path / ".config" / "cockpit"


class TestRemoteFromEnv:
    def test_should_stay_local_without_port(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("COCKPIT_REMOTE_PORT", raising=False)

        assert main_module.remote_from_env() is None

    def test_should_read_tailscale_with_port(self, monkeypatch: pytest.MonkeyPatch) -> None:
        remote = Remote(host="h", origin="https://h:10000", login="l")
        ports: list[int] = []
        monkeypatch.setenv("COCKPIT_REMOTE_PORT", "10000")

        def fake_read_remote(port: int) -> Remote:
            ports.append(port)
            return remote

        monkeypatch.setattr(tailscale, "read_remote", fake_read_remote)
        found = main_module.remote_from_env()

        # Not at startup: on boot Tailscale may not be up yet.
        assert ports == []
        assert found is not None
        assert (found(), ports) == (remote, [10000])


class TestUpdateFromEnv:
    def test_should_not_update_outside_systemd(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("INVOCATION_ID", raising=False)
        monkeypatch.setenv("COCKPIT_DEPLOY", "/live/current/scripts/deploy.sh")

        assert main_module.update_from_env() is None

    def test_should_not_update_without_deploy_script(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("INVOCATION_ID", "abc")
        monkeypatch.delenv("COCKPIT_DEPLOY", raising=False)

        assert main_module.update_from_env() is None

    def test_should_run_deploy_in_its_own_unit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import subprocess

        launched: list[list[str]] = []
        monkeypatch.setenv("INVOCATION_ID", "abc")
        monkeypatch.setenv("COCKPIT_DEPLOY", "/live/current/scripts/deploy.sh")
        monkeypatch.setattr(subprocess, "Popen", lambda command: launched.append(command))

        update = main_module.update_from_env()
        assert update is not None
        assert launched == []
        update()

        assert launched == [
            [
                "/usr/bin/systemd-run",
                "--user",
                "--collect",
                "--quiet",
                "--setenv=PATH",
                "--setenv=COCKPIT_REPO",
                "/live/current/scripts/deploy.sh",
            ]
        ]

    def test_should_run_deploy_in_its_own_session_under_launchd(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import subprocess

        launched: list[tuple[list[str], dict[str, object]]] = []
        monkeypatch.delenv("INVOCATION_ID", raising=False)
        monkeypatch.setenv("COCKPIT_SERVICE", "launchd")
        monkeypatch.setenv("COCKPIT_DEPLOY", "/live/current/scripts/deploy.sh")
        monkeypatch.setattr(
            subprocess, "Popen", lambda command, **kwargs: launched.append((command, kwargs))
        )

        update = main_module.update_from_env()
        assert update is not None
        assert launched == []
        update()

        assert launched == [(["/live/current/scripts/deploy.sh"], {"start_new_session": True})]

    @pytest.mark.parametrize(
        ("service", "script"),
        [("launchd", None), ("other", "/live/current/scripts/deploy.sh")],
    )
    def test_should_not_update_outside_a_known_service(
        self, monkeypatch: pytest.MonkeyPatch, service: str, script: str | None
    ) -> None:
        monkeypatch.delenv("INVOCATION_ID", raising=False)
        monkeypatch.setenv("COCKPIT_SERVICE", service)
        if script is None:
            monkeypatch.delenv("COCKPIT_DEPLOY", raising=False)
        else:
            monkeypatch.setenv("COCKPIT_DEPLOY", script)

        assert main_module.update_from_env() is None


class TestReleasesFromEnv:
    def test_should_read_the_release_the_service_runs(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        api = tmp_path / "cockpit" / "releases" / "d12b673761cf" / "api"
        api.mkdir(parents=True)
        monkeypatch.chdir(api)
        monkeypatch.setenv("COCKPIT_REPO", "/repo")

        releases = main_module.releases_from_env()

        assert releases is not None
        assert (releases._live, releases._repo, releases._running) == (
            tmp_path / "cockpit",
            Path("/repo"),
            "d12b673761cf",
        )

    def test_should_be_off_in_development(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("COCKPIT_REPO", "/repo")

        assert main_module.releases_from_env() is None

    def test_should_be_off_without_repo(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        api = tmp_path / "releases" / "abc" / "api"
        api.mkdir(parents=True)
        monkeypatch.chdir(api)
        monkeypatch.delenv("COCKPIT_REPO", raising=False)

        assert main_module.releases_from_env() is None


class TestMainWiresRemote:
    def test_should_pass_remote_and_update(
        self, spy: UvicornSpy, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        remote = Remote(host="h", origin="https://h:10000", login="l")

        def update() -> None:
            return None

        captured: list[dict[str, object]] = []
        monkeypatch.setattr(main_module, "remote_from_env", lambda: remote)
        monkeypatch.setattr(main_module, "update_from_env", lambda: update)
        releases = Releases(live=Path("/live"), repo=Path("/repo"), running="d12b673761cf")
        monkeypatch.setattr(main_module, "releases_from_env", lambda: releases)

        def fake_create_app(*_args: object, **kwargs: object) -> FastAPI:
            captured.append(kwargs)
            return FastAPI()

        monkeypatch.setattr(main_module, "create_app", fake_create_app)

        main_module.main()

        [kwargs] = captured
        push_key, subscriptions = kwargs.pop("push_key"), kwargs.pop("subscriptions")
        usage = kwargs.pop("usage")
        expected = ClaudeOAuthUsage.for_folders({a: CONFIG_DIRS.get(a) for a in ACCOUNTS})
        assert isinstance(usage, ClaudeOAuthUsage)
        assert (usage._credentials, usage._keychain) == (expected._credentials, expected._keychain)
        assert isinstance(kwargs.pop("workspace"), GitWorkspace)
        assert kwargs.pop("accounts") == ACCOUNTS
        assert isinstance(kwargs.pop("catalog"), ClaudeTerminalCatalog)
        assert kwargs.pop("agents_dir") is None
        assert kwargs == {"remote": remote, "update": update, "releases": releases}
        assert isinstance(push_key, str)
        assert len(push_key) == 87
        assert isinstance(subscriptions, JsonPushSubscriptions)
        assert (tmp_path / "config" / "cockpit" / "vapid.pem").stat().st_mode & 0o777 == 0o600
