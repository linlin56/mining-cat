import json
from collections.abc import Callable
from pathlib import Path

from miningcat.application import activity
from miningcat.application.mining import segmentation
from miningcat.application.mining.frequency import Ranker
from miningcat.domain.text.sentences import sentence_spans


def profile(language: str, texts: list[str], whole: bool = False) -> dict:
    """What evaluate() needs of some texts, independent of the word statuses (so it can be cached):
    {"words": [headword], "counts": [occurrences], "sentences": [[word index, ...]]}.
    `whole`: each text is one sentence (a subtitle line), instead of being split into sentences."""
    words: list[str] = []
    index: dict[str, int] = {}
    counts: list[int] = []
    sentences: list[list[int]] = []
    for text in texts:
        tokens = segmentation.segment(language, text)
        spans = [(0, len(text))] if whole else sentence_spans(text)
        position = 0
        for _start, end in spans:
            members: list[int] = []
            while position < len(tokens) and tokens[position][0] < end:
                headword = tokens[position][2]
                position += 1
                if headword is None:
                    continue
                if headword not in index:
                    index[headword] = len(words)
                    words.append(headword)
                    counts.append(0)
                word_index = index[headword]
                counts[word_index] += 1
                if word_index not in members:
                    members.append(word_index)
            if members:
                sentences.append(members)
    return {"words": words, "counts": counts, "sentences": sentences}


def evaluate(language: str, data: dict) -> dict:
    """Comprehension of a profile() with the current word statuses."""
    info = segmentation.statuses(language, data["words"])
    status = [info[headword]["status"] for headword in data["words"]]
    form = [info[headword]["form"] for headword in data["words"]]
    totals = {"known": 0, "learning": 0, "new": 0}
    for word_index, count in enumerate(data["counts"]):
        if status[word_index] in totals:
            totals[status[word_index]] += count
    ranker = Ranker(language)
    i1 = recommended = 0
    for members in data["sentences"]:
        missing = {form[word_index]: word_index for word_index in members if status[word_index] in ("new", "learning")}
        if len(missing) == 1:
            word_index = next(iter(missing.values()))
            if status[word_index] == "new":
                i1 += 1
                recommended += ranker.frequent(data["words"][word_index], form[word_index])
    total = sum(totals.values())
    return {
        **totals,
        "total": total,
        "percent": round(100 * totals["known"] / total, 1) if total else None,
        "unique_new": len({form[word_index] for word_index, word_status in enumerate(status) if word_status == "new"}),
        "sentences": len(data["sentences"]),
        "i1": i1,  # These are sentences with one new word, frequent or not.
        "recommended": recommended,
        "frequency": ranker.frontier,
    }


def signature(language: str) -> list:
    """Changes when the dictionaries of the language change: a cached profile is then made again."""
    return [list(part) if isinstance(part, tuple) else part for part in segmentation.lexicon(language).signature]


def cached(path: Path, language: str, version, texts: Callable[[], list[str]], whole: bool = False) -> dict:
    """evaluate() of the profile of `texts()`, made once and kept in `path` until the dictionaries or `version`
    (e.g. which subtitles) change."""
    key = {"language": language, "signature": signature(language), "version": version, "whole": whole}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        saved = None
    if not isinstance(saved, dict) or saved.get("key") != key:
        saved = {"key": key, "profile": profile(language, texts(), whole)}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    result = evaluate(language, saved["profile"])
    if result.get("percent") is not None:
        activity.record("comprehension", language, str(int(result["percent"])), once=True)
    return result
