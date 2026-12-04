"""Announce a release on Discord, through the webhook of a channel: its title, its link and its notes from CHANGELOG.md.

DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/... python3 .github/scripts/discord.py VERSION RELEASE_URL NOTES
python3 .github/scripts/discord.py --dry-run VERSION RELEASE_URL NOTES   # print the message, send nothing
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DESCRIPTION_LIMIT = 4096  # Discord's limit for the text of an embed
TIMEOUT_S = 15


def description(notes: str, release_url: str) -> str:
    """The notes as Discord shows them: "### Added" in bold, cut at a whole line when too long, with the link to the rest."""
    text = re.sub(r"(?m)^#{1,6} +(.+)$", r"**\1**", notes.strip())
    if len(text) <= DESCRIPTION_LIMIT:
        return text
    more = f"\n\n[… the full notes on GitHub]({release_url})"
    kept = []
    for line in text.split("\n"):
        if len("\n".join([*kept, line])) + len(more) > DESCRIPTION_LIMIT:
            break
        kept.append(line)
    return "\n".join(kept).rstrip() + more


def message(version: str, release_url: str, notes: str) -> dict:
    return {
        "embeds": [
            {"title": f"MiningCat {version}", "url": release_url, "description": description(notes, release_url)}
        ],
        "allowed_mentions": {"parse": []},  # an @everyone in the notes stays text
    }


def send(webhook_url: str, payload: dict) -> None:
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode(),
        # Discord refuses Python's default User-Agent.
        headers={"Content-Type": "application/json", "User-Agent": "MiningCat release workflow"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S):
        pass


def main() -> None:
    args = sys.argv[1:]
    dry_run = args[:1] == ["--dry-run"]
    if dry_run:
        args = args[1:]
    if len(args) != 3:
        sys.exit(__doc__)
    version, release_url, notes_file = args
    payload = message(version, release_url, Path(notes_file).read_text(encoding="utf-8"))
    if dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not webhook_url:
        sys.exit("DISCORD_WEBHOOK_URL isn't set.")
    try:
        send(webhook_url, payload)
    except urllib.error.HTTPError as exc:
        sys.exit(f"::warning::Discord refused the announcement ({exc.code}): {exc.read().decode(errors='replace')}")
    except OSError as exc:
        sys.exit(f"::warning::Discord can't be reached: {exc}")
    print(f"MiningCat {version} announced on Discord.")


if __name__ == "__main__":
    main()
