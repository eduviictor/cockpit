import logging
import time

import pytest
from fakes import NOW, FakeAgent, InMemoryStore
from fastapi.testclient import TestClient

from cockpit.app.registry import SessionRegistry
from cockpit.server.app import create_app


class TestDiscoveryLoop:
    def test_should_keep_discovering_after_a_failure(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        calls: list[int] = []

        async def discover() -> None:
            calls.append(len(calls))
            if len(calls) == 1:
                raise OSError("disk")

        registry = SessionRegistry(FakeAgent(), InMemoryStore(), lambda: NOW)
        app = create_app(registry, discover, every=0.01)

        with caplog.at_level(logging.INFO), TestClient(app):
            for _ in range(100):
                if len(calls) >= 2:
                    break
                time.sleep(0.01)

        assert len(calls) >= 2
        assert ("ERROR", "session discovery failed") in [
            (r.levelname, r.getMessage()) for r in caplog.records if r.exc_info
        ]

    def test_should_discover_every_ten_seconds_by_default(self) -> None:
        import inspect

        assert inspect.signature(create_app).parameters["every"].default == 10
