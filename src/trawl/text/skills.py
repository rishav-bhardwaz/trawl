"""Skill tagging against a configurable vocabulary.

A vocabulary maps a canonical skill to the phrasings that mean it:
`{"AutoCAD": ["autocad", "auto cad"], "Primavera P6": ["primavera", "p6"]}`.
Matching is whole-word and case-insensitive; results are in vocabulary order
so the same text always yields the same tuple.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

DEFAULT_VOCABULARY: dict[str, list[str]] = {
    "AutoCAD": ["autocad", "auto cad"],
    "Revit": ["revit"],
    "BIM": ["bim", "building information modelling", "building information modeling"],
    "Navisworks": ["navisworks"],
    "STAAD Pro": ["staad", "staad pro", "staad.pro"],
    "ETABS": ["etabs"],
    "Primavera P6": ["primavera", "p6"],
    "MS Project": ["ms project", "microsoft project"],
    "Quantity Surveying": ["quantity surveying", "quantity surveyor", "boq", "bill of quantities"],
    "Estimation": ["estimation", "cost estimation", "estimating"],
    "MEP": ["mep", "mechanical electrical plumbing"],
    "HVAC": ["hvac"],
    "Site Execution": ["site execution", "site supervision"],
    "QA/QC": ["qa/qc", "qaqc", "quality control", "quality assurance"],
    "HSE": ["hse", "health and safety", "ehs"],
    "SAP": ["sap"],
    "Excel": ["excel", "ms excel"],
    "Python": ["python"],
    "SQL": ["sql"],
}


class SkillMatcher:
    def __init__(self, vocabulary: Mapping[str, Iterable[str]] = DEFAULT_VOCABULARY) -> None:
        self._patterns: list[tuple[str, re.Pattern[str]]] = []
        for skill, phrases in vocabulary.items():
            alternatives = sorted(
                {p.strip().lower() for p in [skill, *phrases] if p.strip()}, key=len, reverse=True
            )
            body = "|".join(re.escape(a).replace(r"\ ", r"[\s-]+") for a in alternatives)
            self._patterns.append(
                (skill, re.compile(rf"(?<![\w/]){'(?:' + body + ')'}(?![\w/])", re.I))
            )

    def __call__(self, *texts: str | None) -> tuple[str, ...]:
        joined = "\n".join(t for t in texts if t)
        if not joined:
            return ()
        return tuple(skill for skill, pattern in self._patterns if pattern.search(joined))
