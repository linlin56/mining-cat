"""A dictionary row's glossary as simple HTML, for the dictionary popup of an e-reader (KOReader shows it with MuPDF):
the page's renderGlossary (mining.js) without what an e-reader can't use, images, colours and links."""

from html import escape

# Other structured content tags become a <span>, because the e-reader cannot follow <a> links to other entries.
# The e-reader shows what <details> folds anyway, so it becomes a <div>.
# fmt: off
_TAGS = {"br", "ruby", "rt", "rp", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "span", "div", "ol", "ul", "li"}
# fmt: on
_BLOCK_TAGS = {"details": "div", "summary": "div"}


def _attributes(node: dict) -> str:
    out = ""
    if isinstance(node.get("lang"), str):
        out += f' lang="{escape(node["lang"])}"'
    for key, name in (("colSpan", "colspan"), ("rowSpan", "rowspan")):
        if isinstance(node.get(key), int):
            out += f' {name}="{node[key]}"'
    return out


def structured_html(node) -> str:
    if node is None:
        return ""
    if isinstance(node, (str, int, float)):
        return escape(str(node))
    if isinstance(node, list):
        return "".join(structured_html(child) for child in node)
    if not isinstance(node, dict) or node.get("tag") == "img":
        return ""
    tag = node.get("tag")
    tag = tag if tag in _TAGS else _BLOCK_TAGS.get(tag, "span")
    if tag == "br":
        return "<br>"
    return f"<{tag}{_attributes(node)}>{structured_html(node.get('content'))}</{tag}>"


def _examples_html(examples: list[dict]) -> str:
    if not examples:
        return ""
    items = "".join(
        f"<li><i>{escape(example.get('text') or '')}</i>"
        + (f"<br>{escape(example['translation'])}" if example.get("translation") else "")
        + "</li>"
        for example in examples
    )
    return f"<ul>{items}</ul>"


def _sense_html(sense: dict) -> str:
    """A sense's tags, text, examples and sub-senses (the content of its <li>)."""
    tags = "".join(f"<b>{escape(tag)}</b> " for tag in sense.get("tags") or [])
    subs = sense.get("subs") or []
    return (
        tags
        + escape(sense.get("text") or "")
        + _examples_html(sense.get("examples") or [])
        + (f"<ol>{''.join(f'<li>{_sense_html(sub)}</li>' for sub in subs)}</ol>" if subs else "")
    )


def _numbered(senses: list[str]) -> str:
    """Numbered senses; a single one without its number."""
    if len(senses) == 1:
        return f"<div>{senses[0]}</div>"
    return "<ol>" + "".join(f"<li>{sense}</li>" for sense in senses) + "</ol>"


def _senses_html(item: dict) -> str:
    """Numbered senses, each pronunciation's in its own list."""
    out, senses = "", []
    for sense in item.get("senses") or []:
        if sense.get("reading"):
            if senses:
                out += _numbered(senses)
                senses = []
            out += f"<p><b>{escape(sense['reading'])}</b></p>"
        else:
            senses.append(_sense_html(sense))
    if senses:
        out += _numbered(senses)
    return out + _examples_html(item.get("examples") or [])


def glossary_html(glossary: list) -> str:
    parts = []
    for item in glossary:
        if isinstance(item, str):
            parts.append(escape(item).replace("\n", "<br>"))
        elif isinstance(item, list) and item:
            parts.append(f"→ {escape(str(item[0]))}")  # A deinflection rule shows its base form, like "→ 食べる".
        elif isinstance(item, dict) and item.get("type") == "senses":
            parts.append(_senses_html(item))
        elif isinstance(item, dict) and item.get("type") == "text":
            parts.append(escape(item.get("text") or "").replace("\n", "<br>"))
        elif isinstance(item, dict) and item.get("type") == "structured-content":
            parts.append(structured_html(item.get("content")))
    if len(parts) == 1:
        return f"<div>{parts[0]}</div>"
    return "<ul>" + "".join(f"<li>{part}</li>" for part in parts) + "</ul>"
