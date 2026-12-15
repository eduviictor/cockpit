from datetime import UTC, datetime
from pathlib import Path

import pytest
from fakes import FakeAgent, InMemoryStore

from cockpit.app.read_artifact import ReadArtifact
from cockpit.app.registry import SessionRegistry
from cockpit.core.errors import ArtifactNotFoundError, SessionNotFoundError
from cockpit.core.models import Account, Session, SessionStatus

AT = datetime(2026, 12, 15, tzinfo=UTC)
PAGE = b"<!doctype html><p>oi</p>"


class TestReadArtifact:
    @pytest.fixture
    def folder(self, tmp_path: Path) -> Path:
        folder = tmp_path / "repo"
        folder.mkdir()
        (folder / "preview").mkdir()
        (folder / "preview" / "index.html").write_bytes(PAGE)
        (tmp_path / "outside.html").write_bytes(b"secret")
        return folder

    @pytest.fixture
    def sut(self, folder: Path) -> ReadArtifact:
        session = Session(
            id="a",
            title="a",
            cwd=str(folder),
            account=Account.PERSONAL,
            status=SessionStatus.PAUSED,
            created_at=AT,
            updated_at=AT,
        )
        return ReadArtifact(SessionRegistry(FakeAgent(), InMemoryStore([session]), lambda: AT))

    def test_should_read_a_page_inside_the_session_folder(
        self, sut: ReadArtifact, folder: Path
    ) -> None:
        assert sut("a", str(folder / "preview" / "index.html")) == PAGE

    def test_should_read_a_path_relative_to_the_session_folder(self, sut: ReadArtifact) -> None:
        assert sut("a", "preview/index.html") == PAGE

    @pytest.mark.parametrize(
        "path", ["../outside.html", "preview/../../outside.html", "/etc/hostname.html"]
    )
    def test_should_refuse_a_path_outside_the_folder(self, sut: ReadArtifact, path: str) -> None:
        with pytest.raises(ArtifactNotFoundError):
            sut("a", path)

    def test_should_refuse_a_link_that_points_outside(
        self, sut: ReadArtifact, folder: Path
    ) -> None:
        (folder / "link.html").symlink_to(folder.parent / "outside.html")

        with pytest.raises(ArtifactNotFoundError):
            sut("a", "link.html")

    def test_should_refuse_a_file_that_is_not_html(self, sut: ReadArtifact, folder: Path) -> None:
        (folder / "notes.txt").write_text("x")

        with pytest.raises(ArtifactNotFoundError):
            sut("a", "notes.txt")

    def test_should_refuse_a_missing_file(self, sut: ReadArtifact) -> None:
        with pytest.raises(ArtifactNotFoundError):
            sut("a", "missing.html")

    def test_should_refuse_a_folder_named_like_a_page(
        self, sut: ReadArtifact, folder: Path
    ) -> None:
        (folder / "dir.html").mkdir()

        with pytest.raises(ArtifactNotFoundError):
            sut("a", "dir.html")

    def test_should_read_a_page_right_at_the_limit(self, sut: ReadArtifact, folder: Path) -> None:
        (folder / "big.html").write_bytes(b"x" * (10 * 1024 * 1024))

        assert len(sut("a", "big.html")) == 10 * 1024 * 1024

    def test_should_refuse_a_page_over_the_limit(self, sut: ReadArtifact, folder: Path) -> None:
        (folder / "big.html").write_bytes(b"x" * (10 * 1024 * 1024 + 1))

        with pytest.raises(ArtifactNotFoundError):
            sut("a", "big.html")

    @pytest.mark.parametrize("path", ["a\x00.html", "a" * 300 + ".html"])
    def test_should_refuse_a_path_the_disk_cannot_take(self, sut: ReadArtifact, path: str) -> None:
        with pytest.raises(ArtifactNotFoundError):
            sut("a", path)

    def test_should_refuse_a_page_it_may_not_read(self, sut: ReadArtifact, folder: Path) -> None:
        page = folder / "locked.html"
        page.write_text("x")
        page.chmod(0)

        with pytest.raises(ArtifactNotFoundError):
            sut("a", "locked.html")

    def test_should_refuse_an_unknown_session(self, sut: ReadArtifact) -> None:
        with pytest.raises(SessionNotFoundError):
            sut("nope", "preview/index.html")
