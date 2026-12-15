from cockpit.core.ports import PushSubscriptions


class UnsubscribePush:
    def __init__(self, subscriptions: PushSubscriptions) -> None:
        self._subscriptions = subscriptions

    def __call__(self, endpoint: str) -> None:
        self._subscriptions.remove(endpoint)
