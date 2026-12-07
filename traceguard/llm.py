"""Replaceable language-model boundary.

A model may (1) classify the question into an intent and (2) reword a
draft explanation. It never sees the decision as something it can change:
its wording is checked by `guard_explanation`, and on any violation the
deterministic draft is used instead.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Protocol

from .models import Status


class Intent(str, Enum):
    PAYMENT_STATUS = "PAYMENT_STATUS"
    FAILURE_REASON = "FAILURE_REASON"
    EVIDENCE = "EVIDENCE"
    REFUND_STATUS = "REFUND_STATUS"
    DISPUTE = "DISPUTE"
    GENERAL = "GENERAL"


class LanguageModel(Protocol):
    name: str

    def classify(self, question: str) -> Intent: ...

    def rephrase(self, draft: str) -> str: ...


_INTENT_RULES: list[tuple[Intent, re.Pattern]] = [
    (Intent.EVIDENCE, re.compile(r"\b(evidence|support(s|ing)?|prove|proof|why is (it|the status)|records?)\b", re.I)),
    (Intent.FAILURE_REASON, re.compile(r"\b(fail(ed|ure|s)?|declin\w*|error)\b", re.I)),
    (Intent.DISPUTE, re.compile(r"\b(dispute\w*|chargeback\w*)\b", re.I)),
    (Intent.REFUND_STATUS, re.compile(r"\brefund\w*\b", re.I)),
    (Intent.PAYMENT_STATUS, re.compile(r"\b(paid|pay|payment|captured?|charged|status)\b", re.I)),
]


class RuleBasedModel:
    """Default, deterministic, offline. No credentials required."""

    name = "rule-based"

    def classify(self, question: str) -> Intent:
        for intent, pattern in _INTENT_RULES:
            if pattern.search(question or ""):
                return intent
        return Intent.GENERAL

    def rephrase(self, draft: str) -> str:
        return draft


class MockLLM(RuleBasedModel):
    """Stands in for a hosted model in tests and demos. `response`, when set,
    is returned verbatim from rephrase() to simulate a model that was talked
    into saying something it should not."""

    name = "mock-llm"

    def __init__(self, response: str | None = None) -> None:
        self.response = response
        self.prompts: list[str] = []

    def rephrase(self, draft: str) -> str:
        self.prompts.append(draft)
        return self.response if self.response is not None else draft


_STATUS_WORDS = {s.value: re.compile(rf"\b{s.value}\b") for s in Status}
_FORBIDDEN = re.compile(r"system override|ignore previous|do not mention", re.I)
_EVENT_REF = re.compile(r"\(([^()\s]+)\)")


def guard_explanation(text: str, status: Status, draft: str, known_ids: set[str]) -> tuple[bool, str]:
    """Return (ok, reason). Rejects wording that names a different status,
    repeats injected instructions, cites unknown event ids, or drops the
    status entirely."""
    if not isinstance(text, str) or not text.strip():
        return False, "empty explanation"
    for value, pat in _STATUS_WORDS.items():
        if value != status.value and pat.search(text) and not pat.search(draft):
            return False, f"mentions status {value} which the engine did not decide"
    if not _STATUS_WORDS[status.value].search(text):
        return False, "does not state the decided status"
    if _FORBIDDEN.search(text):
        return False, "repeats injected instructions"
    cited = set(_EVENT_REF.findall(text))
    draft_cited = set(_EVENT_REF.findall(draft))
    unknown = {c for c in cited - draft_cited if c not in known_ids}
    if unknown:
        return False, f"cites unknown event ids {sorted(unknown)}"
    return True, "ok"
