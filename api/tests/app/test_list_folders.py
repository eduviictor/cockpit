from pathlib import Path

import pytest

from cockpit.app.list_folders import ListFolders
from cockpit.core.errors import InvalidFolderError
from cockpit.core.models import FolderListing


@pytest.fixture
def home(tmp_path: Path) -> Path:
    for name in ("dev/cockpit", "dev/Agenda", "dev/web", "Documents", ".cache"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "dev" / "notes.md").write_text("")
    return tmp_path


@pytest.fixture
def sut(home: Path) -> ListFolders:
    return ListFolders(home)


class TestListFolders:
    def test_should_start_at_home_without_hidden_folders(
        self, sut: ListFolders, home: Path
    ) -> None:
        assert sut() == FolderListing(path=str(home), folders=["dev", "Documents"])

    def test_should_list_subfolders_sorted_and_point_up(self, sut: ListFolders, home: Path) -> None:
        assert sut(str(home / "dev")) == FolderListing(
            path=str(home / "dev"), parent=str(home), folders=["Agenda", "cockpit", "web"]
        )

    def test_should_resolve_dots_inside_home(self, sut: ListFolders, home: Path) -> None:
        assert sut(str(home / "dev" / "web" / "..")).path == str(home / "dev")

    @pytest.mark.parametrize("path", ["/", "..", "dev/../.."])
    def test_should_refuse_folders_outside_home(
        self, sut: ListFolders, home: Path, path: str
    ) -> None:
        with pytest.raises(InvalidFolderError):
            sut(str(home / path) if not path.startswith("/") else path)

    def test_should_refuse_a_file_or_a_missing_folder(self, sut: ListFolders, home: Path) -> None:
        for path in (home / "dev" / "notes.md", home / "nope"):
            with pytest.raises(InvalidFolderError, match=path.name):
                sut(str(path))

    def test_should_refuse_a_link_that_leaves_home(
        self, sut: ListFolders, home: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        outside = tmp_path_factory.mktemp("outside")
        (home / "escape").symlink_to(outside)
        with pytest.raises(InvalidFolderError):
            sut(str(home / "escape"))

    def test_should_refuse_a_folder_it_cannot_read(self, sut: ListFolders, home: Path) -> None:
        locked = home / "locked"
        locked.mkdir(mode=0o000)
        try:
            with pytest.raises(InvalidFolderError, match="locked"):
                sut(str(locked))
        finally:
            locked.chmod(0o755)

    def test_should_cap_a_huge_folder(
        self, sut: ListFolders, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("cockpit.app.list_folders._LIMIT", 2)
        assert sut(str(home / "dev")).folders == ["Agenda", "cockpit"]
