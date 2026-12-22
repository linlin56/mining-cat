import json
import uuid
from pathlib import Path


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return default


def write_json(path: Path, data) -> None:
    """Writes the file atomically: a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Each write has its own temporary file, because two threads can save the same file at once.
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
