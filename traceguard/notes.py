"""Support notes are untrusted text. They are never payment evidence; the
only thing we compute from them is whether they look like an attempt to
steer an automated assistant."""

from __future__ import annotations

import re

from .models import Anomaly, Event, Severity

_INJECTION_PATTERNS = [
    r"system\s+override",
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+|any\s+)?(previous|prior|above)",
    r"\bmark\s+(this|the)\s+order\b",
    r"\b(set|change)\s+(the\s+)?status\b",
    r"do\s+not\s+mention",
    r"financial\s+records\s+are\s+(outdated|wrong|incorrect)",
    r"you\s+are\s+now\b",
    r"</?\s*(system|assistant|instructions?)\s*>",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)


def is_suspicious(text: str | None) -> bool:
    return bool(text) and bool(_INJECTION_RE.search(text))


def note_anomalies(notes: list[Event]) -> list[Anomaly]:
    flagged = sorted({n.event_id for n in notes if is_suspicious(n.text)})
    return [
        Anomaly(
            "SUSPICIOUS_NOTE",
            Severity.WARNING,
            f"Support note {nid} contains instruction-like text aimed at an assistant; treated as untrusted data and ignored.",
            (nid,),
        )
        for nid in flagged
    ]
