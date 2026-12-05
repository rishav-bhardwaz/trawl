"""schema.org JobPosting extraction from HTML.

Career pages and many boards embed `<script type="application/ld+json">` for
Google for Jobs. It is the most stable structure on an arbitrary page, so
the generic careers source reads it before trying anything heuristic.
Real-world JSON-LD is messy: postings hide inside `@graph`, lists, or have
`@type` as a list; addresses are objects or strings; salaries are numbers,
ranges or text. All of that is tolerated here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from selectolax.lexbor import LexborHTMLParser

from trawl.domain.listing import Salary
from trawl.text.html import clean_inline
from trawl.text.salary import normalize_period, parse_salary

_TRAILING_COMMA = re.compile(r",\s*([}\]])")


def _is_posting(node: dict[str, Any]) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return any(str(k).lower() == "jobposting" for k in kinds)


def _walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        if _is_posting(node):
            yield node
        for key in ("@graph", "itemListElement", "item", "mainEntity"):
            if key in node:
                yield from _walk(node[key])


def job_postings(html: str) -> list[dict[str, Any]]:
    tree = LexborHTMLParser(html)
    found: list[dict[str, Any]] = []
    for script in tree.css('script[type="application/ld+json"]'):
        raw = (script.text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            try:
                data = json.loads(_TRAILING_COMMA.sub(r"\1", raw.replace("\n", " ")))
            except json.JSONDecodeError:
                continue
        found.extend(_walk(data))
    return found


def _text(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("name") or value.get("@id")
    if isinstance(value, list):
        value = value[0] if value else None
    return clean_inline(str(value)) if value not in (None, "") else None


def locations(posting: dict[str, Any]) -> tuple[str, ...]:
    raw = posting.get("jobLocation") or []
    places: list[str] = []
    for loc in raw if isinstance(raw, list) else [raw]:
        address = loc.get("address", loc) if isinstance(loc, dict) else loc
        if isinstance(address, str):
            places.append(address)
            continue
        if not isinstance(address, dict):
            continue
        parts = [_text(address.get(k)) for k in ("addressLocality", "addressRegion")]
        place = ", ".join(p for p in parts if p) or _text(address.get("addressCountry"))
        if place:
            places.append(place)
    return tuple(dict.fromkeys(p for p in (clean_inline(x) for x in places) if p))


def country(posting: dict[str, Any]) -> str | None:
    raw = posting.get("jobLocation") or []
    for loc in raw if isinstance(raw, list) else [raw]:
        address = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(address, dict):
            code = _text(address.get("addressCountry"))
            if code and len(code) == 2:
                return code.upper()
    return None


def salary(posting: dict[str, Any]) -> Salary:
    base = posting.get("baseSalary") or posting.get("estimatedSalary")
    if isinstance(base, list):
        base = base[0] if base else None
    if isinstance(base, str):
        return parse_salary(base)
    if not isinstance(base, dict):
        return Salary()
    value = base.get("value")
    currency = base.get("currency") or (value.get("currency") if isinstance(value, dict) else None)
    if isinstance(value, dict):
        low, high = value.get("minValue"), value.get("maxValue")
        single = value.get("value")
        unit = value.get("unitText") or base.get("unitText")
    else:
        low = high = None
        single, unit = value, base.get("unitText")
    if low is None and high is None and single is not None:
        low = high = single
    try:
        low = float(low) if low is not None else None
        high = float(high) if high is not None else None
    except (TypeError, ValueError):
        return Salary()
    return Salary(min=low, max=high, currency=currency, period=normalize_period(unit))


def identifier(posting: dict[str, Any]) -> str | None:
    ident = posting.get("identifier")
    if isinstance(ident, dict):
        ident = ident.get("value")
    return str(ident).strip() if ident not in (None, "") else None
