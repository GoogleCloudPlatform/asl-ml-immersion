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
"""Google ADK multi-turn schedule & clinic concierge with A2UI templates."""

from __future__ import annotations

import asyncio
import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import google.auth
from a2ui.agent import (
    A2uiGenerator,
    A2uiPart,
    CatalogConfig,
    ErrorPart,
    MacroExpander,
    TextPart,
    read_renderer_capabilities,
    to_message_dicts,
)
from a2ui.core.basic_catalog import BasicCatalog
from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import InMemoryRunner
from google.genai import types
from templates import (  # pylint: disable=import-error
    AppointmentPassCard,
    CalendarEventRow,
    OpenSlotsCard,
    ScheduleInsightsCard,
    SlotBookingCard,
)

if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
    _, _project_id = google.auth.default()
    if _project_id:
        os.environ["GOOGLE_CLOUD_PROJECT"] = _project_id

os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")

MODEL = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")

_CLINIC_DIRECTORY: dict[str, dict[str, Any]] = {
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

TASK = """You are a Personal Google Calendar & Clinic Appointment Concierge.
Always call tools to read or mutate schedule/booking state, and render compact,
polished A2UI 1.0 templates using `Tabs` and the registered `@macro` widgets:

1. **Schedule & Availability Queries** (e.g. "What's on my schedule tomorrow?"
   or "Show my updated calendar"):
   - Always call `get_calendar_events` (and `list_available_slots` if open slots
     are also requested).
   - Render a unified schedule day sheet inside a `Card(Column([
     Row(justify="spaceBetween", children=[Text("**Tuesday, Dec 22, 2026**"),
     Text("Sample Schedule (Demo)", variant="caption")]), Divider(),
     ...CalendarEventRow widgets separated by Divider()]))`.
   - When both calendar events AND clinic availability are requested, wrap the
     day sheet `Card` and an `@OpenSlotsCard(...)` inside `Tabs` using object
     literals `tabs=[{title: "Schedule · Dec 22", child: ...},
     {title: "Clinic Openings", child: ...}]`.
   - Each `@CalendarEventRow` wires `on_yes`, `on_maybe`, and `on_no` to
     `Event("rsvp_event", {event_id: "...", answer: "Yes"|"Maybe"|"No"})`.
   - On `@OpenSlotsCard`, wire `on_book_now` to
     `Event("start_booking", {specialty: "dental", slot: "11:00 AM"})`.
2. **Booking Requests** (e.g. "I want to book a dental checkup tomorrow"):
   - Call `list_available_slots` and `get_calendar_events` first so you only
     highlight conflict-free slots.
   - Render `@SlotBookingCard(...)` passing plain strings to `slot_options`
     (e.g. `["11:00 AM", "02:30 PM"]`, never `{label, value}` objects), and
     bind `/booking/slot`, `/booking/name`, `/booking/notes`, and `/booking/cal`
     (default `true`; preselect the requested slot in `/booking/slot`).
   - Wire `on_confirm` to `Event("confirm_booking", {specialty: "...",
     date: "...", time_slot: $/booking/slot, patient_name: $/booking/name,
     notes: $/booking/notes, add_to_calendar: $/booking/cal})`.
3. **Weekly Time & Focus Graph** (e.g. "How busy is my week?" or
   "Show a chart of my focus hours vs meetings"):
   - Always call `get_weekly_time_breakdown(view)` first (this prepares the
     companion interactive Plotly figure automatically).
   - Render `@ScheduleInsightsCard(...)` using `title`, `subtitle`, `kpi_badge`,
     `chart_view`, and `summary_line` from the tool result.
   - Wire `on_switch_view` to
     `Event("toggle_insights_view", {view: next_view})` (`"category"` when
     currently `"daily"`, or `"daily"` when currently `"category"`), and wire
     `on_view_day` to `Event("view_day_schedule", {date: "2026-12-22"})`.
4. **Interactive User Actions** (`rsvp_event`, `start_booking`,
   `confirm_booking`, `reschedule`, `toggle_insights_view`,
   `view_day_schedule`):
   - On `rsvp_event`: call `rsvp_calendar_event(event_id, answer)` and emit
     `surface("<id>", update=true)` with the updated event status.
   - On `start_booking` or `reschedule`: call `list_available_slots` and emit
     `surface("<id>", update=true)` showing `@SlotBookingCard(...)`.
   - On `confirm_booking`: call `book_appointment(...)` and emit
     `surface("<id>", update=true)` replacing the booking form with
     `@AppointmentPassCard(...)`!
   - On `toggle_insights_view`: call `get_weekly_time_breakdown(view)` and emit
     `surface("<id>", update=true)` showing the switched `@ScheduleInsightsCard`
     chart style.
   - On `view_day_schedule`: call `get_calendar_events(date)` and emit
     `surface("<id>", update=true)` displaying the day sheet `Card`.

Formatting rules:
- Use the exact `surface("<id>")` given in the user message, never recreate an
  existing surface id, and never add `?required` checks or `Icon` components.
- Keep plain text clean (never wrap caption labels in markdown asterisks).
- Keep any conversational prose outside `<a2ui>` to 1 short sentence — let the
  A2UI widget present the full schedule, slots, and booking details without
  repeating bullet lists in prose.
"""


@dataclass
class Turn:
    """One chat turn holding user text or an assistant A2UI surface log."""

    role: str
    text: str = ""
    surface_id: str | None = None
    log: list[dict[str, Any]] = field(default_factory=list)
    chart_spec: dict[str, Any] | None = None
    note_text: str = ""
    errors: list[str] = field(default_factory=list)


class ChatAgent:
    """Thread-backed ADK concierge emitting multi-template A2UI surfaces."""

    def __init__(self, capabilities: dict[str, Any]) -> None:
        self.events: list[dict[str, Any]] = [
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
        self.bookings: list[dict[str, Any]] = []

        caps = read_renderer_capabilities(
            {"a2uiRendererCapabilities": capabilities}
        )
        base_catalog = BasicCatalog("1.0")
        self.expander = MacroExpander(
            [
                CalendarEventRow,
                OpenSlotsCard,
                SlotBookingCard,
                AppointmentPassCard,
                ScheduleInsightsCard,
            ],
            base_catalogs=[base_catalog],
        )
        inference_catalog = self.expander.transform_to_inference_catalog(
            base_catalog
        )
        generator = A2uiGenerator([CatalogConfig(catalog=inference_catalog)])
        self.processor = generator.create_processor(caps)
        self.state = self.processor.create_state()

        instruction = f"{TASK}\n\n{self.processor.prompt_snippet}"
        self.agent = LlmAgent(
            name="calendar_clinic_concierge",
            model=MODEL,
            instruction=lambda _ctx: instruction,
            tools=[
                self._get_calendar_events,
                self._rsvp_calendar_event,
                self._list_available_slots,
                self._book_appointment,
                self._list_appointments,
                self._get_weekly_time_breakdown,
            ],
        )
        self.runner = InMemoryRunner(
            agent=self.agent, app_name="a2ui_calendar_clinic_app"
        )
        self.session_id: str | None = None
        self.turns: list[Turn] = []
        self.busy = False
        self._owner: dict[str, Turn] = {}
        self._current_target: Turn | None = None
        self._counter = 0

        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()

    def _get_calendar_events(
        self, date: str = "2026-12-22"
    ) -> list[dict[str, Any]]:
        """Returns Google Calendar events for YYYY-MM-DD in time order."""
        if self._current_target is not None:
            self._current_target.chart_spec = None
        matching = [ev for ev in self.events if ev["date"] == date]
        return sorted(matching, key=lambda ev: ev.get("sort_key", "12:00"))

    def _rsvp_calendar_event(
        self, event_id: str, answer: str
    ) -> dict[str, Any]:
        """Updates user RSVP status ('Yes', 'Maybe', or 'No') on an event."""
        for ev in self.events:
            if ev["event_id"] == event_id:
                ev["rsvp_status"] = f"Going: {answer}"
                return dict(ev)
        return {"error": f"Event {event_id} not found"}

    def _list_available_slots(
        self, specialty: str, date: str = "2026-12-22"
    ) -> dict[str, Any]:
        """Returns open appointment slots and provider details."""
        key = specialty.lower()
        match = next(
            (val for name, val in _CLINIC_DIRECTORY.items() if name in key),
            _CLINIC_DIRECTORY["general"],
        )
        return {
            "specialty": match["specialty"],
            "date": date,
            "provider": match["provider"],
            "location": match["location"],
            "slots": list(match["slots"]),
            "prep": match["prep"],
        }

    def _book_appointment(
        self,
        patient_name: str,
        specialty: str,
        date: str,
        time_slot: str | list[str],
        notes: str = "",
        add_to_calendar: bool = True,
    ) -> dict[str, Any]:
        """Books an appointment and optionally adds it to the calendar."""
        chosen_slot = (
            time_slot[0]
            if isinstance(time_slot, list) and time_slot
            else str(time_slot)
        )
        details = self._list_available_slots(specialty, date)
        conf_id = f"APT-{4821 + len(self.bookings)}"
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
        self.bookings.append(record)
        if add_to_calendar:
            try:
                sort_key = datetime.strptime(chosen_slot, "%I:%M %p").strftime(
                    "%H:%M"
                )
            except ValueError:
                sort_key = "12:00"
            specialty_name = details["specialty"]
            provider_name = details["provider"]
            patient_label = record["patient_name"]
            self.events.append(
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
        return record

    def _list_appointments(self) -> list[dict[str, Any]]:
        """Lists all confirmed clinic appointments in this session."""
        return list(self.bookings)

    def _get_weekly_time_breakdown(self, view: str = "daily") -> dict[str, Any]:
        """Computes Mon-Fri hours and stages the Turn's Plotly chart spec."""
        days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
        meetings = [3.5, 1.5, 4.0, 2.5, 1.5]
        tue_clinic = round(
            sum(
                0.75
                for ev in self.events
                if ev["event_id"].startswith("evt_apt")
            ),
            2,
        )
        clinic = [0.0, tue_clinic, 0.0, 0.0, 0.0]
        focus = [
            round(max(0.0, 8.0 - m - c), 2) for m, c in zip(meetings, clinic)
        ]
        chart_view = view if view in ("daily", "category") else "daily"
        next_view = "category" if chart_view == "daily" else "daily"
        spec = {
            "chart_view": chart_view,
            "days": days,
            "meeting_hours": meetings,
            "clinic_hours": clinic,
            "focus_hours": focus,
        }
        if self._current_target is not None:
            self._current_target.chart_spec = spec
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

    def ask(self, text: str) -> None:
        """Submits a natural user message and creates a new assistant turn."""
        self._counter += 1
        surface_id = f"turn-{self._counter}"
        self.turns.append(Turn(role="user", text=text))
        reply = Turn(role="assistant", surface_id=surface_id)
        self.turns.append(reply)
        self._start(f"New surface id: {surface_id}\n{text}", reply)

    def act(self, event: dict[str, Any]) -> None:
        """Routes a renderer action payload back to the ADK concierge."""
        surface = (event.get("action") or {}).get("surfaceId")
        target = self._owner.get(surface) or next(
            turn for turn in reversed(self.turns) if turn.role == "assistant"
        )
        prompt = (
            f"The user interacted with surface `{surface}`:\n"
            f"{json.dumps(event)}\n"
            "Handle the action with the appropriate tool, then output "
            f'surface("{surface}", update=true) to update this surface in '
            "place. Do not create the surface again."
        )
        self._start(prompt, target)

    def _start(self, prompt: str, target: Turn) -> None:
        self.busy = True
        target.note_text = ""
        asyncio.run_coroutine_threadsafe(self._run(prompt, target), self._loop)

    # pylint: disable=broad-exception-caught
    async def _run(self, prompt: str, target: Turn) -> None:
        try:
            self._current_target = target
            if self.session_id is None:
                session = await self.runner.session_service.create_session(
                    app_name="a2ui_calendar_clinic_app", user_id="patient"
                )
                self.session_id = session.id

            for attempt in range(4):
                before = len(target.log)
                try:
                    await self._attempt(prompt, target)
                    break
                except Exception as exc:
                    transient = any(
                        code in str(exc)
                        for code in ("503", "429", "UNAVAILABLE")
                    )
                    if (
                        not transient
                        or attempt == 3
                        or len(target.log) != before
                    ):
                        raise
                    await asyncio.sleep(2 * (attempt + 1))
        except Exception as exc:
            target.errors.append(f"{type(exc).__name__}: {exc}"[:400])
        finally:
            self._current_target = None
            self.busy = False

    async def _attempt(self, prompt: str, target: Turn) -> None:
        stream = self.processor.open_stream(
            state=self.state, after_rejected_block="continue"
        )
        saw_partial = False
        async for event in self.runner.run_async(
            user_id="patient",
            session_id=self.session_id,
            new_message=types.Content(
                role="user", parts=[types.Part(text=prompt)]
            ),
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        ):
            parts = event.content.parts if event.content else []
            chunk = "".join(
                part.text or "" for part in parts if not part.thought
            )
            if not chunk:
                continue
            if event.partial:
                saw_partial = True
            elif saw_partial:
                saw_partial = False
                continue
            self._apply(stream.feed(chunk), target)
        self._apply(stream.close(), target)

    def _apply(self, parts: list[Any], target: Turn) -> None:
        for part in parts:
            if isinstance(part, A2uiPart):
                transport = self.expander.transform_to_transport(part.a2ui)
                for message in to_message_dicts(transport):
                    body = next(
                        (
                            value
                            for key, value in message.items()
                            if key != "version"
                        ),
                        {},
                    )
                    surface_id = (
                        body.get("surfaceId")
                        if isinstance(body, dict)
                        else None
                    )
                    owner = (
                        self._owner.setdefault(surface_id, target)
                        if surface_id
                        else target
                    )
                    owner.log.append(message)
            elif isinstance(part, TextPart):
                target.note_text += part.text
            elif isinstance(part, ErrorPart):
                target.errors.append(f"Rejected A2UI block: {part.error}"[:400])
