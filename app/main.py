"""FastAPI voice-care triage assistant.

Endpoints:
    GET     /health
    POST    /api/call/start      - begin a new call session
    POST    /api/call/turn       - process one user turn (text or simulated voice)
    POST    /api/call/summary    - get the post-call summary
    GET     /                    - serve the browser UI (static/index.html)
    GET     /app.js              - serve the browser JS (static/app.js)
"""

from __future__ import annotations

import os
import uuid
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .state import CallState, SessionState
from . import triage as triage_mod
from . import services


app = FastAPI(title="Voice Care Triage", version="0.2.0")

# In-memory session store (self-contained, no external DB)
SESSIONS: dict[str, SessionState] = {}

STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")


# --------------------------------------------------------------------------- #
# Request / response models
# --------------------------------------------------------------------------- #
class CallStartRequest(BaseModel):
    language: Optional[str] = None  # "hindi" | "hinglish" | "english" | None


class CallStartResponse(BaseModel):
    session_id: str
    state: str
    prompt: str


class CallTurnRequest(BaseModel):
    session_id: str
    text: str
    low_confidence: bool = False  # "Simulate low confidence / noise" toggle


class CallTurnResponse(BaseModel):
    session_id: str
    state: str
    language: Optional[str]
    symptoms: list[str]
    is_emergency: bool
    confidence: float
    needs_confirmation: bool
    confirmation_question: Optional[str]
    fallback: bool
    prompt: str
    action_taken: Optional[str]
    action_details: dict
    done: bool


class CallSummaryRequest(BaseModel):
    session_id: str


class CallSummaryResponse(BaseModel):
    session_id: str
    summary: dict


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _prompt_for_state(state: SessionState, result: Optional[triage_mod.TriageResult]) -> str:
    """Build a short, calm, jargon-free spoken/on-screen prompt."""
    if result and result.fallback:
        if state.language == "hindi":
            return "मैं आपकी मदद नहीं कर पा रहा हूं। कृपया सीधे अपने नजदीकी अस्पताल या एम्बुलेंस से संपर्क करें।"
        if state.language == "hinglish":
            return "I'm unable to help further. Please contact your nearest hospital or ambulance directly."
        return "I'm unable to help further. Please contact your nearest hospital or ambulance directly."

    if state.state == CallState.GREETING:
        if state.language == "hindi":
            return "नमस्ते। मैं वॉयस केयर ट्रायज से बोल रहा हूं। बताइए, आपको क्या समस्या है?"
        if state.language == "hinglish":
            return "Hello. This is Voice Care Triage. Please tell me your problem."
        return "Hello. This is Voice Care Triage. Please tell me your problem."

    if state.state == CallState.SYMPTOM_TRIAGE:
        if result and result.needs_confirmation:
            return result.confirmation_question or "Could you tell me more?"
        if state.is_emergency:
            if state.language == "hindi":
                return "यह इमरजेंसी लग रहा है। मैं आपको नजदीकी अस्पताल या एम्बुलेंस से जोड़ता हूं।"
            if state.language == "hinglish":
                return "This looks like an emergency. I'll connect you to the nearest hospital or ambulance."
            return "This looks like an emergency. I'll connect you to the nearest hospital or ambulance."
        if state.language == "hindi":
            return "क्या आपको डॉक्टर की अपॉइंटमेंट चाहिए?"
        if state.language == "hinglish":
            return "Do you need a doctor appointment?"
        return "Do you need a doctor appointment?"

    if state.state == CallState.LOCATION_CONFIRM:
        if state.language == "hindi":
            return "कृपया अपना शहर और इलाका बताएं ताकि मैं जगह की पुष्टि कर सकूं।"
        if state.language == "hinglish":
            return "Please tell me your city and area so I can confirm your location."
        return "Please tell me your city and area so I can confirm your location."

    if state.state == CallState.ACTION_EXECUTION:
        return "Processing your request. Please wait."

    if state.state == CallState.POST_CALL_SUMMARY:
        details_msg = (state.action_details or {}).get("message")
        if details_msg:
            return details_msg
        if state.language == "hindi":
            return "आपकी कॉल का सारांश तैयार है। नीचे मोबाइल और ईमेल सारांश देखें।"
        if state.language == "hinglish":
            return "Your call summary is ready. See the mobile and email summary below."
        return "Your call summary is ready. See the mobile and email summary below."

    return "Thank you for calling Voice Care Triage."


def _greeting_prompt(language: Optional[str]) -> str:
    if language == "hindi":
        return "नमस्ते। मैं वॉयस केयर ट्रायज से बोल रहा हूं। बताइए, आपको क्या समस्या है?"
    if language == "hinglish":
        return "Hello. This is Voice Care Triage. Please tell me your problem."
    return "Hello. This is Voice Care Triage. Please tell me your problem."


def _normalize_summary(state: SessionState, raw_summary: dict) -> dict:
    """Ensure top-level message, provider, and slot keys exist for the UI."""
    summary = dict(raw_summary or {})
    details = dict(state.action_details or {})
    if not summary.get("message") and details.get("message"):
        summary["message"] = details["message"]
    if "provider" not in summary and details.get("provider"):
        summary["provider"] = details["provider"]
    if "slot" not in summary and details.get("slot"):
        summary["slot"] = details["slot"]
    return summary


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/call/start", response_model=CallStartResponse)
def call_start(req: CallStartRequest):
    session_id = str(uuid.uuid4())
    state = SessionState(session_id=session_id, state=CallState.GREETING, language=req.language)
    SESSIONS[session_id] = state
    prompt = _greeting_prompt(req.language)
    return CallStartResponse(
        session_id=session_id,
        state=state.state.value,
        prompt=prompt,
    )


@app.post("/api/call/turn", response_model=CallTurnResponse)
def call_turn(req: CallTurnRequest):
    state = SESSIONS.get(req.session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")

    state.increment_turn()
    state_at_start = state.state
    result: Optional[triage_mod.TriageResult] = None
    loc_message: Optional[str] = None

    if state_at_start in (CallState.GREETING, CallState.SYMPTOM_TRIAGE):
        result = triage_mod.triage(req.text, state, low_confidence_mode=req.low_confidence)

        if state_at_start == CallState.GREETING:
            if result.fallback:
                state.state = CallState.POST_CALL_SUMMARY
                state.action_taken = "fallback"
                state.action_details = {
                    "message": "Unable to determine request after two unclear turns. "
                    "Advised to contact nearest hospital / ambulance directly.",
                }
            elif result.is_emergency or result.is_trigger:
                state.state = CallState.LOCATION_CONFIRM
            else:
                state.state = CallState.SYMPTOM_TRIAGE

        elif state_at_start == CallState.SYMPTOM_TRIAGE:
            if result.fallback:
                state.state = CallState.POST_CALL_SUMMARY
                state.action_taken = "fallback"
                state.action_details = {
                    "message": "Unable to determine request after two unclear turns. "
                    "Advised to contact nearest hospital / ambulance directly.",
                }
            elif result.is_emergency or result.is_trigger:
                state.state = CallState.LOCATION_CONFIRM
            else:
                state.state = CallState.SYMPTOM_TRIAGE

    elif state_at_start == CallState.LOCATION_CONFIRM:
        loc = services.confirm_location(req.text, "")
        state.confirmed_city = loc.city or req.text.strip()
        state.confirmed_area = loc.area
        state.location_confirmed = loc.matched
        if not loc.matched:
            # Stay in LOCATION_CONFIRM and ask for a valid location
            state.state = CallState.LOCATION_CONFIRM
            loc_message = loc.message
        else:
            state.state = CallState.ACTION_EXECUTION
            loc_message = None

    if state.state == CallState.ACTION_EXECUTION:
        if state.is_emergency:
            match = services.dispatch_emergency(state.confirmed_city or "")
            state.action_taken = "emergency_dispatch"
            state.action_details = {
                "provider": match.provider,
                "message": match.message,
            }
        else:
            specialty = None
            match = services.book_clinic_slot(state.confirmed_city or "", specialty)
            state.action_taken = "clinic_booking"
            state.action_details = {
                "provider": match.provider,
                "slot": match.slot,
                "message": match.message,
            }
        state.state = CallState.POST_CALL_SUMMARY

    # Use confirmation message when re-asking for location after a bad match
    if state.state == CallState.LOCATION_CONFIRM and loc_message:
        prompt = loc_message
    else:
        prompt = _prompt_for_state(state, result)

    return CallTurnResponse(
        session_id=state.session_id,
        state=state.state.value,
        language=state.language,
        symptoms=state.symptoms,
        is_emergency=state.is_emergency,
        confidence=result.confidence if result else 1.0,
        needs_confirmation=result.needs_confirmation if result else False,
        confirmation_question=result.confirmation_question if result else None,
        fallback=result.fallback if result else False,
        prompt=prompt,
        action_taken=state.action_taken,
        action_details=state.action_details,
        done=state.state == CallState.POST_CALL_SUMMARY,
    )


@app.post("/api/call/summary", response_model=CallSummaryResponse)
def call_summary(req: CallSummaryRequest):
    state = SESSIONS.get(req.session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    summary = _normalize_summary(state, services.build_summary(state))
    return CallSummaryResponse(session_id=state.session_id, summary=summary)


# --------------------------------------------------------------------------- #
# Static UI
# --------------------------------------------------------------------------- #
@app.get("/", include_in_schema=False)
def ui():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/app.js", include_in_schema=False)
def app_js():
    return FileResponse(os.path.join(STATIC_DIR, "app.js"), media_type="application/javascript")