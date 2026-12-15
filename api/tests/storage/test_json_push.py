from pathlib import Path

import pytest

from cockpit.core.models import PushSubscription
from cockpit.storage.json_push import JsonPushSubscriptions


def sub(endpoint: str, auth: str = "a") -> PushSubscription:
    return PushSubscription(endpoint=endpoint, p256dh="k", auth=auth)


class TestJsonPushSubscriptions:
    @pytest.fixture
    def sut(self, tmp_path: Path) -> JsonPushSubscriptions:
        return JsonPushSubscriptions(tmp_path / "deep" / "push.json")

    def test_should_start_empty(self, sut: JsonPushSubscriptions) -> None:
        assert sut.all() == []

    def test_should_replace_the_same_device(self, sut: JsonPushSubscriptions) -> None:
        sut.add(sub("https://push/1"))
        sut.add(sub("https://push/2"))
        sut.add(sub("https://push/1", auth="new"))

        assert sut.all() == [sub("https://push/2"), sub("https://push/1", auth="new")]

    def test_should_remove_one_device(self, sut: JsonPushSubscriptions) -> None:
        sut.add(sub("https://push/1"))
        sut.add(sub("https://push/2"))
        sut.remove("https://push/1")

        assert sut.all() == [sub("https://push/2")]

    def test_should_survive_a_restart(self, sut: JsonPushSubscriptions, tmp_path: Path) -> None:
        sut.add(sub("https://push/1"))

        assert JsonPushSubscriptions(tmp_path / "deep" / "push.json").all() == [
            sub("https://push/1")
        ]
