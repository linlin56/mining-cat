"""Checks the project conventions that Ruff and Biome have no rule for, on the Python and JavaScript code.

It flags em dashes, single-letter names, emojis in comments, and comments that are not complete sentences.
Run by `make lint`, it exits with 1 when something is flagged.
"""

import ast
import io
import re
import subprocess
import sys
import tokenize

from js_tokens import bindings, code_tokens
from js_tokens import tokenize as tokenize_js

SKIPPED = ("src/miningcat/infrastructure/capture/airplay/fairplay/garble.py",)
DIRECTIVE = re.compile(r"^(fmt:|noqa|type:|pragma|ruff:|biome-ignore|TODO|!)")
EMOJI = re.compile("[\U0001f000-\U0001faff\u2705\u274c\u2728\u26a0\u2b50]")
SENTENCE_END = re.compile(r"[.!?。！？](\)|\"|'|`)?$")


def tracked_files(*patterns: str) -> list[str]:
    listed = subprocess.run(["git", "ls-files", *patterns], capture_output=True, text=True, check=True).stdout
    return [path for path in listed.split() if path not in SKIPPED and "/vendor/" not in path]


def comment_problems(text: str, number: int):
    if not text or DIRECTIVE.match(text):
        return
    if EMOJI.search(text):
        yield number, "emoji in a comment"
    if text[:1].islower() or not SENTENCE_END.search(text) or set(text) <= set("-=*#/ "):
        yield number, "comment line that is not a complete sentence"


def bound_names(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.id, node.lineno
        elif isinstance(node, ast.arg):
            yield node.arg, node.lineno
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name, node.lineno


def python_problems(path: str):
    with open(path, encoding="utf-8") as file:
        source = file.read()
    for number, line in enumerate(source.splitlines(), 1):
        if "\u2014" in line:
            yield number, "em dash"
    for name, number in bound_names(ast.parse(source)):
        if len(name) == 1 and name != "_":
            yield number, f"single-letter name `{name}`"
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT or token.string.startswith("#!"):
            continue
        yield from comment_problems(token.string[1:].strip(), token.start[0])


def javascript_problems(path: str):
    with open(path, encoding="utf-8") as file:
        source = file.read()
    for number, line in enumerate(source.splitlines(), 1):
        if "\u2014" in line:
            yield number, "em dash"
    tokens = tokenize_js(source)
    code = code_tokens(tokens)
    for binding in bindings(code):
        # The dollar sign is the shared element lookup helper, not a letter.
        if len(binding.name) == 1 and binding.name.isalpha():
            yield code[binding.index].line, f"single-letter name `{binding.name}`"
    for token in tokens:
        if token.kind == "comment":
            yield from comment_problems(token.text[2:].strip(), token.line)
        elif token.kind == "block" and not token.text.startswith("/**"):
            for offset, line in enumerate(token.text[2:-2].splitlines()):
                yield from comment_problems(line.strip().lstrip("*").strip(), token.line + offset)


def main() -> int:
    found = 0
    checked = [(path, python_problems) for path in tracked_files("*.py")]
    checked += [(path, javascript_problems) for path in tracked_files("*.js", "*.mjs")]
    for path, problems in checked:
        for number, message in problems(path):
            print(f"{path}:{number}: {message}")
            found += 1
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
