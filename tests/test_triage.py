"""Unit tests for the voice-care triage module.

Covers:
    1. Emergency breathing distress (Hindi): "Meri maa ko saans lene mein
       takleef hai, jaldi madad bhejiye"
    2. Routine doctor appointment booking (English)
    3. Location confirmation
    4. Low-confidence clarification
    5. Two-strike fallback on unclear turns
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.state import SessionState, CallState
from app import triage
from app import services


# --------------------------------------------------------------------------- #
# 1. Emergency breathing distress (Hindi)
# --------------------------------------------------------------------------- #
def test_emergency_breathing_distress_hindi():
    state = SessionState(session_id="s1")
    text = "Meri maa ko saans lene mein takleef hai, jaldi madad bhejiye"
    result = triage.triage(text, state)

    assert result.is_emergency is True
    assert result.language in ("hinglish", "hindi")
    assert "breathing trouble" in result.symptoms
    assert result.needs_confirmation is False
    assert result.fallback is False
    assert state.is_emergency is True


# --------------------------------------------------------------------------- #
# 2. Routine doctor appointment booking (English)
# --------------------------------------------------------------------------- #
def test_routine_doctor_appointment_english():
    state = SessionState(session_id="s2")
    text = "I need to book an appointment with a doctor"
    result = triage.triage(text, state)

    assert result.is_trigger is True
    assert result.is_emergency is False
    assert result.language == "english"
    assert result.needs_confirmation is False
    assert result.fallback is False

    # Match a clinic slot
    match = services.book_clinic_slot("New Delhi", "General Medicine")
    assert match.kind == "clinic"
    assert match.provider["name"] != ""
    assert match.slot is not None


# --------------------------------------------------------------------------- #
# 3. Location confirmation
# --------------------------------------------------------------------------- #
def test_location_confirmation():
    loc = services.confirm_location("New Delhi", "Karol Bagh")
    assert loc.matched is True
    assert loc.city == "New Delhi"
    assert loc.area == "Karol Bagh"
    assert "confirmed" in loc.message.lower()

    # Unknown city still accepted but flagged
    loc2 = services.confirm_location("Atlantis", "Nowhere")
    assert loc2.city == "Atlantis"


# --------------------------------------------------------------------------- #
# 4. Low-confidence clarification
# --------------------------------------------------------------------------- #
def test_low_confidence_clarification():
    state = SessionState(session_id="s3")
    result = triage.triage("maybe something", state, low_confidence_mode=True)

    assert result.needs_confirmation is True
    assert result.confirmation_question is not None
    assert result.confidence < 0.55
    assert state.unclear_count == 1


# --------------------------------------------------------------------------- #
# 5. Two-strike fallback on unclear turns
# --------------------------------------------------------------------------- #
def test_two_strike_fallback():
    state = SessionState(session_id="s4")
    # First unclear turn
    r1 = triage.triage("maybe something", state, low_confidence_mode=True)
    assert r1.fallback is False
    assert state.unclear_count == 1

    # Second unclear turn -> fallback
    r2 = triage.triage("not sure again", state, low_confidence_mode=True)
    assert r2.fallback is True
    assert state.unclear_count == 2


# --------------------------------------------------------------------------- #
# State machine progression (start -> triage -> location -> action -> summary)
# --------------------------------------------------------------------------- #
def test_state_machine_progression():
    state = SessionState(session_id="s5", state=CallState.GREETING)

    # Greeting -> symptom triage
    state.state = CallState.SYMPTOM_TRIAGE

    # Emergency detected -> location confirm
    text = "Meri maa ko saans lene mein takleef hai, jaldi madad bhejiye"
    result = triage.triage(text, state)
    assert result.is_emergency is True
    state.state = CallState.LOCATION_CONFIRM

    # Location confirm -> action execution
    loc = services.confirm_location("Gurugram", "Sector 44")
    state.confirmed_city = loc.city
    state.confirmed_area = loc.area
    state.location_confirmed = True
    state.state = CallState.ACTION_EXECUTION

    # Emergency dispatch
    match = services.dispatch_emergency(state.confirmed_city)
    assert match.kind == "emergency"
    assert match.provider["name"] != ""

    # Build summary
    summary = services.build_summary(state, match)
    assert summary["session_id"] == "s5"
    assert summary["is_emergency"] is True
    assert summary["location"]["city"] == "Gurugram"