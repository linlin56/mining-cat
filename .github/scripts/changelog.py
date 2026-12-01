"""Read or stamp the "## Unreleased" section of CHANGELOG.md.

    python3 .github/scripts/changelog.py extract         # print the release notes
    python3 .github/scripts/changelog.py stamp VERSION   # move them under "## VERSION"
"""

import re
import sys
from pathlib import Path

CHANGELOG = Path("CHANGELOG.md")
UNRELEASED = re.compile(r"^## +\[?Unreleased\]?[ \t]*$", re.MULTILINE | re.IGNORECASE)
NEXT_RELEASE = re.compile(r"^## ", re.MULTILINE)
EMPTY_SECTIONS = "## Unreleased\n\n### Added\n\n### Changed\n\n### Fixed\n\n"


def locate(text):
    match = UNRELEASED.search(text)
    if not match:
        sys.exit("CHANGELOG.md has no '## Unreleased' section.")
    following = NEXT_RELEASE.search(text, match.end())
    end = following.start() if following else len(text)
    return match.start(), match.end(), end


def drop_empty_headings(body):
    """Remove '### Added' etc. when nothing is listed under them."""
    blocks = re.split(r"(?m)^(?=### )", body)
    kept = [b.strip() for b in blocks if b.strip() and (not b.startswith("### ") or "\n" in b.strip())]
    return "\n\n".join(kept)


def unreleased_body():
    text = CHANGELOG.read_text(encoding="utf-8")
    _, start, end = locate(text)
    body = drop_empty_headings(text[start:end])
    if not re.search(r"(?m)^\s*[-*] ", body):
        sys.exit("Nothing is listed under '## Unreleased' in CHANGELOG.md: add entries before releasing.")
    return text, body


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in {"extract", "stamp"}:
        sys.exit(__doc__)
    text, body = unreleased_body()
    if sys.argv[1] == "extract":
        print(body)
        return
    if len(sys.argv) != 3:
        sys.exit("Usage: changelog.py stamp VERSION")
    head, _, end = locate(text)
    stamped = f"{EMPTY_SECTIONS}## {sys.argv[2]}\n\n{body}\n\n"
    CHANGELOG.write_text(text[:head] + stamped + text[end:].lstrip("\n"), encoding="utf-8")


if __name__ == "__main__":
    main()
