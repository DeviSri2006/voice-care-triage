"""Service layer: location confirmation, clinic/doctor matching,
emergency ambulance/hospital dispatch simulation, and post-call summary
payload construction for mobile and email."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from typing import Optional

from .state import CallState, SessionState


DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "providers.json")


def _load_providers() -> dict:
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@dataclass
class LocationConfirm:
    city: str
    area: str
    matched: bool
    message: str


@dataclass
class MatchResult:
    kind: str  # "clinic" | "emergency"
    provider: dict
    slot: Optional[str] = None
    message: str = ""


def confirm_location(city: str, area: str) -> LocationConfirm:
    """Confirm a user's location in plain words.

    We match against known cities/areas in providers.json. If the city is
    unknown we flag it so the caller can ask again instead of proceeding.
    """
    providers = _load_providers()
    cities = sorted({
        c["city"].lower() for c in providers["clinics"]
    } | {
        c["city"].lower() for c in providers["emergency_centers"]
    })
    city_lower = city.strip().lower()
    city_match = city_lower in cities
    area_match = any(
        a.strip().lower() == area.strip().lower()
        for a in _all_areas(providers)
    )

    # A location is confirmed when the city is known; area is optional context
    matched = city_match

    if city_match and area_match:
        message = f"Got it — {city}, {area}. I've confirmed your location."
    elif city_match:
        message = f"I know {city}, but I'm not sure about the area '{area}'. Shall I still use it?"
    else:
        cities_list = ", ".join(c.title() for c in cities)
        message = (
            f"I don't have clinic data for '{city}' yet. "
            f"Available cities: {cities_list}. "
            f"Please tell me a valid city and area."
        )

    return LocationConfirm(
        city=city.strip(),
        area=area.strip(),
        matched=matched,
        message=message,
    )


def _all_areas(providers: dict) -> list[str]:
    areas = []
    for c in providers["clinics"]:
        areas.append(c["area"])
    for e in providers["emergency_centers"]:
        areas.append(e["area"])
    return areas


def find_nearest_clinic(city: str, specialty: Optional[str] = None) -> Optional[dict]:
    """Find the nearest clinic in a city, optionally filtered by specialty."""
    providers = _load_providers()
    matches = [
        c
        for c in providers["clinics"]
        if c["city"].lower() == city.strip().lower()
    ]
    if specialty:
        matches = [
            c for c in matches if c["specialty"].lower() == specialty.lower()
        ]
    if not matches:
        return None
    # Return the one with the shortest wait time (proxy for "nearest/soonest")
    return sorted(matches, key=lambda c: c["wait_time_min"])[0]


def find_emergency_center(city: str) -> Optional[dict]:
    """Find an emergency triage center in a city."""
    providers = _load_providers()
    matches = [
        e
        for e in providers["emergency_centers"]
        if e["city"].lower() == city.strip().lower()
    ]
    if not matches:
        return None
    return sorted(matches, key=lambda e: e["wait_time_min"])[0]


def book_clinic_slot(city: str, specialty: Optional[str] = None) -> MatchResult:
    """Match a clinic/doctor slot (simulated booking)."""
    clinic = find_nearest_clinic(city, specialty)
    if not clinic:
        return MatchResult(
            kind="clinic",
            provider={},
            message=f"I couldn't find a clinic in {city}. Please try another city.",
        )
    slot = clinic["slots"][0] if clinic["slots"] else None
    return MatchResult(
        kind="clinic",
        provider=clinic,
        slot=slot,
        message=(
            f"Booked with {clinic['doctor']} ({clinic['specialty']}) at "
            f"{clinic['name']}, {clinic['area']}, {clinic['city']}. "
            f"Slot: {slot}. Wait: ~{clinic['wait_time_min']} min. "
            f"Contact: {clinic['contact']}."
        ),
    )


def dispatch_emergency(city: str) -> MatchResult:
    """Simulate emergency ambulance / hospital triage dispatch."""
    center = find_emergency_center(city)
    if not center:
        return MatchResult(
            kind="emergency",
            provider={},
            message=(
                f"I couldn't find an emergency center in {city}. "
                "Please call your local emergency number immediately."
            ),
        )
    return MatchResult(
        kind="emergency",
        provider=center,
        message=(
            f"Emergency dispatch simulated to {center['name']}, "
            f"{center['area']}, {center['city']} ({center['type']}). "
            f"Estimated wait: ~{center['wait_time_min']} min. "
            f"Contact: {center['contact']}. Ambulance: {center['ambulance']}."
        ),
    )


def build_summary(state: SessionState, match: Optional[MatchResult] = None) -> dict:
    """Build a structured post-call summary payload for mobile and email."""
    summary = {
        "session_id": state.session_id,
        "language": state.language,
        "symptoms": state.symptoms,
        "is_emergency": state.is_emergency,
        "location": {
            "city": state.confirmed_city,
            "area": state.confirmed_area,
            "confirmed": state.location_confirmed,
        },
        "action_taken": state.action_taken,
        "action_details": state.action_details,
        "turn": state.turn,
    }
    if match is not None:
        summary["provider"] = match.provider
        summary["slot"] = match.slot
        summary["message"] = match.message
    state.summary = summary
    return summary