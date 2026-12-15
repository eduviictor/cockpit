from cockpit.core.models import PushSubscription
from cockpit.core.ports import PushSubscriptions


class SubscribePush:
    def __init__(self, subscriptions: PushSubscriptions) -> None:
        self._subscriptions = subscriptions

    def __call__(self, subscription: PushSubscription) -> None:
        self._subscriptions.add(subscription)
