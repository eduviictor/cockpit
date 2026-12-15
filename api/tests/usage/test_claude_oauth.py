import asyncio
import hashlib
import io
import json
import logging
import platform
import subprocess
import urllib.request
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from cockpit.core.models import Account, PlanUsage, UsageWindow
from cockpit.usage import claude_oauth
from cockpit.usage.claude_oauth import (
    CACHE_SECONDS,
    ClaudeOAuthUsage,
    fetch_usage,
    keychain_service,
    parse_usage,
    read_keychain_token,
    read_token,
)

NOW = 1_800_000_000.0
RESPONSE = {
    "five_hour": {"utilization": 37.0, "resets_at": "2027-01-15T12:00:00+00:00"},
    "seven_day": {"utilization": 12, "resets_at": None},
    "seven_day_opus": {"utilization": 99.0},
}


def credentials(tmp_path: Path, name: str, oauth: object) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps({"claudeAiOauth": oauth}), encoding="utf-8")
    return path


class TestReadToken:
    def test_should_read_a_valid_token(self, tmp_path: Path) -> None:
        path = credentials(
            tmp_path, "c.json", {"accessToken": "tok", "expiresAt": (NOW + 60) * 1000}
        )
        assert read_token(path, NOW) == "tok"

    def test_should_read_a_token_without_expiry(self, tmp_path: Path) -> None:
        assert read_token(credentials(tmp_path, "c.json", {"accessToken": "tok"}), NOW) == "tok"

    def test_should_skip_an_expired_token(self, tmp_path: Path) -> None:
        path = credentials(tmp_path, "c.json", {"accessToken": "tok", "expiresAt": NOW * 1000})
        assert read_token(path, NOW) is None

    @pytest.mark.parametrize("oauth", [None, "x", {"accessToken": ""}, {"accessToken": 3}, {}])
    def test_should_skip_malformed_credentials(self, tmp_path: Path, oauth: object) -> None:
        assert read_token(credentials(tmp_path, "c.json", oauth), NOW) is None

    def test_should_skip_a_missing_or_broken_file(self, tmp_path: Path) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text("{", encoding="utf-8")
        assert read_token(tmp_path / "missing.json", NOW) is None
        assert read_token(broken, NOW) is None

    def test_should_skip_a_file_that_is_not_an_object(self, tmp_path: Path) -> None:
        path = tmp_path / "list.json"
        path.write_text("[]", encoding="utf-8")
        assert read_token(path, NOW) is None


class TestParseUsage:
    def test_should_read_the_five_hour_and_weekly_windows(self) -> None:
        assert parse_usage(Account.WORK, RESPONSE) == [
            PlanUsage(
                account=Account.WORK,
                window=UsageWindow.FIVE_HOUR,
                used_pct=37.0,
                resets_at=datetime(2027, 1, 15, 12, tzinfo=UTC),
            ),
            PlanUsage(account=Account.WORK, window=UsageWindow.SEVEN_DAY, used_pct=12.0),
        ]

    def test_should_skip_windows_without_a_number(self) -> None:
        data = {"five_hour": "x", "seven_day": {"utilization": "12", "resets_at": "soon"}}
        assert parse_usage(Account.WORK, data) == []

    @pytest.mark.parametrize("five_hour", ["x", {"utilization": "37"}])
    def test_should_keep_reading_after_a_bad_window(self, five_hour: object) -> None:
        data = {"five_hour": five_hour, "seven_day": {"utilization": 12}}
        assert [u.window for u in parse_usage(Account.WORK, data)] == [UsageWindow.SEVEN_DAY]

    def test_should_drop_an_unreadable_reset_time(self) -> None:
        [usage] = parse_usage(Account.WORK, {"five_hour": {"utilization": 1, "resets_at": "soon"}})
        assert usage.resets_at is None


class FakeFetch:
    def __init__(self) -> None:
        self.tokens: list[str] = []
        self.error: Exception | None = None

    def __call__(self, token: str) -> Mapping[str, Any]:
        self.tokens.append(token)
        if self.error is not None:
            raise self.error
        return RESPONSE


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class TestClaudeOAuthUsage:
    @pytest.fixture
    def fetch(self) -> FakeFetch:
        return FakeFetch()

    @pytest.fixture
    def clock(self) -> Clock:
        clock = Clock()
        clock.now = 1000.0
        return clock

    @pytest.fixture
    def sut(self, tmp_path: Path, fetch: FakeFetch, clock: Clock) -> ClaudeOAuthUsage:
        return ClaudeOAuthUsage(
            fetch=fetch,
            clock=clock,
            wall=lambda: NOW,
            credentials={
                Account.PERSONAL: credentials(
                    tmp_path, "p.json", {"accessToken": "personal", "expiresAt": (NOW + 60) * 1000}
                ),
                Account.WORK: tmp_path / "missing.json",
            },
            keychain=None,
        )

    def test_should_ask_with_the_account_token(
        self, sut: ClaudeOAuthUsage, fetch: FakeFetch
    ) -> None:
        usage = asyncio.run(sut.read(Account.PERSONAL))
        assert fetch.tokens == ["personal"]
        assert [u.window for u in usage] == [UsageWindow.FIVE_HOUR, UsageWindow.SEVEN_DAY]

    def test_should_ask_again_only_after_the_cache_expires(
        self, sut: ClaudeOAuthUsage, fetch: FakeFetch, clock: Clock
    ) -> None:
        async def scenario() -> None:
            await sut.read(Account.PERSONAL)
            clock.now = 1000.0 + CACHE_SECONDS - 1
            await sut.read(Account.PERSONAL)
            assert fetch.tokens == ["personal"]
            clock.now = 1000.0 + CACHE_SECONDS
            await sut.read(Account.PERSONAL)

        asyncio.run(scenario())
        assert fetch.tokens == ["personal", "personal"]

    def test_should_keep_the_last_answer_and_log_without_the_token_when_asking_fails(
        self,
        sut: ClaudeOAuthUsage,
        fetch: FakeFetch,
        clock: Clock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def scenario() -> list[PlanUsage]:
            first = await sut.read(Account.PERSONAL)
            fetch.error = OSError("network down")
            clock.now = 1000.0 + CACHE_SECONDS
            with caplog.at_level(logging.WARNING):
                assert await sut.read(Account.PERSONAL) == first
            return first

        assert asyncio.run(scenario()) != []
        [record] = caplog.records
        assert record.getMessage() == "plan usage of personal unavailable"
        assert record.exc_info
        assert "Bearer" not in caplog.text

    def test_should_read_nothing_for_an_account_without_a_token(
        self, sut: ClaudeOAuthUsage, fetch: FakeFetch
    ) -> None:
        assert asyncio.run(sut.read(Account.WORK)) == []
        assert fetch.tokens == []


class Response(io.BytesIO):
    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class TestFetchUsage:
    def test_should_ask_claude_ai_with_the_bearer_token(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[tuple[urllib.request.Request, float]] = []

        def urlopen(request: urllib.request.Request, timeout: float) -> Response:
            seen.append((request, timeout))
            return Response(json.dumps(RESPONSE).encode())

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)

        assert fetch_usage("tok") == RESPONSE
        [(request, timeout)] = seen
        assert request.full_url == "https://api.anthropic.com/api/oauth/usage"
        assert request.get_header("Authorization") == "Bearer tok"
        assert request.get_header("Anthropic-beta") == "oauth-2025-04-20"
        assert timeout == 3

    def test_should_read_nothing_from_a_body_that_is_not_an_object(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: Response(b"[]"))
        assert fetch_usage("tok") == {}


class FakeSecurity:
    def __init__(self, items: Mapping[str, str]) -> None:
        self.items = items
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, kwargs))
        service = args[args.index("-s") + 1]
        if service not in self.items:
            return subprocess.CompletedProcess(args, 44, stdout="", stderr="not found")
        return subprocess.CompletedProcess(args, 0, stdout=self.items[service] + "\n")


def item(oauth: object) -> str:
    return json.dumps({"claudeAiOauth": oauth})


class TestKeychainService:
    def test_should_name_the_default_folder_item(self) -> None:
        assert keychain_service(None) == "Claude Code-credentials"

    def test_should_suffix_other_folders_with_their_hash(self) -> None:
        digest = hashlib.sha256(b"/Users/x/.claude-work").hexdigest()[:8]

        assert keychain_service("/Users/x/.claude-work") == f"Claude Code-credentials-{digest}"


class TestReadKeychainToken:
    def test_should_read_the_item_with_security(self) -> None:
        security = FakeSecurity(
            {"svc": item({"accessToken": "tok", "expiresAt": (NOW + 60) * 1000})}
        )

        assert read_keychain_token("svc", NOW, security) == "tok"
        assert security.calls == [
            (
                ["/usr/bin/security", "find-generic-password", "-s", "svc", "-w"],
                {"capture_output": True, "text": True, "check": False, "timeout": 5},
            )
        ]

    def test_should_skip_a_missing_item(self) -> None:
        assert read_keychain_token("svc", NOW, FakeSecurity({})) is None

    @pytest.mark.parametrize(
        "raw",
        [
            item({"accessToken": "tok", "expiresAt": NOW * 1000}),
            item({"accessToken": ""}),
            "not json",
        ],
    )
    def test_should_skip_an_expired_or_malformed_item(self, raw: str) -> None:
        assert read_keychain_token("svc", NOW, FakeSecurity({"svc": raw})) is None

    def test_should_give_up_while_the_keychain_asks_for_access(self) -> None:
        def waiting(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(args, 5)

        assert read_keychain_token("svc", NOW, waiting) is None


class TestClaudeOAuthUsageOnMacos:
    def test_should_ask_with_the_keychain_token(self, tmp_path: Path) -> None:
        tokens: list[str] = []

        def fetch(token: str) -> Mapping[str, Any]:
            tokens.append(token)
            return RESPONSE

        sut = ClaudeOAuthUsage(
            fetch=fetch,
            wall=lambda: NOW,
            credentials={Account.PERSONAL: tmp_path / "missing.json"},
            keychain={Account.PERSONAL: "svc"},
            run=FakeSecurity(
                {"svc": item({"accessToken": "from-keychain", "expiresAt": (NOW + 60) * 1000})}
            ),
        )

        usage = asyncio.run(sut.read(Account.PERSONAL))

        assert tokens == ["from-keychain"]
        assert [u.window for u in usage] == [UsageWindow.FIVE_HOUR, UsageWindow.SEVEN_DAY]


class TestForFolders:
    def test_should_read_credential_files_on_linux(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        monkeypatch.setenv("HOME", "/h")

        sut = ClaudeOAuthUsage.for_folders({Account.PERSONAL: None, Account.WORK: "~/.claude-work"})

        assert (sut._credentials, sut._keychain) == (
            {
                Account.PERSONAL: Path("/h/.claude/.credentials.json"),
                Account.WORK: Path("/h/.claude-work/.credentials.json"),
            },
            None,
        )

    def test_should_read_the_keychain_on_macos(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(platform, "system", lambda: "Darwin")

        monkeypatch.setenv("HOME", "/h")

        sut = ClaudeOAuthUsage.for_folders({Account.PERSONAL: None, Account.WORK: "~/.claude-work"})

        assert sut._keychain == {
            Account.PERSONAL: "Claude Code-credentials",
            Account.WORK: keychain_service("/h/.claude-work"),
        }

    def test_should_not_ask_the_keychain_for_an_account_this_machine_lacks(self) -> None:
        security = FakeSecurity({})
        sut = ClaudeOAuthUsage(
            fetch=lambda token: RESPONSE, keychain={Account.WORK: "svc"}, run=security
        )

        assert asyncio.run(sut.read(Account.PERSONAL)) == []
        assert security.calls == []

    def test_should_not_read_a_file_for_an_account_this_machine_lacks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        read: list[object] = []
        monkeypatch.setattr(claude_oauth, "read_token", lambda path, now: read.append(path))
        sut = ClaudeOAuthUsage(fetch=lambda token: RESPONSE, credentials={Account.WORK: Path("/c")})

        assert asyncio.run(sut.read(Account.PERSONAL)) == []
        assert read == []
