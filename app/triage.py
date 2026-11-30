"""Triage logic: trigger detection, language/code-switch detection,
emergency vs routine classification, and low-confidence handling with
a two-strike fallback."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


# Trigger words that indicate a request for a doctor / appointment
TRIGGER_WORDS = [
    "doctor", "appointment", "clinic", "booking", "book",
    "daktar", "daftar", "slot", "consult",
]

# Romanized Hindi / Hinglish cue words commonly used in code-switching
HINGLISH_HINDI_CUES = [
    "madad", "saans", "takleef", "bhejiye", "jaldi", "maa",
    "papa", "dadi", "nani", "bhai", "behen", "beti", "beta",
    "hospital", "ambulance", "dard", "bukhar", "sardi", "khansi",
    "chest", "seena", "khoon", "behoshi", "besh", "reaction",
]

# Red-flag emergency symptom keywords (English + Hinglish/Hindi)
EMERGENCY_KEYWORDS = [
    "breath", "saans", "respir", "suffocat", "choking", "ghut",
    "chest pain", "seena dard", "seene mein", "heart attack",
    "bleeding", "khoon", "haemorrhage", "blood loss",
    "unconscious", "behoshi", "behos", "unresponsive", "not responding",
    "emergency", "urgent", "critical", "serious", "jaldi", "immediately",
    "breathing problem", "breathlessness", "gasping", "can't breathe",
    "severe pain", "major injury", "accident", "collapse",
]

# Low-confidence / ambiguous markers
LOW_CONFIDENCE_MARKERS = [
    "maybe", "perhaps", "not sure", "confused", "kya", "what",
    "how", "kaise", "kahan", "where", "which", "kon",
]


@dataclass
class TriageResult:
    language: str
    is_trigger: bool
    is_emergency: bool
    confidence: float  # 0.0 - 1.0
    symptoms: list[str]
    needs_confirmation: bool
    confirmation_question: Optional[str]
    fallback: bool


def detect_language(text: str) -> str:
    """Detect Hindi / Hinglish / English from user input.

    - Devanagari script => hindi
    - Romanized Hindi/Hinglish cue words => hinglish
    - Otherwise => english
    """
    if re.search(r"[\u0900-\u097F]", text):
        return "hindi"
    lowered = text.lower()
    for cue in HINGLISH_HINDI_CUES:
        if cue in lowered:
            return "hinglish"
    return "english"


def detect_trigger(text: str) -> bool:
    """Return True if the user is asking for a doctor or appointment."""
    lowered = text.lower()
    for word in TRIGGER_WORDS:
        if word in lowered:
            return True
    return False


def detect_emergency(text: str) -> bool:
    """Return True if the input contains red-flag emergency symptoms."""
    lowered = text.lower()
    for kw in EMERGENCY_KEYWORDS:
        if kw in lowered:
            return True
    return False


def assess_confidence(text: str, is_emergency: bool, is_trigger: bool) -> float:
    """Heuristic confidence score for how well we understood the input."""
    lowered = text.lower()
    score = 0.5  # base

    if is_emergency:
        score += 0.35
    if is_trigger:
        score += 0.25

    # Penalize ambiguity markers (only significant ones)
    for marker in ("maybe", "perhaps", "not sure", "confused"):
        if marker in lowered:
            score -= 0.15

    # Very short inputs are less confident
    if len(text.strip()) < 3:
        score -= 0.2

    return max(0.0, min(1.0, score))


def extract_symptoms(text: str) -> list[str]:
    """Pull out symptom-related words from the input for the record."""
    lowered = text.lower()
    found: list[str] = []
    symptom_map = {
        "saans": "breathing trouble",
        "breath": "breathing trouble",
        "chest pain": "chest pain",
        "seena dard": "chest pain",
        "headache": "headache",
        "head pain": "headache",
        "khansi": "cough",
        "cough": "cough",
        "bukhar": "fever",
        "fever": "fever",
        "dard": "pain",
        "pain": "pain",
        "khoon": "bleeding",
        "bleeding": "bleeding",
        "behoshi": "unresponsiveness",
        "unconscious": "unresponsiveness",
    }
    for key, label in symptom_map.items():
        if key in lowered and label not in found:
            found.append(label)
    return found


def triage(text: str, state, low_confidence_mode: bool = False) -> TriageResult:
    """Run triage on a user utterance and return a structured result.

    Rules:
        1. Never silently guess critical symptoms/locations/booking choices.
        2. When confidence is low, ask a focused confirmation question.
        3. After two unclear turns on a critical step, escalate/fallback.
    """
    text = (text or "").strip()
    language = detect_language(text)
    is_trigger = detect_trigger(text)
    is_emergency = detect_emergency(text)

    # In low-confidence / noise mode, degrade confidence deliberately
    if low_confidence_mode:
        confidence = 0.35
    else:
        confidence = assess_confidence(text, is_emergency, is_trigger)

    existing_symptoms = list(getattr(state, "symptoms", None) or [])
    newly_found = extract_symptoms(text)
    symptoms = existing_symptoms + [s for s in newly_found if s not in existing_symptoms]
    state.symptoms = symptoms
    state.language = language

    needs_confirmation = False
    confirmation_question = None
    fallback = False

    # Emergency short-circuit: high confidence emergency => act immediately
    if is_emergency and confidence >= 0.6:
        state.is_emergency = True
        state.reset_unclear()
        return TriageResult(
            language=language,
            is_trigger=is_trigger,
            is_emergency=True,
            confidence=confidence,
            symptoms=symptoms,
            needs_confirmation=False,
            confirmation_question=None,
            fallback=False,
        )

    # Low confidence => ask for clarification, count the unclear turn
    if confidence < 0.55 or low_confidence_mode:
        state.record_unclear()
        needs_confirmation = True
        if language == "hindi":
            confirmation_question = "कृपया अपनी समस्या फिर से बताएं। क्या यह सांस की तकलीफ या कोई और समस्या है?"
        elif language == "hinglish":
            confirmation_question = "Could you please repeat your problem? Is it breathing trouble (saans ki takleef) or something else?"
        else:
            confirmation_question = "Could you please repeat your problem? Is it breathing trouble or something else?"
        fallback = state.should_fallback(max_unclear=2)
        return TriageResult(
            language=language,
            is_trigger=is_trigger,
            is_emergency=False,
            confidence=confidence,
            symptoms=symptoms,
            needs_confirmation=True,
            confirmation_question=confirmation_question,
            fallback=fallback,
        )

    # High confidence but not clearly emergency or trigger => clarify gently
    if not is_emergency and not is_trigger:
        state.record_unclear()
        needs_confirmation = True
        if language == "hindi":
            confirmation_question = "मैं समझ नहीं पाया। क्या आपको डॉक्टर की अपॉइंटमेंट चाहिए या इमरजेंसी मदद?"
        elif language == "hinglish":
            confirmation_question = "I'm not sure I understood. Do you need a doctor appointment or emergency help?"
        else:
            confirmation_question = "I'm not sure I understood. Do you need a doctor appointment or emergency help?"
        fallback = state.should_fallback(max_unclear=2)
        return TriageResult(
            language=language,
            is_trigger=is_trigger,
            is_emergency=False,
            confidence=confidence,
            symptoms=symptoms,
            needs_confirmation=True,
            confirmation_question=confirmation_question,
            fallback=fallback,
        )

    # Clear trigger (routine doctor appointment) => proceed
    state.reset_unclear()
    return TriageResult(
        language=language,
        is_trigger=is_trigger,
        is_emergency=False,
        confidence=confidence,
        symptoms=symptoms,
        needs_confirmation=False,
        confirmation_question=None,
        fallback=False,
    )