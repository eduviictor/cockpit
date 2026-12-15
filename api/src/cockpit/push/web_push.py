import base64
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid01
from pywebpush import WebPushException, webpush_async

from cockpit.core.models import Notification
from cockpit.core.ports import PushSubscriptions

logger = logging.getLogger(__name__)

# The push service sends nothing back to this address; it only identifies the sender.
# py_vapid takes only a mailto: or a bare https origin; a path fails every signature.
CONTACT = "https://github.com"
# A "waiting for you" older than this is not worth a notification anymore.
TTL_SECONDS = 6 * 60 * 60
_GONE = (404, 410)

type Send = Callable[..., Awaitable[Any]]


def load_or_create_key(path: Path) -> Vapid01:
    """The server's VAPID key: created once, kept private, reused on every start."""
    if path.exists():
        return Vapid01.from_file(str(path))
    key = Vapid01()
    key.generate_keys()
    path.parent.mkdir(parents=True, exist_ok=True)
    key.save_key(str(path))
    path.chmod(0o600)
    return key


def public_key(key: Vapid01) -> str:
    """The applicationServerKey the browser needs to subscribe."""
    raw = key.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class WebPushNotifier:
    def __init__(
        self, subscriptions: PushSubscriptions, key: Vapid01, send: Send = webpush_async
    ) -> None:
        self._subscriptions = subscriptions
        self._key = key
        self._send = send

    async def notify(self, notification: Notification) -> None:
        data = notification.model_dump_json()
        for subscription in self._subscriptions.all():
            try:
                await self._send(
                    subscription_info={
                        "endpoint": subscription.endpoint,
                        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                    },
                    data=data,
                    vapid_private_key=self._key,
                    vapid_claims={"sub": CONTACT},
                    ttl=TTL_SECONDS,
                    headers={"Urgency": "high"},
                    timeout=10,
                )
            except WebPushException as error:
                if error.status_code in _GONE:
                    logger.info("push subscription gone, removing it")
                    self._subscriptions.remove(subscription.endpoint)
                    continue
                logger.warning("push notification failed with status %s", error.status_code)
            except Exception:
                # A notification never breaks the session that triggered it.
                logger.exception("push notification failed")
