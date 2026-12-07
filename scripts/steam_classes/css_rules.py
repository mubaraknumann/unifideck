"""Minimal CSS rule reader for Steam's steamui stylesheets.

Reads both the prettified webpack-era files (SteamTracking) and the minified
Vite-era files (the installed client) into a flat list of style rules with
their at-rule context. Only what class matching needs: selectors,
declarations, and the order rules appear in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_COMMENT = re.compile(r"/\*.*?\*/", re.S)


@dataclass
class Rule:
    """One style rule: `selectors { declarations }` inside `context`."""

    selectors: list[str]
    declarations: list[tuple[str, str]]
    context: str
    file: str
    index: int
    classes: set[str] = field(default_factory=set)


_CLASS = re.compile(r"\.(-?[A-Za-z_][\w-]*)")


def _split_top(text: str, sep: str) -> list[str]:
    """Split on `sep` outside parentheses, brackets and strings."""
    out, depth, quote, cur = [], 0, "", []
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    out.append("".join(cur))
    return out


def _declarations(body: str) -> list[tuple[str, str]]:
    decls = []
    for part in _split_top(body, ";"):
        if ":" not in part:
            continue
        prop, _, value = part.partition(":")
        prop = prop.strip().lower()
        value = value.strip()
        if prop and value:
            decls.append((prop, value))
    return decls


def _matching_brace(text: str, open_at: int) -> int:
    depth, i, quote = 0, open_at, ""
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text) - 1


def parse_css(text: str, file: str) -> list[Rule]:
    """Every style rule in `text`, in order, with its @media/@supports
    context. @keyframes and @font-face bodies are skipped."""
    text = _COMMENT.sub("", text)
    rules: list[Rule] = []

    def walk(chunk: str, context: str) -> None:
        i = 0
        while i < len(chunk):
            open_at = chunk.find("{", i)
            if open_at < 0:
                return
            prelude = chunk[i:open_at].strip()
            close_at = _matching_brace(chunk, open_at)
            body = chunk[open_at + 1 : close_at]
            i = close_at + 1
            # A stray `;` from an at-rule statement (@import, @charset).
            if ";" in prelude and not prelude.startswith("@"):
                prelude = prelude.rsplit(";", 1)[-1].strip()
            if prelude.startswith("@"):
                name = prelude.split(None, 1)[0].lower()
                if name in ("@media", "@supports", "@container", "@layer"):
                    walk(body, (context + " " + re.sub(r"\s+", " ", prelude)).strip())
                continue
            selectors = [re.sub(r"\s+", " ", s).strip() for s in _split_top(prelude, ",")]
            selectors = [s for s in selectors if s]
            if not selectors:
                continue
            rule = Rule(selectors, _declarations(body), context, file, len(rules))
            for s in selectors:
                rule.classes.update(_CLASS.findall(s))
            rules.append(rule)

    walk(text, "")
    return rules
