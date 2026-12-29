import re

_HEADER = re.compile(r"^\s*【[^】\n]*】\s*(?:\[\d+\]\s*)?")
_NUMBER = re.compile(r"^\d{1,3}\s*[。.．、](?!\d)\s*")
_SUB_NUMBER = re.compile(r"^[(（]\d{1,3}[)）]\s*")
_EXAMPLE_LINE = re.compile(r"^例\s*[:：]\s*")
_INLINE_EXAMPLES = re.compile(r"\s*\[例\]\s*")
_EXAMPLE_SEPARATOR = re.compile(r"\s*[︱│∣｜|]\s*")
_TONE_MARK = re.compile(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]")
_READING_LINE = re.compile(r"^[a-zA-Züāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜɡ' ]{1,30}$")
# A part of speech or register may be written before a sense, like "連詞。" or "〈書〉".
# The 兩岸詞典 marks ▲ for Taiwan usage and ★ for China usage.
_PART_OF_SPEECH = re.compile(
    r"^(名詞|動詞|形容詞|副詞|連詞|介詞|量詞|助詞|嘆詞|歎詞|代詞|數詞|助動詞|擬聲詞)[。：:]\s*"
)
_REGISTER = re.compile(r"^〈([^〉]{1,4})〉\s*")
_REGION_MARKS = {"▲": "Taiwan", "★": "China"}


def looks_structured(text: str) -> bool:
    return bool(
        "\n" in text.strip()
        or _HEADER.match(text)
        or _NUMBER.match(text.strip())
        or "[例]" in text
        or _EXAMPLE_LINE.search(text)
    )


def _is_reading(line: str) -> bool:
    return bool(_READING_LINE.match(line) and _TONE_MARK.search(line))


def _examples(text: str, expression: str) -> list[dict]:
    """[例]美～│完～│花～月圓。 -> 美好, 完好, 花好月圓: the ～ stands for the word."""
    return [
        {"text": example.replace("～", expression)}
        for example in _EXAMPLE_SEPARATOR.split(text.strip().rstrip("。"))
        if example.strip()
    ]


def _sense(text: str, expression: str) -> dict:
    tags = []
    while True:
        text = text.strip()
        if text[:1] in _REGION_MARKS:
            tags.append(_REGION_MARKS[text[0]])
            text = text[1:]
        elif match := _PART_OF_SPEECH.match(text) or _REGISTER.match(text):
            tags.append(match.group(1))
            text = text[match.end() :]
        else:
            break
    text, *parts = _INLINE_EXAMPLES.split(text)
    return {
        "text": text.strip(),
        "tags": tags,
        "examples": [example for part in parts for example in _examples(part, expression)],
        "subs": [],
    }


def split_senses(text: str, expression: str) -> dict | None:
    """The senses of a definition written as one text, or None when it's a plain gloss ("to walk")."""
    if not looks_structured(text):
        return None
    text = _HEADER.sub("", text, count=1)
    senses: list[dict] = []
    examples: list[dict] = []
    last = None  # A continuation line belongs to this sense or example.
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if match := _EXAMPLE_LINE.match(line):
            last = {"text": line[match.end() :].strip()}
            examples.append(last)
        elif _is_reading(line):
            senses.append({"reading": line.replace("ɡ", "g")})
            last = None
        elif match := _SUB_NUMBER.match(line):
            last = _sense(line[match.end() :], expression)
            parent = next((sense for sense in reversed(senses) if "text" in sense), None)
            (parent["subs"] if parent else senses).append(last)
        elif match := _NUMBER.match(line):
            last = _sense(line[match.end() :], expression)
            senses.append(last)
        elif last is not None and "translation" not in last and "tags" not in last:
            last["translation"] = line  # The line under an example translates it.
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
        if not _empty(content):  # Empty content means that all of it was examples, notes or source.
            for lang, part in _by_language(content):
                out.append({**item, "content": part, **({"lang": lang} if lang else {})})
        for role in ("notes", "source"):
            if taken[role]:
                out.append({"type": "structured-content", "content": taken[role], "role": role})
        examples = [example for example in taken["examples"] if example["text"]]
        if examples:
            out.append({"type": "senses", "senses": [], "examples": examples})
    return out


def node_text(node) -> str:
    if isinstance(node, (str, int, float)):
        return str(node)
    if isinstance(node, list):
        return "".join(node_text(child) for child in node)
    if isinstance(node, dict):
        return node_text(node.get("content"))
    return ""


def plain_text(node) -> str:
    """The text of structured content without its ruby readings: 你(nei5)好(hou2) is 你好."""
    if isinstance(node, (str, int, float)):
        return str(node)
    if isinstance(node, list):
        return "".join(plain_text(child) for child in node)
    if isinstance(node, dict) and node.get("tag") not in ("rt", "rp"):
        return plain_text(node.get("content"))
    return ""


def _marker(node) -> dict:
    data = node.get("data") if isinstance(node, dict) else None
    return data if isinstance(data, dict) else {}


# Structured content nodes get their roles from their "data" attributes, as "key=value" for one key or the value alone.
# Words.hk writes {"wordshk": "example"}, and Jitendex and kaikki's Wiktionary write {"content": "example-sentence"}.
# Their sentence is in "example-sentence-a" and its translation in "example-sentence-b".
# A dictionary marking its parts with other values is shown as it is.
ROLES = {
    "example": "example",
    "example-sentence": "example",
    # A box of examples keeps its examples and drops the rest, like a "例句" header or a "2 examples" summary.
    # JMdict and KRDICT put one example on each line of their boxes (see _box_examples).
    "examples": "examples",
    "details-entry-examples": "examples",
    # The popup already shows the headword, like CC-CEDICT's 【學習・学习】 or KRDICT's 가1, so it is dropped.
    # Caocaochan's sense numbers (❶ ❷) are dropped too, since its senses are lines of their own.
    "headword": "drop",
    "terms-parent": "drop",
    "class=head": "drop",
    "sense-number": "drop",
    "attribution": "source",
    "backlink": "source",  # This is the link to the entry on the dictionary's site.
    # Notes are what is not a definition, like kaikki's grammar and etymology or Jitendex's table of spellings.
    "details-entry-Grammar": "notes",
    "details-entry-Etymology": "notes",
    "details-entry-Morphemes": "notes",
    "forms": "notes",
    # Related words like antonyms, synonyms and derived words are notes, and so are caocaochan's labels.
    "class=rel": "notes",
    "sim-list": "notes",
    "ant-list": "notes",
    "source-label": "notes",
}


def _role(node) -> str | None:
    for key, value in _marker(node).items():
        if isinstance(value, str) and (role := ROLES.get(f"{key}={value}") or ROLES.get(value)):
            return role
    return None


def _find(node, wanted):
    if isinstance(node, list):
        return next((found for child in node if (found := _find(child, wanted)) is not None), None)
    if isinstance(node, dict):
        return node if wanted(node) else _find(node.get("content"), wanted)
    return None


_SHORT_MEANING = 60


def _node_of_class(glossary: list, name: str) -> dict | None:
    contents = [item.get("content") for item in glossary if isinstance(item, dict)]
    return _find(contents, lambda node: _marker(node).get("class") == name)


def origin(glossary: list) -> str:
    """The origin a dictionary writes in a node of class "origin": KRDICT's hanja (學校 for 학교) or source word."""
    found = _node_of_class(glossary, "origin")
    return plain_text(found).strip() if found else ""


def short_meaning(glossary: list) -> str:
    """A few words telling the entry from its homonyms: KRDICT's translation (apple), else the start of its text."""
    text = " ".join(plain_text(_node_of_class(glossary, "lemma") or glossary).split())
    return text if len(text) <= _SHORT_MEANING else text[:_SHORT_MEANING].rstrip() + "…"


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
        part = lambda name: plain_text(_find(node, lambda candidate: name in _marker(candidate).values()))
        text, translation = part("example-sentence-a"), part("example-sentence-b")
    # The sentence in the word's language comes first, then its translations, as in words.hk.
    else:
        parts = _lang_nodes(node.get("content"), [])
        if not parts:
            text, translation = plain_text(node), ""
        else:
            rest = parts[1:]
            english = [translation_part for translation_part in rest if translation_part["lang"] == "en"]
            text = plain_text(parts[0])
            translation = " / ".join(
                plain_text(translation_part).strip()
                for translation_part in english or rest
                if plain_text(translation_part).strip()
            )
    example = {"text": text.strip()}
    if translation.strip():
        example["translation"] = translation.strip()
    return example


# A sense that only names another spelling, like the Japanese Wiktionary's "たべるの漢字表記。", is not a definition.
# An entry left with nothing else is not shown.
_SPELLING_POINTER = re.compile(r"^\S+の(?:漢字表記|別表記|旧字体|新字体|異体字)。?$")


def has_content(glossary: list) -> bool:
    """Whether a structured glossary shows something besides its source link."""
    for item in glossary:
        if isinstance(item, (str, list)) or not isinstance(item, dict):
            if item:
                return True
            continue
        if item.get("type") == "senses":
            if item["senses"] or item["examples"]:
                return True
        elif item.get("role") != "source":
            return True
    return False


def has_definition(glossary: list) -> bool:
    """Whether a structured glossary defines the word: more than links to other words ("→ たべる") and its source."""
    return has_content([item for item in glossary if not isinstance(item, list)])


def _take(node, taken: dict):
    """`node` without its examples, notes and source, which go to `taken`. None when `node` itself was one of them."""
    if isinstance(node, list):
        return [kept for child in node if (kept := _take(child, taken)) is not None]
    if isinstance(node, dict):
        role = _role(node)
        if role == "example":
            taken["examples"].append(_example(node))
            return None
        if role == "drop":
            return None
        if role == "examples":
            before = len(taken["examples"])
            _take(node.get("content"), taken)
            if len(taken["examples"]) == before:  # The box does not mark its examples one by one.
                taken["examples"] += _box_examples(node)
            return None
        if role in ("notes", "source"):
            taken[role].append(node)
            return None
        if node.get("tag") == "li" and _SPELLING_POINTER.match(plain_text(node).strip()):
            return None
        if "content" in node:
            content = _take(node["content"], taken)
            if _empty(content) and not _empty(node["content"]):
                return None  # Kaikki's preamble is empty once its grammar and etymology are gone.
            return {**node, "content": content if content is not None else ""}
    return node


_BLOCK_TAGS = {"ul", "ol", "li", "div", "p", "table", "details"}


def _line(node) -> str:
    """The text of a line of structured content, its line breaks as spaces (KRDICT's dialogues)."""
    if isinstance(node, (str, int, float)):
        return str(node)
    if isinstance(node, list):
        return "".join(_line(child) for child in node)
    if isinstance(node, dict):
        return " " if node.get("tag") == "br" else "" if node.get("tag") in ("rt", "rp") else _line(node.get("content"))
    return ""


def _box_examples(box: dict) -> list[dict]:
    """The examples of a box that doesn't mark them one by one: a line each (JMdict's and KRDICT's <li>). A line in
    another language than the one before translates it (JMdict's English line under its Japanese one), and phrases
    written on one line between " · " are an example each (KRDICT's)."""
    examples: list[dict] = []

    def add(text: str, lang: str):
        text = " ".join(text.split())
        if not text:
            return
        last = examples[-1] if examples else None
        if last and lang and last["lang"] and lang != last["lang"] and "translation" not in last:
            last["translation"] = text
            return
        examples.extend({"text": part.strip(), "lang": lang} for part in text.split(" · ") if part.strip())

    def walk(node, lang: str):
        if isinstance(node, list):
            for child in node:
                walk(child, lang)
        elif isinstance(node, (str, int, float)):
            add(str(node), lang)
        # A summary only holds a header like "Examples 10" or "例文".
        elif isinstance(node, dict) and node.get("tag") != "summary":
            lang = _primary(node.get("lang")) or lang
            content = node.get("content")
            children = content if isinstance(content, list) else [content]
            if node.get("tag") == "li" or not any(
                isinstance(block_child, dict) and block_child.get("tag") in _BLOCK_TAGS for block_child in children
            ):
                add(_line(content), lang)
            else:
                walk(content, lang)

    walk(box.get("content"), _primary(box.get("lang")))
    return [{key: value for key, value in example.items() if key != "lang"} for example in examples]


def _empty(content) -> bool:
    """Whether structured content shows nothing: none, or only blank text."""
    if content is None or isinstance(content, (str, int, float)):
        return content is None or not str(content).strip()
    if isinstance(content, list):
        return all(_empty(child) for child in content)
    return False


def _primary(lang) -> str:
    """The language of a "lang" attribute, without its script or region: zh-Hant is zh."""
    return lang.split("-")[0].lower() if isinstance(lang, str) else ""


_INLINE_TAGS = {"span", "a", "ruby", "b", "i", "em", "strong", "small", "sup", "sub", "u", "s"}


def _in_sentence(nodes) -> bool:
    """Whether nodes are the words of a sentence: some of its text is among them, loose or in an inline tag without a
    language of its own (CC-CEDICT's "abbr. for B型超聲" and "CL: 座", their Chinese marked with its language). Their
    languages are then the sentence's."""
    if not isinstance(nodes, list):
        return False
    return any(
        (isinstance(child, (str, int, float)) and str(child).strip())
        or (
            isinstance(child, dict)
            and child.get("tag") in _INLINE_TAGS
            and not child.get("lang")
            and plain_text(child).strip()
        )
        for child in nodes
    )


def _lang_of(node: dict, lang: str, in_sentence: bool) -> str:
    return lang if in_sentence and lang else _primary(node.get("lang")) or lang


def _texts(node, lang: str, found: list, in_sentence: bool = False) -> list:
    """(language, text) of each text of structured content, the language of its nearest "lang" ("" without any)."""
    if isinstance(node, (str, int, float)):
        if str(node).strip():
            found.append((lang, str(node)))
    elif isinstance(node, list):
        for child in node:
            _texts(child, lang, found, in_sentence or _in_sentence(node))
    elif isinstance(node, dict) and node.get("tag") not in ("rt", "rp"):
        _texts(node.get("content"), _lang_of(node, lang, in_sentence), found, in_sentence)
    return found


# A language holding less of an entry's text is a few marked words and not a part of its own, like Jitendex's "See also".
# A Chinese, Japanese or Korean character says about as much as three Latin letters.
SMALL_PART = 0.15


def _weight(text: str) -> int:
    return sum(3 if ord(character) >= 0x2E80 else 1 for character in text if not character.isspace())


def _only(node, lang: str, keep, in_sentence: bool = False) -> tuple:
    """(the part of `node` in a language `keep` takes, whether it shows something: a text, an image, a line break)."""
    if isinstance(node, (str, int, float)):
        if not str(node).strip():
            return node, False
        return (node, True) if keep(lang) else (None, False)
    if isinstance(node, list):
        out, shows = [], False
        for child in node:
            kept, shown = _only(child, lang, keep, in_sentence or _in_sentence(node))
            if kept is not None:
                out.append(kept)
                shows |= shown
        return out, shows
    if isinstance(node, dict):
        lang = _lang_of(node, lang, in_sentence)
        if "content" not in node:  # A node without content is an image or a line break.
            return (node, True) if keep(lang) else (None, False)
        content, shows = _only(node["content"], lang, keep, in_sentence)
        return ({**node, "content": content}, True) if shows else (None, False)
    return node, False


def _by_language(content) -> list[tuple[str, object]]:
    """[(language, content)]: the parts of structured content in each language, when all its texts tell their
    language and there are several (words.hk's Cantonese explanations and English translations). Else the content as
    it is, without a language: a "lang" over a whole entry can be wrong (CC-CEDICT's "zh" over its English
    definitions), and a few marked words don't make a part (Jitendex's "See also", Genshin's English name)."""
    found = _texts(content, "", [])
    weights: dict[str, int] = {}
    for lang, text in found:
        weights[lang] = weights.get(lang, 0) + _weight(text)
    languages = list(weights)
    if len(languages) < 2 or "" in languages or min(weights.values()) < SMALL_PART * sum(weights.values()):
        return [("", content)]
    # An image or a line break outside every language goes with the first part.
    keep = lambda wanted: lambda lang: lang == wanted or (not lang and wanted == languages[0])
    return [(language, _only(content, "", keep(language))[0]) for language in languages]


def _without_headword(node, expression: str):
    """Structured content without its "【除非】" line (its reading aside: words.hk's 【你好 nei5 hou2】): the popup
    already shows the word. A different headword (the simplified form 这 of 這) is kept."""
    if isinstance(node, list):
        return [
            _without_headword(child, expression)
            for child in node
            if not (isinstance(child, dict) and plain_text(child).strip() == f"【{expression}】")
        ]
    if isinstance(node, dict) and "content" in node:
        return {**node, "content": _without_headword(node["content"], expression)}
    return node
