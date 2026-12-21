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
"""Reusable Google-Calendar-inspired A2UI 1.0 @macro UI templates."""

from __future__ import annotations

import a2ui.builder.v1_0 as b
from a2ui.transformers.macros import macro


@macro
def CalendarEventRow(
    time_and_title: str,
    location_and_guests: str,
    rsvp_status: str,
    on_yes: b.Action,
    on_maybe: b.Action,
    on_no: b.Action,
) -> b.Column:
    """Compact Google Calendar agenda row with inline Yes/Maybe/No RSVP.

    Args:
        time_and_title: Start time and event title, e.g.
            '9:00 - 9:30 AM · Product Standup'.
        location_and_guests: Room/Meet link and attendee count summary.
        rsvp_status: Current status badge, e.g. 'Needs RSVP' or 'Going: Yes'.
        on_yes: Action triggered when user taps Yes.
        on_maybe: Action triggered when user taps Maybe.
        on_no: Action triggered when user taps No.
    """
    return b.Column(
        children=[
            b.Row(
                justify="spaceBetween",
                align="center",
                children=[
                    b.Text(text=f"**{time_and_title}**", variant="body"),
                    b.Text(text=rsvp_status, variant="caption"),
                ],
            ),
            b.Text(text=location_and_guests, variant="caption"),
            b.Row(
                justify="spaceBetween",
                align="center",
                children=[
                    b.Text(text="Going?", variant="caption"),
                    b.Row(
                        justify="end",
                        align="center",
                        children=[
                            b.Button(
                                child=b.Text(text="Yes"),
                                action=on_yes,
                                variant="primary",
                            ),
                            b.Button(
                                child=b.Text(text="Maybe"),
                                action=on_maybe,
                                variant="default",
                            ),
                            b.Button(
                                child=b.Text(text="No"),
                                action=on_no,
                                variant="borderless",
                            ),
                        ],
                    ),
                ],
            ),
        ]
    )


@macro
def OpenSlotsCard(
    specialty: str,
    provider_and_suite: str,
    conflict_free_times: str,
    on_book_now: b.Action,
) -> b.Card:
    """Clinic availability card highlighting conflict-free appointment windows.

    Args:
        specialty: Visit specialty, e.g. 'Dental Checkup'.
        provider_and_suite: Attending clinician, date, and clinic location.
        conflict_free_times: Summary of open non-overlapping time windows.
        on_book_now: Action triggered when user taps Book This Visit.
    """
    return b.Card(
        child=b.Column(
            children=[
                b.Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        b.Text(text=f"**{specialty}**", variant="body"),
                        b.Text(text="Conflict-free slots", variant="caption"),
                    ],
                ),
                b.Text(text=provider_and_suite, variant="caption"),
                b.Divider(axis="horizontal"),
                b.Text(
                    text=f"Open windows: {conflict_free_times}",
                    variant="body",
                ),
                b.Row(
                    justify="end",
                    align="center",
                    children=[
                        b.Button(
                            child=b.Text(text="Book This Visit"),
                            action=on_book_now,
                            variant="primary",
                        ),
                    ],
                ),
            ]
        )
    )


@macro
def SlotBookingCard(
    specialty: str,
    provider_info: str,
    slot_options: list[str],
    selected_slot: b.DynamicStringList,
    patient_name: b.DynamicString,
    visit_notes: b.DynamicString,
    add_to_calendar: b.DynamicBoolean,
    on_confirm: b.Action,
    on_cancel: b.Action,
) -> b.Card:
    """Interactive appointment slot picker and patient intake booking card.

    Args:
        specialty: Visit type or department title.
        provider_info: Doctor, date, duration, and clinic location summary.
        slot_options: Plain time slot strings, e.g. ['09:30 AM', '11:00 AM']
            (never {label, value} dicts).
        selected_slot: Data binding for selected time slot chip.
        patient_name: Data binding for patient full name.
        visit_notes: Data binding for visit notes.
        add_to_calendar: Data binding for Google Calendar sync checkbox.
        on_confirm: Action triggered when user clicks Confirm Booking.
        on_cancel: Action triggered when user clicks Cancel.
    """
    options = [
        b.ChoicePickerOption(label=slot, value=slot) for slot in slot_options
    ]
    return b.Card(
        child=b.Column(
            children=[
                b.Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        b.Text(text=f"**Book · {specialty}**", variant="body"),
                        b.Text(text="45 min · Open", variant="caption"),
                    ],
                ),
                b.Text(text=provider_info, variant="caption"),
                b.Divider(axis="horizontal"),
                b.ChoicePicker(
                    label="Choose an open time",
                    variant="mutuallyExclusive",
                    display_style="chips",
                    options=options,
                    value=selected_slot,
                ),
                b.Row(
                    children=[
                        b.TextField(
                            label="Patient Name",
                            value=patient_name,
                            placeholder="Alex Rivera",
                            weight=1,
                        ),
                        b.TextField(
                            label="Visit Notes",
                            value=visit_notes,
                            placeholder="Routine checkup",
                            weight=1,
                        ),
                    ],
                ),
                b.CheckBox(
                    label="Add to my Google Calendar & send reminder",
                    value=add_to_calendar,
                ),
                b.Row(
                    justify="end",
                    align="center",
                    children=[
                        b.Button(
                            child=b.Text(text="Cancel"),
                            action=on_cancel,
                            variant="borderless",
                        ),
                        b.Button(
                            child=b.Text(text="Confirm Booking"),
                            action=on_confirm,
                            variant="primary",
                        ),
                    ],
                ),
            ]
        )
    )


@macro
def AppointmentPassCard(
    confirmation_id: str,
    specialty: str,
    patient_name: str,
    provider: str,
    date_time: str,
    location: str,
    prep_notes: str,
    on_reschedule: b.Action,
) -> b.Card:
    """Confirmed appointment pass with a Prep & Directions modal dialog.

    Args:
        confirmation_id: Booking code such as APT-4821.
        specialty: Appointment specialty.
        patient_name: Booked patient name.
        provider: Attending clinician.
        date_time: Formatted date and time window.
        location: Clinic address and suite.
        prep_notes: Pre-visit checklist shown inside the modal popup.
        on_reschedule: Action triggered when user taps Reschedule.
    """
    return b.Card(
        child=b.Column(
            children=[
                b.Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        b.Text(
                            text=f"**Confirmed · {specialty}**", variant="body"
                        ),
                        b.Text(text=confirmation_id, variant="caption"),
                    ],
                ),
                b.Divider(axis="horizontal"),
                b.Row(
                    justify="spaceBetween",
                    children=[
                        b.Text(
                            text=f"Patient: {patient_name}",
                            variant="body",
                            weight=1,
                        ),
                        b.Text(
                            text=f"Provider: {provider}",
                            variant="body",
                            weight=1,
                        ),
                    ],
                ),
                b.Row(
                    justify="spaceBetween",
                    children=[
                        b.Text(
                            text=f"When: {date_time}",
                            variant="caption",
                            weight=1,
                        ),
                        b.Text(
                            text=f"Where: {location}",
                            variant="caption",
                            weight=1,
                        ),
                    ],
                ),
                b.Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        b.Modal(
                            trigger=b.Text(
                                text="**Prep & Directions ›**",
                                variant="body",
                            ),
                            content=b.Column(
                                children=[
                                    b.Text(
                                        text=(
                                            "**Visit Checklist · "
                                            f"{confirmation_id}**"
                                        ),
                                        variant="body",
                                    ),
                                    b.Divider(axis="horizontal"),
                                    b.Text(text=location, variant="body"),
                                    b.Text(text=prep_notes, variant="caption"),
                                ]
                            ),
                        ),
                        b.Button(
                            child=b.Text(text="Reschedule"),
                            action=on_reschedule,
                            variant="primary",
                        ),
                    ],
                ),
            ]
        )
    )
