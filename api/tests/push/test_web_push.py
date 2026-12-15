import asyncio
import base64
import logging
from pathlib import Path

import pytest
from fakes import InMemoryPushSubscriptions
from py_vapid import Vapid01
from pywebpush import WebPushException

from cockpit.core.models import Notification, PushSubscription
from cockpit.push.web_push import (
    CONTACT,
    TTL_SECONDS,
    WebPushNotifier,
    load_or_create_key,
    public_key,
)

NOTE = Notification(title="Webhook", body="Pede permissão: ls", url="/sessoes/s1", tag="s1")
PHONE = PushSubscription(endpoint="https://web.push.apple.com/abc", p256dh="pk", auth="au")
LAPTOP = PushSubscription(endpoint="https://fcm.googleapis.com/xyz", p256dh="pk2", auth="au2")


class Response:
    def __init__(self, status: int) -> None:
        self.status = status


class FakeSend:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.errors: dict[str, Exception] = {}

    async def __call__(self, **kwargs: object) -> None:
        self.calls.append(kwargs)
        info = kwargs["subscription_info"]
        assert isinstance(info, dict)
        error = self.errors.get(info["endpoint"])
        if error is not None:
            raise error


class TestLoadOrCreateKey:
    def test_should_create_a_private_key_once(self, tmp_path: Path) -> None:
        path = tmp_path / "cfg" / "vapid.pem"

        first = load_or_create_key(path)
        again = load_or_create_key(path)

        assert path.stat().st_mode & 0o777 == 0o600
        assert public_key(first) == public_key(again)


class TestPublicKey:
    def test_should_give_the_uncompressed_point_in_base64url(self, tmp_path: Path) -> None:
        key = public_key(load_or_create_key(tmp_path / "vapid.pem"))

        raw = base64.urlsafe_b64decode(key + "=")
        assert (len(raw), raw[0], "=" in key) == (65, 4, False)


class TestWebPushNotifier:
    @pytest.fixture
    def send(self) -> FakeSend:
        return FakeSend()

    @pytest.fixture
    def subscriptions(self) -> InMemoryPushSubscriptions:
        return InMemoryPushSubscriptions([PHONE, LAPTOP])

    @pytest.fixture
    def sut(
        self, subscriptions: InMemoryPushSubscriptions, send: FakeSend, tmp_path: Path
    ) -> WebPushNotifier:
        self.key = load_or_create_key(tmp_path / "vapid.pem")
        return WebPushNotifier(subscriptions, self.key, send)

    def test_should_send_to_every_device(self, sut: WebPushNotifier, send: FakeSend) -> None:
        asyncio.run(sut.notify(NOTE))

        assert send.calls == [
            {
                "subscription_info": {
                    "endpoint": s.endpoint,
                    "keys": {"p256dh": s.p256dh, "auth": s.auth},
                },
                "data": NOTE.model_dump_json(),
                "vapid_private_key": self.key,
                "vapid_claims": {"sub": CONTACT},
                "ttl": TTL_SECONDS,
                "headers": {"Urgency": "high"},
                "timeout": 10,
            }
            for s in (PHONE, LAPTOP)
        ]

    @pytest.mark.parametrize("status", [404, 410])
    def test_should_forget_a_device_that_is_gone(
        self,
        sut: WebPushNotifier,
        send: FakeSend,
        subscriptions: InMemoryPushSubscriptions,
        caplog: pytest.LogCaptureFixture,
        status: int,
    ) -> None:
        send.errors[PHONE.endpoint] = WebPushException("gone", response=Response(status))

        with caplog.at_level(logging.INFO):
            asyncio.run(sut.notify(NOTE))

        assert subscriptions.all() == [LAPTOP]
        assert [r.getMessage() for r in caplog.records] == ["push subscription gone, removing it"]
        assert len(send.calls) == 2

    def test_should_keep_a_device_on_a_passing_failure(
        self,
        sut: WebPushNotifier,
        send: FakeSend,
        subscriptions: InMemoryPushSubscriptions,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        send.errors[PHONE.endpoint] = WebPushException("busy", response=Response(503))

        asyncio.run(sut.notify(NOTE))

        assert subscriptions.all() == [PHONE, LAPTOP]
        assert [r.getMessage() for r in caplog.records] == [
            "push notification failed with status 503"
        ]
        assert len(send.calls) == 2

    def test_should_never_raise_to_the_session(
        self, sut: WebPushNotifier, send: FakeSend, caplog: pytest.LogCaptureFixture
    ) -> None:
        send.errors[PHONE.endpoint] = OSError("network down")

        with caplog.at_level(logging.ERROR):
            asyncio.run(sut.notify(NOTE))

        [record] = caplog.records
        assert (record.getMessage(), record.exc_info is not None) == (
            "push notification failed",
            True,
        )
        assert len(send.calls) == 2


class TestContact:
    @pytest.fixture
    def sut(self) -> str:
        return CONTACT

    def test_should_be_accepted_when_signing_a_push(self, sut: str) -> None:
        key = Vapid01()
        key.generate_keys()

        headers = key.sign({"sub": sut, "aud": "https://web.push.apple.com"})

        assert headers["Authorization"].startswith("WebPush ")
