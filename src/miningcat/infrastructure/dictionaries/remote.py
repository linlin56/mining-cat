"""Downloads the recommended dictionaries and word lists from where their makers publish them."""

import json
import re
import urllib.error
from collections.abc import Callable
from pathlib import Path

from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.domain.dictionary.recommended import Download
from miningcat.infrastructure import http

GITHUB_API = "https://api.github.com/repos/{}/releases/latest"


def _json(url: str) -> dict:
    try:
        data = json.loads(http.get(url, timeout=20))
    except urllib.error.HTTPError as exc:  # GitHub's hourly request limit answers 403, with its reason in a JSON body.
        try:
            reason = json.loads(exc.read()).get("message") or ""
        except ValueError, AttributeError:
            reason = ""
        raise DictionaryError(f"{url} answered {exc.code}{f' ({reason})' if reason else ''}: try again later.")
    except ValueError:
        raise DictionaryError(f"{url} didn't answer as expected: try again later.")
    return data if isinstance(data, dict) else {}


def resolve(download: Download) -> str:
    """The address of the file itself: a Yomitan index's downloadUrl, or the asset of a GitHub release."""
    if download.url:
        return download.url
    if download.index_url:
        url = _json(download.index_url).get("downloadUrl")
        if not url:
            raise DictionaryError("The dictionary's index gives no download address.")
        return str(url)
    if download.github:
        repository, pattern = download.github
        release = _json(GITHUB_API.format(repository))
        if "assets" not in release:  # This is an error, mostly GitHub's hourly request limit.
            message = release.get("message") or "no answer"
            raise DictionaryError(
                f"GitHub didn't give the latest release of {repository} ({message}): try again later."
            )
        for asset in release["assets"] or []:
            if re.match(pattern, str(asset.get("name") or "")):
                return str(asset["browser_download_url"])
        raise DictionaryError(f"The latest release of {repository} has no such file anymore.")
    raise DictionaryError("This source has no download address.")


def fetch(download: Download, target: Path, progress: Callable[[int, int], None] | None = None) -> None:
    """Writes the file to `target`: `progress(bytes read, total bytes or 0)` is called along the way."""
    http.download_to(resolve(download), target, timeout=60, progress=progress)
