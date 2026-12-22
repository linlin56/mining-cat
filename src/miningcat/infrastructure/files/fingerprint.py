import hashlib
from pathlib import Path

# Hashing a whole movie or audiobook would take too long, so its first and last bytes are enough with its size.
FINGERPRINT_BYTES = 4 * 1024 * 1024


def fingerprint(path: Path) -> str:
    """An id of the file's content, whatever its name and its folder."""
    size = path.stat().st_size
    digest = hashlib.sha256(str(size).encode())
    with path.open("rb") as file:
        digest.update(file.read(FINGERPRINT_BYTES))
        if size > FINGERPRINT_BYTES:
            file.seek(max(FINGERPRINT_BYTES, size - FINGERPRINT_BYTES))
            digest.update(file.read())
    return digest.hexdigest()[:16]
