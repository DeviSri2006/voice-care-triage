"""Session state machine for the voice-care triage call flow.

States:
    GREETING        -> Initial welcome, ask how we can help
    SYMPTOM_TRIAGE  -> Collect symptoms, detect emergencies vs routine
    LOCATION_CONFIRM-> Confirm user's city/area before booking/dispatch
    ACTION_EXECUTION-> Book clinic slot or simulate ambulance dispatch
    POST_CALL_SUMMARY -> Deliver structured summary for mobile/email
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class CallState(str, Enum):
    GREETING = "GREETING"
    SYMPTOM_TRIAGE = "SYMPTOM_TRIAGE"
    LOCATION_CONFIRM = "LOCATION_CONFIRM"
    ACTION_EXECUTION = "ACTION_EXECUTION"
    POST_CALL_SUMMARY = "POST_CALL_SUMMARY"


@dataclass
class SessionState:
    """Per-session conversational state and counters."""

    session_id: str
    state: CallState = CallState.GREETING
    language: Optional[str] = None  # "hindi" | "hinglish" | "english"
    symptoms: list[str] = field(default_factory=list)
    is_emergency: bool = False
    location_confirmed: bool = False
    confirmed_city: Optional[str] = None
    confirmed_area: Optional[str] = None
    action_taken: Optional[str] = None  # "clinic_booking" | "emergency_dispatch"
    action_details: dict = field(default_factory=dict)
    turn: int = 0
    unclear_count: int = 0  # consecutive unclear turns on a critical step
    summary: dict = field(default_factory=dict)

    def increment_turn(self) -> None:
        self.turn += 1

    def record_unclear(self) -> None:
        self.unclear_count += 1

    def reset_unclear(self) -> None:
        self.unclear_count = 0

    def should_fallback(self, max_unclear: int = 2) -> bool:
        """True if we've hit the two-strike fallback on a critical step."""
        return self.unclear_count >= max_unclear