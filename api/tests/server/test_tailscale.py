import json
import subprocess
from typing import Any

import pytest

from cockpit.server import tailscale
from cockpit.server.app import Remote
from cockpit.server.tailscale import (
    TailscaleRemote,
    read_remote,
    remote_from_status,
    tailscale_binary,
)

STATUS: dict[str, Any] = {
    "BackendState": "Running",
    "Self": {"DNSName": "pc.tailnet.ts.net.", "UserID": 42},
    "User": {"42": {"LoginName": "dono@example.com"}, "7": {"LoginName": "outro@example.com"}},
}
EXPECTED = Remote(
    host="pc.tailnet.ts.net", origin="https://pc.tailnet.ts.net:10000", login="dono@example.com"
)


class TestRemoteFromStatus:
    def test_should_use_own_machine_and_login(self) -> None:
        assert remote_from_status(STATUS, 10000) == EXPECTED

    @pytest.mark.parametrize("state", ["Stopped", "NeedsLogin", "Starting"])
    def test_should_be_none_until_tailscale_runs(self, state: str) -> None:
        # The shape `tailscale status --json` gives on a Mac whose Tailscale is off.
        status = {"BackendState": state, "Self": {"DNSName": "", "UserID": 0}, "User": None}

        assert remote_from_status(status, 10000) is None


class TestReadRemote:
    def test_should_read_tailscale_status(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple[list[str], dict[str, object]]] = []

        def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(STATUS))

        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(tailscale, "tailscale_binary", lambda: "/usr/bin/tailscale")

        assert read_remote(10000) == EXPECTED
        assert calls == [
            (
                ["/usr/bin/tailscale", "status", "--json"],
                {"capture_output": True, "check": True, "text": True, "timeout": 5},
            )
        ]

    @pytest.mark.parametrize(
        "error",
        [
            subprocess.CalledProcessError(1, "tailscale"),
            subprocess.TimeoutExpired("tailscale", 5),
            FileNotFoundError("/usr/bin/tailscale"),
        ],
    )
    def test_should_be_none_without_tailscale(
        self, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            raise error

        monkeypatch.setattr(subprocess, "run", fake_run)

        assert read_remote(10000) is None


class TestTailscaleRemote:
    @pytest.fixture
    def answers(self, monkeypatch: pytest.MonkeyPatch) -> list[Remote | None]:
        answers: list[Remote | None] = [None, EXPECTED, None]

        def fake_read_remote(port: int) -> Remote | None:
            assert port == 10000
            return answers.pop(0)

        monkeypatch.setattr(tailscale, "read_remote", fake_read_remote)
        return answers

    @pytest.fixture
    def sut(self) -> TailscaleRemote:
        return TailscaleRemote(10000)

    def test_should_ask_again_until_tailscale_answers(
        self, sut: TailscaleRemote, answers: list[Remote | None]
    ) -> None:
        assert (sut(), sut()) == (None, EXPECTED)

    def test_should_keep_the_first_answer(
        self, sut: TailscaleRemote, answers: list[Remote | None]
    ) -> None:
        sut()
        sut()

        assert (sut(), answers) == (EXPECTED, [None])


MAC_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"


class TestTailscaleBinary:
    def test_should_prefer_the_linux_path(self) -> None:
        assert tailscale_binary(lambda path: True) == "/usr/bin/tailscale"

    def test_should_find_the_cli_of_the_mac_app(self) -> None:
        assert tailscale_binary(lambda path: path == MAC_CLI) == MAC_CLI

    def test_should_find_the_cli_linked_by_the_mac_app(self) -> None:
        assert (
            tailscale_binary(lambda path: path != "/usr/bin/tailscale")
            == "/usr/local/bin/tailscale"
        )

    def test_should_fall_back_to_the_linux_path(self) -> None:
        assert tailscale_binary(lambda path: False) == "/usr/bin/tailscale"
