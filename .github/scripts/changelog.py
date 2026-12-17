"""Read or stamp the "## Unreleased" section of CHANGELOG.md, or read the section of a released version.

python3 .github/scripts/changelog.py extract           # print the release notes
python3 .github/scripts/changelog.py stamp VERSION     # move them under "## VERSION"
python3 .github/scripts/changelog.py section VERSION   # print the notes of a released version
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
    kept = [
        block.strip() for block in blocks if block.strip() and (not block.startswith("### ") or "\n" in block.strip())
    ]
    return "\n\n".join(kept)


def unreleased_body():
    text = CHANGELOG.read_text(encoding="utf-8")
    _, start, end = locate(text)
    body = drop_empty_headings(text[start:end])
    if not re.search(r"(?m)^\s*[-*] ", body):
        sys.exit("Nothing is listed under '## Unreleased' in CHANGELOG.md: add entries before releasing.")
    return text, body


def section(version):
    """The notes under "## VERSION (date)", the heading that stamp wrote: what announce.yml posts on Discord."""
    text = CHANGELOG.read_text(encoding="utf-8")
    # The version alone or followed by its date: 0.4.0 finds "## 0.4.0 (2026-12-04)", not "## 0.4.01".
    match = re.search(rf"^## +{re.escape(version)}(?: .*)?$", text, re.MULTILINE)
    if not match:
        sys.exit(f"CHANGELOG.md has no '## {version}' section.")
    # Up to the next version's heading, or the end of the file for the oldest one.
    following = NEXT_RELEASE.search(text, match.end())
    return drop_empty_headings(text[match.end() : following.start() if following else len(text)])


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in {"extract", "stamp", "section"}:
        sys.exit(__doc__)
    if sys.argv[1] == "section":
        if len(sys.argv) != 3:
            sys.exit("Usage: changelog.py section VERSION")
        print(section(sys.argv[2]))
        return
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
