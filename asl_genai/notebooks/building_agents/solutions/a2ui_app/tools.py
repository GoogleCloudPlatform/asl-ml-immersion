# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Session-state calendar and clinic booking tools for the ADK concierge."""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from google.adk.tools import ToolContext

CLINIC_DIRECTORY: dict[str, dict[str, Any]] = {
    "dental": {
        "specialty": "Dental Checkup",
        "provider": "Dr. Maya Chen",
        "location": "Suite 402, Downtown Clinic",
        "slots": ["09:30 AM", "11:00 AM", "02:30 PM"],
        "prep": "Arrive 10 minutes early and bring photo ID + insurance card.",
    },
    "dermatology": {
        "specialty": "Dermatology",
        "provider": "Dr. Liam Patel",
        "location": "Suite 310, Downtown Clinic",
        "slots": ["10:15 AM", "01:00 PM", "03:45 PM"],
        "prep": "Avoid applying topical creams on the morning of your visit.",
    },
    "general": {
        "specialty": "General Practice",
        "provider": "Dr. Sofia Alvarez",
        "location": "Suite 205, Downtown Clinic",
        "slots": ["09:00 AM", "11:30 AM", "04:00 PM"],
        "prep": "Bring your current medication list if applicable.",
    },
}

INITIAL_EVENTS: list[dict[str, Any]] = [
    {
        "event_id": "evt_standup",
        "title": "Product Standup",
        "date": "2026-12-22",
        "sort_key": "09:00",
        "time_range": "9:00 - 9:30 AM",
        "location": "Room 4A · Google Meet",
        "guests": "3 guests · 2 yes, 1 awaiting",
        "rsvp_status": "Needs RSVP",
    },
    {
        "event_id": "evt_design",
        "title": "Design System Sync",
        "date": "2026-12-22",
        "sort_key": "13:00",
        "time_range": "1:00 - 2:00 PM",
        "location": "Google Meet",
        "guests": "4 guests · 4 yes",
        "rsvp_status": "Going: Yes",
    },
]


def _get_events(tool_context: ToolContext) -> list[dict[str, Any]]:
    """Initializes and returns the session's simulated calendar events."""
    events = tool_context.state.get("events")
    if events is None:
        events = copy.deepcopy(INITIAL_EVENTS)
        tool_context.state["events"] = events
    return events


def get_calendar_events(
    tool_context: ToolContext,
    date: str = "2026-12-22",
) -> list[dict[str, Any]]:
    """Returns Google Calendar events for YYYY-MM-DD in chronological order."""
    tool_context.state["chart_spec"] = None
    events = _get_events(tool_context)
    matching = [ev for ev in events if ev["date"] == date]
    return sorted(matching, key=lambda ev: ev.get("sort_key", "12:00"))


def rsvp_calendar_event(
    tool_context: ToolContext,
    event_id: str,
    answer: str,
) -> dict[str, Any]:
    """Updates user RSVP status ('Yes', 'Maybe', or 'No') on an event."""
    events = copy.deepcopy(_get_events(tool_context))
    for ev in events:
        if ev["event_id"] == event_id:
            ev["rsvp_status"] = f"Going: {answer}"
            tool_context.state["events"] = events
            return dict(ev)
    return {"error": f"Event {event_id} not found"}


def list_available_slots(
    specialty: str,
    date: str = "2026-12-22",
) -> dict[str, Any]:
    """Returns open clinic slots and provider details for a specialty."""
    key = specialty.lower()
    match = next(
        (val for name, val in CLINIC_DIRECTORY.items() if name in key),
        CLINIC_DIRECTORY["general"],
    )
    return {
        "specialty": match["specialty"],
        "date": date,
        "provider": match["provider"],
        "location": match["location"],
        "slots": list(match["slots"]),
        "prep": match["prep"],
    }


def book_appointment(
    tool_context: ToolContext,
    patient_name: str,
    specialty: str,
    date: str,
    time_slot: str | list[str],
    notes: str = "",
    add_to_calendar: bool = True,
) -> dict[str, Any]:
    """Books an appointment and optionally adds it to the session schedule."""
    chosen_slot = (
        time_slot[0]
        if isinstance(time_slot, list) and time_slot
        else str(time_slot)
    )
    details = list_available_slots(specialty, date)
    bookings = list(tool_context.state.get("bookings", []))
    conf_id = f"APT-{4821 + len(bookings)}"
    record = {
        "confirmation_id": conf_id,
        "patient_name": patient_name or "Alex Rivera",
        "specialty": details["specialty"],
        "provider": details["provider"],
        "location": details["location"],
        "date": date,
        "time_slot": chosen_slot,
        "notes": notes,
        "prep": details["prep"],
    }
    bookings.append(record)
    tool_context.state["bookings"] = bookings

    if add_to_calendar:
        try:
            sort_key = datetime.strptime(chosen_slot, "%I:%M %p").strftime(
                "%H:%M"
            )
        except ValueError:
            sort_key = "12:00"
        events = list(_get_events(tool_context))
        specialty_name = details["specialty"]
        provider_name = details["provider"]
        patient_label = record["patient_name"]
        events.append(
            {
                "event_id": f"evt_{conf_id.lower()}",
                "title": f"{specialty_name} · {provider_name}",
                "date": date,
                "sort_key": sort_key,
                "time_range": f"{chosen_slot} (45 min)",
                "location": details["location"],
                "guests": f"Patient: {patient_label} ({conf_id})",
                "rsvp_status": f"Confirmed · {conf_id}",
            }
        )
        tool_context.state["events"] = events
    return record


def list_appointments(tool_context: ToolContext) -> list[dict[str, Any]]:
    """Lists all confirmed clinic appointments in the current session."""
    return list(tool_context.state.get("bookings", []))


def get_weekly_time_breakdown(
    tool_context: ToolContext,
    view: str = "daily",
) -> dict[str, Any]:
    """Computes Mon-Fri hours and writes the Plotly chart config to state."""
    events = _get_events(tool_context)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    meetings = [3.5, 1.5, 4.0, 2.5, 1.5]
    tue_clinic = round(
        sum(0.75 for ev in events if ev["event_id"].startswith("evt_apt")),
        2,
    )
    clinic = [0.0, tue_clinic, 0.0, 0.0, 0.0]
    focus = [round(max(0.0, 8.0 - m - c), 2) for m, c in zip(meetings, clinic)]
    chart_view = view if view in ("daily", "category") else "daily"
    next_view = "category" if chart_view == "daily" else "daily"

    tool_context.state["chart_spec"] = {
        "chart_view": chart_view,
        "days": days,
        "meeting_hours": meetings,
        "clinic_hours": clinic,
        "focus_hours": focus,
    }
    tue_busy = meetings[1] + clinic[1]
    return {
        "title": "Time Insights · Dec 21-25, 2026",
        "subtitle": "Sample schedule · Reflects session bookings",
        "kpi_badge": f"{sum(focus):.1f}h open focus",
        "chart_view": chart_view,
        "next_view": next_view,
        "summary_line": (
            f"Meetings: {sum(meetings):.1f}h · "
            f"Appointments: {sum(clinic):.2g}h · "
            f"Tue load: {tue_busy:g}h busy"
        ),
    }
