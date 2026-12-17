"""Splits JavaScript into tokens and finds the names it binds, without any parser dependency.

The convention checker needs both, and the project stays free of Node parsers on purpose.
"""

import re
from dataclasses import dataclass

KEYWORDS = frozenset(
    "await break case catch class const continue debugger default delete do else export extends false finally for "
    "function if import in instanceof let new null of return super switch this throw true try typeof var void while "
    "with yield async static get set".split()
)
# A slash after these tokens starts a regular expression rather than a division.
REGEX_AFTER_WORDS = frozenset("return typeof case in of new delete void throw else do yield await".split())
PUNCTUATORS = sorted(
    "=> ... === !== **= <<= >>= >>>= ?? ?. ??= ||= &&= == != <= >= && || ++ -- += -= *= /= %= &= |= ^= ** << >> >>> "
    "{ } ( ) [ ] ; , < > + - * / % & | ^ ! ~ ? : = . @ #".split(),
    key=len,
    reverse=True,
)
IDENTIFIER = re.compile(r"[A-Za-z_$À-￿][\w$À-￿]*")
NUMBER = re.compile(r"\.?\d[\w.]*")


@dataclass
class Token:
    kind: str
    text: str
    start: int
    end: int
    line: int


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    # Each entry says whether a closing brace returns into a template literal.
    braces: list[bool] = []
    position = 0
    line = 1

    def add(kind: str, end: int) -> None:
        nonlocal position, line
        tokens.append(Token(kind, source[position:end], position, end, line))
        line += source.count("\n", position, end)
        position = end

    def template_from(start: int) -> int:
        cursor = start
        while cursor < len(source):
            if source[cursor] == "\\":
                cursor += 2
            elif source[cursor] == "`":
                return cursor + 1
            elif source.startswith("${", cursor):
                braces.append(True)
                return cursor + 2
            else:
                cursor += 1
        raise ValueError(f"unterminated template literal at line {line}")

    while position < len(source):
        char = source[position]
        if char in " \t\r\n":
            newline = source.find("\n", position, position + 1)
            if newline >= 0:
                line += 1
            position += 1
        elif source.startswith("//", position):
            end = source.find("\n", position)
            add("comment", len(source) if end < 0 else end)
        elif source.startswith("/*", position):
            add("block", source.index("*/", position) + 2)
        elif char in "\"'":
            cursor = position + 1
            while source[cursor] != char:
                cursor += 2 if source[cursor] == "\\" else 1
            add("string", cursor + 1)
        elif char == "`":
            add("template", template_from(position + 1))
        elif char == "}" and braces and braces[-1]:
            braces.pop()
            add("template", template_from(position + 1))
        elif char == "/" and starts_regex(tokens):
            cursor = position + 1
            in_class = False
            while in_class or source[cursor] != "/":
                if source[cursor] == "\\":
                    cursor += 1
                elif source[cursor] == "[":
                    in_class = True
                elif source[cursor] == "]":
                    in_class = False
                cursor += 1
            flags = IDENTIFIER.match(source, cursor + 1)
            add("regex", flags.end() if flags else cursor + 1)
        elif match := IDENTIFIER.match(source, position):
            add("name", match.end())
        elif match := NUMBER.match(source, position):
            add("number", match.end())
        else:
            punctuator = next(item for item in PUNCTUATORS if source.startswith(item, position))
            if punctuator == "{":
                braces.append(False)
            elif punctuator == "}" and braces:
                braces.pop()
            add("punct", position + len(punctuator))
    return tokens


def starts_regex(tokens: list[Token]) -> bool:
    previous = next((token for token in reversed(tokens) if token.kind not in ("comment", "block")), None)
    if previous is None:
        return True
    if previous.kind == "name":
        return previous.text in REGEX_AFTER_WORDS
    if previous.kind == "punct":
        return previous.text not in (")", "]", "}")
    return False


@dataclass
class Binding:
    name: str
    index: int
    kind: str


def code_tokens(tokens: list[Token]) -> list[Token]:
    return [token for token in tokens if token.kind not in ("comment", "block")]


def matching(tokens: list[Token], index: int) -> int:
    pairs = {"(": ")", "[": "]", "{": "}"}
    opening = tokens[index].text
    depth = 0
    for cursor in range(index, len(tokens)):
        token = tokens[cursor]
        if token.kind != "punct":
            continue
        if token.text == opening:
            depth += 1
        elif token.text == pairs[opening]:
            depth -= 1
            if depth == 0:
                return cursor
    raise ValueError(f"unbalanced {opening} at line {tokens[index].line}")


def pattern_names(tokens: list[Token], start: int, end: int, kind: str):
    """Yields the names bound by a parameter list or a destructuring pattern between two token indexes."""
    stack: list[str] = []
    in_default = [False]
    for cursor in range(start, end):
        token = tokens[cursor]
        if token.kind == "punct" and token.text in "([{":
            stack.append(token.text)
            in_default.append(False)
            continue
        if token.kind == "punct" and token.text in ")]}":
            stack.pop()
            in_default.pop()
            continue
        if token.kind == "punct" and token.text == ",":
            in_default[-1] = False
            continue
        if token.kind == "punct" and token.text == "=":
            in_default[-1] = True
            continue
        if token.kind != "name" or in_default[-1] or token.text in KEYWORDS:
            continue
        previous = tokens[cursor - 1].text
        following = tokens[cursor + 1].text if cursor + 1 < len(tokens) else ""
        if stack and stack[-1] == "{" and following == ":":
            continue
        if previous in ("(", ",", "...", "[", "{", ":") or cursor == start:
            yield Binding(token.text, cursor, kind)


def bindings(tokens: list[Token]):
    """Yields every name the code declares, with the index of its token in the code token list."""
    for index, token in enumerate(tokens):
        if token.kind == "name" and token.text in ("let", "const", "var"):
            yield from declarators(tokens, index + 1)
        elif token.kind == "name" and token.text in ("function", "class"):
            following = tokens[index + 1]
            if following.kind == "name" and following.text not in KEYWORDS:
                yield Binding(following.text, index + 1, token.text)
        elif token.text == "catch" and tokens[index - 1].text != "." and tokens[index + 1].text == "(":
            yield from pattern_names(tokens, index + 2, matching(tokens, index + 1), "catch")
        elif token.kind == "punct" and token.text == "(" and is_parameter_list(tokens, index):
            yield from pattern_names(tokens, index + 1, matching(tokens, index), "parameter")


def is_parameter_list(tokens: list[Token], index: int) -> bool:
    closing = matching(tokens, index)
    after = tokens[closing + 1].text if closing + 1 < len(tokens) else ""
    if after == "=>":
        return True
    before = tokens[index - 1] if index else None
    if before is None:
        return False
    if before.text == "function" or (index > 1 and tokens[index - 2].text == "function"):
        return True
    return after == "{" and before.kind == "name" and before.text not in KEYWORDS


def declarators(tokens: list[Token], index: int):
    while index < len(tokens):
        token = tokens[index]
        if token.text in ("{", "["):
            closing = matching(tokens, index)
            yield from pattern_names(tokens, index + 1, closing, "pattern")
            index = closing + 1
        else:
            yield Binding(token.text, index, "variable")
            index += 1
        depth = 0
        while index < len(tokens):
            text = tokens[index].text
            if tokens[index].kind == "punct" and text in "([{":
                depth += 1
            elif tokens[index].kind == "punct" and text in ")]}":
                if depth == 0:
                    return
                depth -= 1
            elif depth == 0 and (text == ";" or (tokens[index].kind == "name" and text in ("of", "in"))):
                return
            elif depth == 0 and text == ",":
                index += 1
                break
            index += 1
        else:
            return
