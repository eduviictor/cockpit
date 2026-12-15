import json
import subprocess
from typing import Any

import pytest

from cockpit.server import tailscale
from cockpit.server.app import Remote
from cockpit.server.tailscale import read_remote, remote_from_status, tailscale_binary

STATUS: dict[str, Any] = {
    "Self": {"DNSName": "pc.tailnet.ts.net.", "UserID": 42},
    "User": {"42": {"LoginName": "dono@example.com"}, "7": {"LoginName": "outro@example.com"}},
}
EXPECTED = Remote(
    host="pc.tailnet.ts.net", origin="https://pc.tailnet.ts.net:10000", login="dono@example.com"
)


class TestRemoteFromStatus:
    def test_should_use_own_machine_and_login(self) -> None:
        assert remote_from_status(STATUS, 10000) == EXPECTED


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
                {"capture_output": True, "check": True, "text": True},
            )
        ]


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
