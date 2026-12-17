"""Checks the project conventions that Ruff and Biome have no rule for, on the Python code.

It flags em dashes, single-letter names, emojis in comments, and comments that are not complete sentences.
Run by `make lint`, it exits with 1 when something is flagged.
"""

import ast
import io
import re
import subprocess
import sys
import tokenize

SKIPPED = ("src/miningcat/infrastructure/capture/airplay/fairplay/garble.py",)
DIRECTIVE = re.compile(r"^(fmt:|noqa|type:|pragma|ruff:|TODO|!)")
EMOJI = re.compile("[\U0001f000-\U0001faff\u2705\u274c\u2728\u26a0\u2b50]")
SENTENCE_END = re.compile(r"[.!?。！？](\)|\"|'|`)?$")


def python_files() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "*.py"], capture_output=True, text=True, check=True).stdout
    return [path for path in listed.split() if path not in SKIPPED]


def bound_names(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.id, node.lineno
        elif isinstance(node, ast.arg):
            yield node.arg, node.lineno
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name, node.lineno


def problems(path: str):
    with open(path, encoding="utf-8") as file:
        source = file.read()
    for number, line in enumerate(source.splitlines(), 1):
        if "—" in line:
            yield number, "em dash"
    for name, number in bound_names(ast.parse(source)):
        if len(name) == 1 and name != "_":
            yield number, f"single-letter name `{name}`"
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT or token.string.startswith("#!"):
            continue
        text = token.string[1:].strip()
        if not text or DIRECTIVE.match(text):
            continue
        if EMOJI.search(text):
            yield token.start[0], "emoji in a comment"
        if text[:1].islower() or not SENTENCE_END.search(text) or set(text) <= set("-=*# "):
            yield token.start[0], "comment line that is not a complete sentence"


def main() -> int:
    found = 0
    for path in python_files():
        for number, message in problems(path):
            print(f"{path}:{number}: {message}")
            found += 1
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
