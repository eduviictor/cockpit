from pathlib import Path

import pytest
from fakes import NOW

from cockpit.core.models import Account, Session, SessionStatus
from cockpit.storage.json_store import JsonSessionStore, default_path


def make_session(session_id: str = "s1") -> Session:
    return Session(
        id=session_id,
        title="t",
        cwd="/work",
        account=Account.WORK,
        status=SessionStatus.WAITING,
        claude_session_id="c1",
        created_at=NOW,
        updated_at=NOW,
    )


class TestDefaultPath:
    def test_should_use_xdg_data_home_when_set(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
        assert default_path() == tmp_path / "xdg" / "cockpit" / "sessions.json"

    @pytest.mark.parametrize("empty", [None, ""])
    def test_should_fall_back_to_local_share_when_xdg_unset_or_empty(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, empty: str | None
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        if empty is None:
            monkeypatch.delenv("XDG_DATA_HOME", raising=False)
        else:
            monkeypatch.setenv("XDG_DATA_HOME", empty)
        assert default_path() == tmp_path / ".local" / "share" / "cockpit" / "sessions.json"


class TestJsonSessionStore:
    @pytest.fixture
    def path(self, tmp_path: Path) -> Path:
        return tmp_path / "data" / "sessions.json"

    @pytest.fixture
    def sut(self, path: Path) -> JsonSessionStore:
        return JsonSessionStore(path)

    def test_should_load_empty_list_when_file_is_missing(self, sut: JsonSessionStore) -> None:
        assert sut.load() == []

    def test_should_round_trip_sessions_in_order(self, sut: JsonSessionStore) -> None:
        sessions = [make_session("b"), make_session("a")]
        sut.save(sessions)
        assert sut.load() == sessions

    def test_should_create_missing_parent_folders_on_save(
        self, sut: JsonSessionStore, path: Path
    ) -> None:
        sut.save([make_session()])
        assert path.is_file()

    def test_should_not_leave_tmp_file_behind(self, sut: JsonSessionStore, path: Path) -> None:
        path.parent.mkdir(parents=True)
        path.with_suffix(".tmp").write_text("stale")
        sut.save([make_session()])
        assert not path.with_suffix(".tmp").exists()
        assert [s.id for s in sut.load()] == ["s1"]

    def test_should_overwrite_previous_content(self, sut: JsonSessionStore) -> None:
        sut.save([make_session("old")])
        sut.save([make_session("new")])
        assert [s.id for s in sut.load()] == ["new"]

    def test_should_write_indented_json(self, sut: JsonSessionStore, path: Path) -> None:
        sut.save([make_session()])
        assert path.read_text().startswith('[\n  {\n    "id": "s1"')

    def test_should_save_empty_list(self, sut: JsonSessionStore) -> None:
        sut.save([make_session()])
        sut.save([])
        assert sut.load() == []
