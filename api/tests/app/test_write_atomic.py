import os
from pathlib import Path

import pytest

from cockpit.app.agent_files import write_atomic
from cockpit.core.errors import InvalidSettingsError


class TestWriteAtomic:
    def test_should_create_missing_parent_folders(self, tmp_path: Path) -> None:
        target = tmp_path / "a" / "b" / "file.json"

        write_atomic(target, b"x")

        assert target.read_bytes() == b"x"

    def test_should_accept_an_existing_parent_folder(self, tmp_path: Path) -> None:
        write_atomic(tmp_path / "file", b"1")
        write_atomic(tmp_path / "file", b"2")

        assert (tmp_path / "file").read_bytes() == b"2"

    def test_should_stage_the_temporary_file_beside_the_target_with_tmp_suffix(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[str] = []
        real = os.replace

        def spy(src: str | Path, dst: str | Path) -> None:
            seen.append(str(src))
            real(src, dst)

        monkeypatch.setattr(Path, "replace", lambda self, dst: spy(self, dst))

        write_atomic(tmp_path / "file", b"x")

        assert Path(seen[0]).parent == tmp_path
        assert seen[0].endswith(".tmp")

    def test_should_remove_the_temporary_file_when_the_write_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(self: Path, _target: object) -> None:
            raise PermissionError("denied")

        monkeypatch.setattr(Path, "replace", boom)

        with pytest.raises(PermissionError):
            write_atomic(tmp_path / "file", b"x")

        assert list(tmp_path.iterdir()) == []

    def test_should_propagate_the_error_even_if_cleanup_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(self: Path, _target: object) -> None:
            raise PermissionError("denied")

        def no_unlink(self: Path) -> None:
            raise PermissionError("no cleanup")

        monkeypatch.setattr(Path, "replace", boom)
        monkeypatch.setattr(Path, "unlink", no_unlink)

        with pytest.raises(PermissionError, match="denied"):
            write_atomic(tmp_path / "file", b"x")


class TestInvalidSettingsError:
    def test_should_carry_the_field_as_message_and_body(self) -> None:
        error = InvalidSettingsError("a.b")

        assert (str(error), error.field, error.body()) == (
            "a.b",
            "a.b",
            {"error": "invalid_settings", "field": "a.b"},
        )
