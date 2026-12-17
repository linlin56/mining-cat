from zhuyin_converter import numbered_pinyin

from miningcat.application.mining import segmentation
from miningcat.application.mining.preferences import reading_system, taiwan_readings_apply
from miningcat.domain.segmentation.lexicon import match
from miningcat.domain.sentence_readings.card_sentence import bracketed, display_pinyin, han_readings, plain_sentence
from miningcat.domain.sentence_readings.context_rules import Context, choose_reading
from miningcat.domain.sentence_readings.senses import reading_weight
from miningcat.domain.text.taiwan_readings import taiwan_reading
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries

# The languages whose sentences get readings.
LANGUAGES = {"zh"}


def _candidates(language: str, headwords: list[str]) -> dict[str, list[dict]]:
    """{headword: [{pinyin, weight}]}: the readings the user's dictionaries give each word, in their order,
    weight being the number of senses that make the reading likely for the word said alone."""
    found: dict[str, dict[str, dict]] = {}
    with database.session() as conn:
        for expression, reading, glossary in DictionaryQueries(conn).readings(language, headwords):
            pinyin = numbered_pinyin(reading or "")
            if not pinyin:
                continue
            candidate = found.setdefault(expression, {}).setdefault(pinyin, {"pinyin": pinyin, "weight": 0})
            candidate["weight"] += reading_weight(glossary)
    return {headword: list(readings.values()) for headword, readings in found.items()}


def annotate(language: str, sentence_html: str, word_reading: str = "") -> dict:
    """The words of a card's sentence with their readings: {"text", "tokens": [{start, end, text, pinyin,
    choices: [{pinyin, display}], target}], "field"}. The bold part of the sentence is the card's word, read
    `word_reading` when given. "field" is the sentence with its readings in brackets."""
    text, bold = plain_sentence(sentence_html or "")
    if language not in LANGUAGES or not text.strip():
        return {"text": text, "tokens": [], "field": ""}
    lex = segmentation.lexicon(language)
    pieces = [(0, bold[0]), bold, (bold[1], len(text))] if bold else [(0, len(text))]
    tokens: list[dict] = []
    for piece_start, piece_end in pieces:
        if piece_start >= piece_end:
            continue
        if (piece_start, piece_end) == bold:
            word = text[piece_start:piece_end].strip()
            lead = len(text[piece_start:piece_end]) - len(text[piece_start:piece_end].lstrip())
            headword = match(lex, word) or word
            tokens.append(
                {
                    "start": piece_start + lead,
                    "end": piece_start + lead + len(word),
                    "text": word,
                    "headword": headword,
                    "target": True,
                }
            )
            continue
        for start, length, headword in segmentation.segment(language, text[piece_start:piece_end]):
            tokens.append(
                {
                    "start": piece_start + start,
                    "end": piece_start + start + length,
                    "text": text[piece_start + start : piece_start + start + length],
                    "headword": headword,
                    "target": False,
                }
            )

    candidates = _candidates(language, [token_data["headword"] for token_data in tokens])
    system = reading_system(language)
    taiwan = taiwan_readings_apply(language)
    target_pinyin = numbered_pinyin(word_reading)
    for index, token in enumerate(tokens):
        options = candidates.get(token["headword"], [])
        # The card's reading wins, then the forced Taiwan reading of MiningCat's list, then the dictionaries'.
        forced = (
            target_pinyin if token["target"] and target_pinyin else taiwan_reading(token["headword"]) if taiwan else ""
        )
        if forced:
            token["pinyin"] = forced
            if forced not in [option["pinyin"] for option in options]:
                options = [{"pinyin": forced, "weight": 0}, *options]
        elif options:
            token["pinyin"] = choose_reading(options, token["headword"], Context(tokens, index))
        else:
            token["pinyin"] = ""
        token["choices"] = [option["pinyin"] for option in options]
        del token["headword"]
    tokens = [part for token in tokens for part in _han_parts(token)]
    for token in tokens:
        token["choices"] = [
            {"pinyin": choice, "display": display_pinyin(choice, system)} for choice in token["choices"]
        ]
    return {"text": text, "tokens": tokens, "field": bracketed(text, tokens)}


def _han_parts(token: dict) -> list[dict]:
    """A token split into its Chinese characters, read, and the rest (letters, digits), not read: A has no reading,
    AA制 is AA and 制[zhi4] (see han_readings). Each part keeps the readings that can be its own."""
    parts = han_readings(token["text"], token["pinyin"])
    choices = [han_readings(token["text"], choice) for choice in token["choices"]]
    split, start = [], token["start"]
    for index, (text, pinyin) in enumerate(parts):
        own = (
            [choice[index][1] for choice in choices if len(choice) == len(parts) and choice[index][1]] if pinyin else []
        )
        split.append(
            {
                **token,
                "start": start,
                "end": start + len(text),
                "text": text,
                "pinyin": pinyin,
                "choices": list(dict.fromkeys(own)),
            }
        )
        start += len(text)
    return split
