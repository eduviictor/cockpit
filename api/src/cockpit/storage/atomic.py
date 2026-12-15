from pathlib import Path


def write_atomic(path: Path, data: bytes) -> None:
    """A reader never sees half a file: write beside it, then swap."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
