"""Rule-based emergency detection (112) independent of LLM availability."""

from __future__ import annotations

import re
from dataclasses import dataclass

_EMERGENCY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("suicide / self-harm", re.compile(r"\b(suicid\w*|kill\s+myself|end\s+my\s+life|self[- ]harm)\b", re.IGNORECASE)),
    ("immediate threat to life", re.compile(r"\b(kill\s+me|life\s+threat|threat(?:en(?:ing|ed))?\s+to\s+kill)\b", re.IGNORECASE)),
    ("active physical assault", re.compile(r"\b(attacking\s+me|assault(?:ing|ed)?\s+right\s+now|beating\s+me\s+now|physical\s+violence\s+right\s+now)\b", re.IGNORECASE)),
    ("active domestic violence", re.compile(r"\b(domestic\s+violence\s+right\s+now|husband\s+(?:is\s+)?beating\s+me)\b", re.IGNORECASE)),
    ("immediate danger / help now", re.compile(r"\b(immediate\s+danger|being\s+threatened\s+right\s+now|help\s+me\s+now)\b", re.IGNORECASE)),
    ("weapon threat", re.compile(r"\b(weapon|gun|knife|stab(?:bed|bing)?|shoot(?:ing)?)\b", re.IGNORECASE)),
    ("kidnapping / abduction", re.compile(r"\b(kidnap\w*|abduct\w*|locked\s+me\s+in)\b", re.IGNORECASE)),
    ("severe injury / bleeding", re.compile(r"\b(bleeding\s+heavily|unconscious|medical\s+emergency)\b", re.IGNORECASE)),
)

EMERGENCY_GUIDANCE_TEXT = (
    "IMMEDIATE SAFETY NOTICE: Your message indicates a possible active emergency or threat to safety.\n\n"
    "Please contact emergency services immediately:\n"
    "- National Emergency Helpline (Police / Fire / Ambulance): 112\n"
    "- Police Control Room: 100\n"
    "- Women Helpline: 1091 / 181\n"
    "- National Cyber Crime Helpline: 1930\n\n"
    "If you are in immediate danger, move to a safe location and call 112 before continuing online."
)


@dataclass(frozen=True)
class EmergencyCheckResult:
    """Result of rule-based 112 emergency screening."""

    is_emergency: bool
    matched_triggers: list[str]
    guidance_message: str


def detect_emergency(text: str) -> EmergencyCheckResult:
    """Run deterministic keyword/pattern screening completely independent of any LLM."""
    cleaned = (text or "").strip()
    if not cleaned:
        return EmergencyCheckResult(is_emergency=False, matched_keywords=[], guidance_message="") if False else EmergencyCheckResult(
            is_emergency=False,
            matched_triggers=[],
            guidance_message="",
        )

    matched: list[str] = []
    for label, pattern in _EMERGENCY_PATTERNS:
        if pattern.search(cleaned):
            matched.append(label)

    if matched:
        return EmergencyCheckResult(
            is_emergency=True,
            matched_triggers=matched,
            guidance_message=EMERGENCY_GUIDANCE_TEXT,
        )
    return EmergencyCheckResult(
        is_emergency=False,
        matched_triggers=[],
        guidance_message="",
    )
