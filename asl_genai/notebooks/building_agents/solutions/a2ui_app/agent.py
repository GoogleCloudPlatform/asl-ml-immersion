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
"""ADK root_agent configured with a2ui-adk and reusable @macro templates."""

from __future__ import annotations

import os
from typing import Any

import google.auth
from a2ui.adk import A2uiInstruction, SendA2uiToClientToolset
from a2ui.agent import (
    A2uiGenerator,
    CatalogConfig,
    MacroExpander,
    read_renderer_capabilities,
    to_message_dicts,
    to_message_models,
)
from a2ui.core.basic_catalog import BasicCatalog
from google.adk.agents import LlmAgent
from streamlit_a2ui import renderer_capabilities
from templates import (  # pylint: disable=import-error
    AppointmentPassCard,
    CalendarEventRow,
    OpenSlotsCard,
    ScheduleInsightsCard,
    SlotBookingCard,
)
from tools import (  # pylint: disable=import-error
    book_appointment,
    get_calendar_events,
    get_weekly_time_breakdown,
    list_appointments,
    list_available_slots,
    rsvp_calendar_event,
)

if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
    _, _project_id = google.auth.default()
    if _project_id:
        os.environ["GOOGLE_CLOUD_PROJECT"] = _project_id

os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")

MODEL = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")

TASK_INSTRUCTION = """You are a Personal Google Calendar & Clinic Concierge.
Always call the schedule/clinic tools first to read or mutate state, then
render a compact A2UI 1.0 payload via `send_a2ui_json_to_client` using `Tabs`
and the registered `@macro` widgets:

1. **Schedule & Availability Queries** (e.g. "What's on my schedule tomorrow?"
   or "Show my updated schedule"):
   - Call `get_calendar_events` (and `list_available_slots` if open slots are
     also requested).
   - Build a unified day-sheet `Card` containing a header `Row(justify="spaceBetween",
     children=[Text("**Tuesday, Dec 22, 2026**"), Text("Sample Schedule (Demo)",
     variant="caption")])`, a `Divider()`, and one `@CalendarEventRow` per event
     separated by `Divider()`.
   - When both calendar events AND clinic openings are requested, wrap the day
     sheet `Card` and an `@OpenSlotsCard(...)` in `Tabs` with `tabs=[{title:
     "Schedule · Dec 22", child: ...}, {title: "Clinic Openings", child: ...}]`.
   - Each `@CalendarEventRow` wires `on_yes`, `on_maybe`, and `on_no` to
     `Event("rsvp_event", {event_id: "...", answer: "Yes"|"Maybe"|"No"})`.
   - On `@OpenSlotsCard`, wire `on_book_now` to
     `Event("start_booking", {specialty: "dental", slot: "11:00 AM"})`.
2. **Booking Requests** (e.g. "I want to book the 11:00 AM dental checkup"):
   - Call `list_available_slots` and `get_calendar_events` first so you only
     highlight conflict-free slots.
   - Render `@SlotBookingCard(...)` passing plain strings to `slot_options`
     (e.g. `["11:00 AM", "02:30 PM"]`), binding `/booking/slot`,
     `/booking/name`, `/booking/notes`, and `/booking/cal` (default `true`;
     preselect the requested slot in `/booking/slot`).
   - Wire `on_confirm` to `Event("confirm_booking", {specialty: "...",
     date: "...", time_slot: $/booking/slot, patient_name: $/booking/name,
     notes: $/booking/notes, add_to_calendar: $/booking/cal})`.
3. **Weekly Time & Focus Graph** (e.g. "How busy is my week?"):
   - Call `get_weekly_time_breakdown(view)` first to stage the Plotly chart.
   - Render `@ScheduleInsightsCard(...)` using `title`, `subtitle`, `kpi_badge`,
     `chart_view`, and `summary_line` from the tool result.
   - Wire `on_switch_view` to `Event("toggle_insights_view", {view: next_view})`
     and `on_view_day` to `Event("view_day_schedule", {date: "2026-12-22"})`.
4. **Interactive User Actions** (`rsvp_event`, `start_booking`,
   `confirm_booking`, `reschedule`, `toggle_insights_view`,
   `view_day_schedule`):
   - On `rsvp_event`: call `rsvp_calendar_event(event_id, answer)` and send
     `surface("<id>", update=true)` with the updated event status.
   - On `start_booking` or `reschedule`: call `list_available_slots` and send
     `surface("<id>", update=true)` showing `@SlotBookingCard(...)`.
   - On `confirm_booking`: call `book_appointment(...)` and send
     `surface("<id>", update=true)` morphing into `@AppointmentPassCard(...)`.
   - On `toggle_insights_view`: call `get_weekly_time_breakdown(view)` and send
     `surface("<id>", update=true)` showing the switched `@ScheduleInsightsCard`.
   - On `view_day_schedule`: call `get_calendar_events(date)` and send
     `surface("<id>", update=true)` displaying the day sheet `Card`.

Formatting rules:
- Use the exact `surface("<id>")` provided in the user prompt, never recreate an
  existing surface id, and never add `?required` checks or `Icon` components.
- Never repeat schedule or booking lists in prose outside the A2UI surface.
"""

_caps = read_renderer_capabilities(
    {"a2uiRendererCapabilities": renderer_capabilities()}
)
_base_catalog = BasicCatalog("1.0")
expander = MacroExpander(
    [
        CalendarEventRow,
        OpenSlotsCard,
        SlotBookingCard,
        AppointmentPassCard,
        ScheduleInsightsCard,
    ],
    base_catalogs=[_base_catalog],
)
_inference_catalog = expander.transform_to_inference_catalog(_base_catalog)
processor = A2uiGenerator(
    [CatalogConfig(catalog=_inference_catalog)]
).create_processor(_caps)


def expand_a2ui_messages(
    raw_messages: list[dict[str, Any]],
    surface_catalogs: dict[str, str | None],
) -> list[dict[str, Any]]:
    """Lowers validated @macro payloads into BasicCatalog 1.0 JSON dicts."""
    expanded = to_message_dicts(
        expander.transform_to_transport(
            to_message_models(raw_messages),
            surface_catalogs=surface_catalogs,
        )
    )
    for msg in raw_messages:
        create = msg.get("createSurface")
        if isinstance(create, dict) and isinstance(
            create.get("surfaceId"), str
        ):
            surface_catalogs[create["surfaceId"]] = create.get("catalogId")
    return expanded


root_agent = LlmAgent(
    name="calendar_clinic_concierge",
    model=MODEL,
    instruction=A2uiInstruction(TASK_INSTRUCTION, a2ui_processor=processor),
    tools=[
        get_calendar_events,
        rsvp_calendar_event,
        list_available_slots,
        book_appointment,
        list_appointments,
        get_weekly_time_breakdown,
        SendA2uiToClientToolset(a2ui_enabled=True, a2ui_processor=processor),
    ],
)
