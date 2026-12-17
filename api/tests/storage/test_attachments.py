from pathlib import Path

import pytest

from cockpit.storage.attachments import FolderAttachments, safe_name


@pytest.fixture
def sut(tmp_path: Path) -> FolderAttachments:
    return FolderAttachments(tmp_path / "anexos")


class TestFolderAttachments:
    def test_should_create_a_private_root_up_front(self, sut: FolderAttachments) -> None:
        assert sut.root.is_dir()
        assert sut.root.stat().st_mode & 0o777 == 0o700

    def test_should_save_under_the_session(self, sut: FolderAttachments) -> None:
        saved = sut.save("s1", "relatório.pdf", b"%PDF")
        path = Path(saved.path)
        assert (saved.name, path.read_bytes()) == ("relatório.pdf", b"%PDF")
        assert path.parent.parent == sut.root / "s1"
        assert path.parent.stat().st_mode & 0o777 == 0o700

    def test_should_delete_only_the_session_folder(self, sut: FolderAttachments) -> None:
        sut.save("s1", "a.csv", b"1")
        kept = Path(sut.save("s2", "a.csv", b"2").path)
        sut.delete("s1")
        assert not (sut.root / "s1").exists()
        assert kept.read_bytes() == b"2"

    def test_should_take_a_session_with_no_files(self, sut: FolderAttachments) -> None:
        sut.delete("nada")
        assert sut.root.is_dir()

    @pytest.mark.parametrize("bad", ["", ".", "..", "../x", "a/b"])
    def test_should_refuse_an_id_that_is_a_path(self, sut: FolderAttachments, bad: str) -> None:
        with pytest.raises(ValueError, match="not a session id"):
            sut.delete(bad)

    def test_should_keep_two_files_with_the_same_name(self, sut: FolderAttachments) -> None:
        first, second = sut.save("s1", "a.csv", b"1"), sut.save("s1", "a.csv", b"2")
        assert first.path != second.path
        assert [Path(f.path).read_bytes() for f in (first, second)] == [b"1", b"2"]

    def test_should_keep_a_name_inside_its_folder(self, sut: FolderAttachments) -> None:
        saved = sut.save("s1", "../../etc/passwd", b"x")
        assert Path(saved.path).resolve().is_relative_to(sut.root.resolve())


class TestSafeName:
    @pytest.mark.parametrize(
        ("name", "safe"),
        [
            ("nota.txt", "nota.txt"),
            ("../x.txt", ".._x.txt"),
            ("a\\b.txt", "a_b.txt"),
            ("a\x00b", "a_b"),
            ("  ", "anexo"),
            (".", "anexo"),
            ("..", "anexo"),
        ],
    )
    def test_should_clean_the_name(self, name: str, safe: str) -> None:
        assert safe_name(name) == safe

    def test_should_cut_a_long_name_and_keep_its_extension(self) -> None:
        safe = safe_name("ação" * 60 + ".xlsx")
        assert safe.endswith(".xlsx")
        assert len(safe.encode()) <= 200
        assert safe.startswith("açãoação")

    def test_should_cut_a_name_whose_extension_is_too_long(self) -> None:
        safe = safe_name("a." + "b" * 300)
        assert safe == ("a." + "b" * 300)[:200]

    def test_should_keep_a_name_that_fits(self) -> None:
        name = "x" * 196 + ".pdf"
        assert safe_name(name) == name

    def test_should_save_a_name_too_long_for_the_disk(self, tmp_path: Path) -> None:
        saved = FolderAttachments(tmp_path).save("s1", "😀" * 150 + ".pdf", b"x")
        assert Path(saved.path).read_bytes() == b"x"
