import pytest
from fakes import NOW, FakeAgent, InMemoryStore

from cockpit.app.registry import SessionRegistry


@pytest.fixture(autouse=True)
def no_live_sessions_host(monkeypatch: pytest.MonkeyPatch) -> None:
    # A session run by the cockpit inherits the live host's socket: a test that finds it would
    # stop the user's real sessions (it did, on 07/12).
    monkeypatch.delenv("COCKPIT_HOST_SOCKET", raising=False)


# The acceptance tests' wiring; unit tests define their own.
@pytest.fixture
def agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture
def registry(agent: FakeAgent, store: InMemoryStore) -> SessionRegistry:
    return SessionRegistry(agent, store, lambda: NOW)
