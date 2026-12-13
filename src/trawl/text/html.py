"""HTML to readable plain text.

Some APIs (Greenhouse is the well-known one) return descriptions as
entity-*escaped* HTML: `&lt;p&gt;Hello&lt;/p&gt;`. Stripping tags first would
find none and leave the entities in the text, so escaped markup is unescaped
before parsing - at most twice, to cope with double-escaping without looping.
"""

from __future__ import annotations

import html as html_lib
import re

from selectolax.lexbor import LexborHTMLParser as HTMLParser

_ESCAPED_TAG = re.compile(r"&(?:amp;)*lt;\s*/?\s*[a-zA-Z][a-zA-Z0-9]*")
_BLOCK_END = re.compile(r"</\s*(p|div|h[1-6]|ul|ol|tr|section|article|blockquote|pre)\s*>", re.I)
_BREAK = re.compile(r"<\s*br\s*/?\s*>", re.I)
_LIST_ITEM = re.compile(r"<\s*li\b[^>]*>", re.I)
_SPACES = re.compile("[ \t\u00a0\u200b]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def unescape_markup(text: str, max_rounds: int = 2) -> str:
    for _ in range(max_rounds):
        if not _ESCAPED_TAG.search(text):
            break
        text = html_lib.unescape(text)
    return text


def html_to_text(markup: str | None) -> str | None:
    if not markup or not markup.strip():
        return None
    markup = unescape_markup(markup)
    markup = _BREAK.sub("\n", markup)
    markup = _LIST_ITEM.sub("\n- ", markup)
    markup = _BLOCK_END.sub("\n", markup)
    tree = HTMLParser(f"<body>{markup}</body>")
    for node in tree.css("script, style, noscript, button"):  # "Show more" toggles are not content
        node.decompose()
    body = tree.body
    text = body.text(separator="") if body is not None else ""
    lines = (_SPACES.sub(" ", line).strip() for line in text.splitlines())
    cleaned = _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
    return cleaned or None


def clean_inline(text: str | None) -> str | None:
    """One-line text: unescape entities and collapse whitespace."""
    if text is None:
        return None
    cleaned = _SPACES.sub(" ", html_lib.unescape(text).replace("\n", " ")).strip()
    return cleaned or None
