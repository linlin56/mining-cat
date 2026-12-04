import re

_HEADER = re.compile(r"^\s*【[^】\n]*】\s*(?:\[\d+\]\s*)?")
_NUMBER = re.compile(r"^\d{1,3}\s*[。.．、](?!\d)\s*")
_SUB_NUMBER = re.compile(r"^[(（]\d{1,3}[)）]\s*")
_EXAMPLE_LINE = re.compile(r"^例\s*[:：]\s*")
_INLINE_EXAMPLES = re.compile(r"\s*\[例\]\s*")
_EXAMPLE_SEPARATOR = re.compile(r"\s*[︱│∣｜|]\s*")
_TONE_MARK = re.compile(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]")
_READING_LINE = re.compile(r"^[a-zA-Züāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜɡ' ]{1,30}$")
# A part of speech or register written before a sense: "連詞。", "〈書〉", and the 兩岸詞典 marks of Taiwan (▲) and
# China (★) usage.
_PART_OF_SPEECH = re.compile(r"^(名詞|動詞|形容詞|副詞|連詞|介詞|量詞|助詞|嘆詞|歎詞|代詞|數詞|助動詞|擬聲詞)[。：:]\s*")
_REGISTER = re.compile(r"^〈([^〉]{1,4})〉\s*")
_REGION_MARKS = {"▲": "Taiwan", "★": "China"}


def looks_structured(text: str) -> bool:
    return bool("\n" in text.strip() or _HEADER.match(text) or _NUMBER.match(text.strip()) or "[例]" in text
                or _EXAMPLE_LINE.search(text))


def _is_reading(line: str) -> bool:
    return bool(_READING_LINE.match(line) and _TONE_MARK.search(line))


def _examples(text: str, expression: str) -> list[dict]:
    """[例]美～│完～│花～月圓。 -> 美好, 完好, 花好月圓: the ～ stands for the word."""
    return [{"text": e.replace("～", expression)} for e in _EXAMPLE_SEPARATOR.split(text.strip().rstrip("。"))
            if e.strip()]


def _sense(text: str, expression: str) -> dict:
    tags = []
    while True:
        text = text.strip()
        if text[:1] in _REGION_MARKS:
            tags.append(_REGION_MARKS[text[0]])
            text = text[1:]
        elif m := _PART_OF_SPEECH.match(text) or _REGISTER.match(text):
            tags.append(m.group(1))
            text = text[m.end():]
        else:
            break
    text, *parts = _INLINE_EXAMPLES.split(text)
    return {"text": text.strip(), "tags": tags, "examples": [e for p in parts for e in _examples(p, expression)],
            "subs": []}


def split_senses(text: str, expression: str) -> dict | None:
    """The senses of a definition written as one text, or None when it's a plain gloss ("to walk")."""
    if not looks_structured(text):
        return None
    text = _HEADER.sub("", text, count=1)
    senses: list[dict] = []
    examples: list[dict] = []
    last = None  # the sense or example a continuation line belongs to
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if m := _EXAMPLE_LINE.match(line):
            last = {"text": line[m.end():].strip()}
            examples.append(last)
        elif _is_reading(line):
            senses.append({"reading": line.replace("ɡ", "g")})
            last = None
        elif m := _SUB_NUMBER.match(line):
            last = _sense(line[m.end():], expression)
            parent = next((s for s in reversed(senses) if "text" in s), None)
            (parent["subs"] if parent else senses).append(last)
        elif m := _NUMBER.match(line):
            last = _sense(line[m.end():], expression)
            senses.append(last)
        elif last is not None and "translation" not in last and "tags" not in last:
            last["translation"] = line  # the line under an example translates it
        else:
            last = _sense(line, expression)
            senses.append(last)
    return {"type": "senses", "senses": senses, "examples": examples}


def structure(glossary: list, expression: str) -> list:
    """The glossary of a dictionary row, its block texts split into senses. Structured content is split by role: its
    examples go to a senses item of their own (the popup's Examples block), its source (words.hk's link) and its notes
    (kaikki's etymology) to an item with "role": "source" or "notes", and its parts in different languages (words.hk's
    Cantonese explanation and English translation) to an item each, with their "lang"."""
    out = []
    for item in glossary:
        if isinstance(item, str):
            out.append(split_senses(item, expression) or item)
            continue
        if not (isinstance(item, dict) and item.get("type") == "structured-content"):
            out.append(item)
            continue
        taken: dict[str, list] = {"examples": [], "notes": [], "source": []}
        content = _take(_without_headword(item.get("content"), expression), taken)
        if not _empty(content):  # else all of it was examples, notes or source
            for lang, part in _by_language(content):
                out.append({**item, "content": part, **({"lang": lang} if lang else {})})
        for role in ("notes", "source"):
            if taken[role]:
                out.append({"type": "structured-content", "content": taken[role], "role": role})
        examples = [x for x in taken["examples"] if x["text"]]
        if examples:
            out.append({"type": "senses", "senses": [], "examples": examples})
    return out


def node_text(node) -> str:
    if isinstance(node, (str, int, float)):
        return str(node)
    if isinstance(node, list):
        return "".join(node_text(n) for n in node)
    if isinstance(node, dict):
        return node_text(node.get("content"))
    return ""


def plain_text(node) -> str:
    """The text of structured content without its ruby readings: 你(nei5)好(hou2) is 你好."""
    if isinstance(node, (str, int, float)):
        return str(node)
    if isinstance(node, list):
        return "".join(plain_text(n) for n in node)
    if isinstance(node, dict) and node.get("tag") not in ("rt", "rp"):
        return plain_text(node.get("content"))
    return ""


def _marker(node) -> dict:
    data = node.get("data") if isinstance(node, dict) else None
    return data if isinstance(data, dict) else {}


# The roles of structured content's nodes, from the values of their "data" attributes, whatever the key: words.hk
# writes {"wordshk": "example"}, Jitendex and kaikki's Wiktionary dictionaries {"content": "example-sentence"} (the
# sentence in "example-sentence-a", its translation in "example-sentence-b"). A dictionary marking its parts with other
# values is shown as it is.
ROLES = {
    "example": "example", "example-sentence": "example",
    # a box of examples, its examples taken and the rest dropped: words.hk's (with its "例句" header), kaikki's
    # <details> (with its "2 examples" summary)
    "examples": "examples", "details-entry-examples": "examples",
    "attribution": "source", "backlink": "source",  # the link to the entry on the dictionary's site
    # what isn't a definition: kaikki's grammar, etymology and morphemes, Jitendex's table of spellings and readings
    "details-entry-Grammar": "notes", "details-entry-Etymology": "notes", "details-entry-Morphemes": "notes",
    "forms": "notes",
}


def _role(node) -> str | None:
    return next((ROLES[v] for v in _marker(node).values() if isinstance(v, str) and v in ROLES), None)


def _find(node, wanted):
    if isinstance(node, list):
        return next((found for n in node if (found := _find(n, wanted)) is not None), None)
    if isinstance(node, dict):
        return node if wanted(node) else _find(node.get("content"), wanted)
    return None


def _lang_nodes(node, found: list) -> list:
    """The outermost nodes of `node`'s content that tell their language."""
    for child in node if isinstance(node, list) else [node]:
        if isinstance(child, list):
            _lang_nodes(child, found)
        elif isinstance(child, dict):
            if isinstance(child.get("lang"), str):
                found.append(child)
            else:
                _lang_nodes(child.get("content"), found)
    return found


def _example(node: dict) -> dict:
    """{"text", "translation"} of an example node."""
    if "example-sentence" in _marker(node).values():
        part = lambda name: plain_text(_find(node, lambda n: name in _marker(n).values()))
        text, translation = part("example-sentence-a"), part("example-sentence-b")
    else:  # the sentence in the word's language, then its translations (words.hk: Cantonese, then English)
        parts = _lang_nodes(node.get("content"), [])
        if not parts:
            text, translation = plain_text(node), ""
        else:
            rest = parts[1:]
            english = [p for p in rest if p["lang"] == "en"]
            text = plain_text(parts[0])
            translation = " / ".join(plain_text(p).strip() for p in english or rest if plain_text(p).strip())
    example = {"text": text.strip()}
    if translation.strip():
        example["translation"] = translation.strip()
    return example


def _take(node, taken: dict):
    """`node` without its examples, notes and source, which go to `taken`. None when `node` itself was one of them."""
    if isinstance(node, list):
        return [kept for n in node if (kept := _take(n, taken)) is not None]
    if isinstance(node, dict):
        role = _role(node)
        if role == "example":
            taken["examples"].append(_example(node))
            return None
        if role == "examples":
            _take(node.get("content"), taken)
            return None
        if role in ("notes", "source"):
            taken[role].append(node)
            return None
        if "content" in node:
            content = _take(node["content"], taken)
            if _empty(content) and not _empty(node["content"]):
                return None  # emptied (kaikki's preamble without its grammar and etymology)
            return {**node, "content": content if content is not None else ""}
    return node


def _empty(content) -> bool:
    """Whether structured content shows nothing: none, or only blank text."""
    if content is None or isinstance(content, (str, int, float)):
        return content is None or not str(content).strip()
    if isinstance(content, list):
        return all(_empty(n) for n in content)
    return False


def _primary(lang) -> str:
    """The language of a "lang" attribute, without its script or region: zh-Hant is zh."""
    return lang.split("-")[0].lower() if isinstance(lang, str) else ""


def _text_languages(node, lang: str, found: list) -> list:
    """The language of each text of structured content, the one of its nearest "lang" ("" without any)."""
    if isinstance(node, (str, int, float)):
        if str(node).strip():
            found.append(lang)
    elif isinstance(node, list):
        for n in node:
            _text_languages(n, lang, found)
    elif isinstance(node, dict):
        _text_languages(node.get("content"), _primary(node.get("lang")) or lang, found)
    return found


def _only(node, lang: str, keep) -> tuple:
    """(the part of `node` in a language `keep` takes, whether it shows something: a text, an image, a line break)."""
    if isinstance(node, (str, int, float)):
        if not str(node).strip():
            return node, False
        return (node, True) if keep(lang) else (None, False)
    if isinstance(node, list):
        out, shows = [], False
        for n in node:
            kept, shown = _only(n, lang, keep)
            if kept is not None:
                out.append(kept)
                shows |= shown
        return out, shows
    if isinstance(node, dict):
        lang = _primary(node.get("lang")) or lang
        if "content" not in node:  # an image, a line break
            return (node, True) if keep(lang) else (None, False)
        content, shows = _only(node["content"], lang, keep)
        return ({**node, "content": content}, True) if shows else (None, False)
    return node, False


def _by_language(content) -> list[tuple[str, object]]:
    """[(language, content)]: the parts of structured content in each language, when all its texts tell their
    language and there are several (words.hk's Cantonese explanations and English translations). Else the content as
    it is, without a language: a "lang" over a whole entry can be wrong (CC-CEDICT's "zh" over its English
    definitions), and a few marked words don't make a part (Jitendex's "See also" and its 猫 link)."""
    found = _text_languages(content, "", [])
    languages = list(dict.fromkeys(found))
    if len(languages) < 2 or "" in languages:
        return [("", content)]
    # an image or a line break outside every language goes with the first part
    keep = lambda wanted: lambda lang: lang == wanted or (not lang and wanted == languages[0])
    return [(language, _only(content, "", keep(language))[0]) for language in languages]


def _without_headword(node, expression: str):
    """Structured content without its "【除非】" line (its reading aside: words.hk's 【你好 nei5 hou2】): the popup
    already shows the word. A different headword (the simplified form 这 of 這) is kept."""
    if isinstance(node, list):
        return [_without_headword(n, expression) for n in node
                if not (isinstance(n, dict) and plain_text(n).strip() == f"【{expression}】")]
    if isinstance(node, dict) and "content" in node:
        return {**node, "content": _without_headword(node["content"], expression)}
    return node
