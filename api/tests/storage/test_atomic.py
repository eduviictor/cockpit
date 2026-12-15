from pathlib import Path

from cockpit.storage.atomic import write_atomic


class TestWriteAtomic:
    def test_should_create_folders_and_leave_no_temp_file(self, tmp_path: Path) -> None:
        path = tmp_path / "a" / "b" / "push.json"

        write_atomic(path, b"[]")
        write_atomic(path, b"[1]")

        assert path.read_bytes() == b"[1]"
        assert sorted(p.name for p in path.parent.iterdir()) == ["push.json"]
