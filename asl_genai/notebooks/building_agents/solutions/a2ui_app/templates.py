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

from a2ui.builder.v1_0 import (
    Action,
    Button,
    Card,
    CheckBox,
    ChoicePicker,
    ChoicePickerOption,
    Column,
    Divider,
    DynamicBoolean,
    DynamicString,
    DynamicStringList,
    Modal,
    Row,
    Text,
    TextField,
)
from a2ui.transformers.macros import macro
from plotly.graph_objects import Bar, Figure


def BuildWeeklyPlotlyFigure(
    chart_view: str,
    days: list[str],
    meeting_hours: list[float],
    clinic_hours: list[float],
    focus_hours: list[float],
) -> Figure:
    """Builds an interactive Google-Calendar-styled Plotly figure."""
    fig = Figure()

    if chart_view == "category":
        totals = [
            ("Open Focus", sum(focus_hours), "#1A73E8"),
            ("Meetings", sum(meeting_hours), "#5F6368"),
            ("Appointments", sum(clinic_hours), "#34A853"),
        ]
        grand = max(sum(val for _, val, _ in totals), 0.1)
        labels = [item[0] for item in totals][::-1]
        values = [round(item[1], 2) for item in totals][::-1]
        colors = [item[2] for item in totals][::-1]
        text_labels = [
            f"{val:.1f}h ({100.0 * val / grand:.0f}%)" for val in values
        ]
        fig.add_trace(
            Bar(
                x=values,
                y=labels,
                orientation="h",
                marker={"color": colors},
                text=text_labels,
                textposition="outside",
                hovertemplate="<b>%{y}</b>: %{x:.2g}h<extra></extra>",
            )
        )
        fig.update_layout(
            title="Weekly Hours by Category",
            xaxis={
                "title": "Hours This Week",
                "range": [0, max(values + [1.0]) * 1.28],
                "gridcolor": "#ECEFF1",
            },
            yaxis={"title": ""},
            showlegend=False,
            height=265,
            margin={"l": 16, "r": 24, "t": 44, "b": 36},
        )
    else:
        busy = [m + c for m, c in zip(meeting_hours, clinic_hours)]
        fig.add_trace(
            Bar(
                name="Meetings",
                x=days,
                y=meeting_hours,
                marker={"color": "#1A73E8"},
                hovertemplate=(
                    "<b>%{x} · Meetings</b>: %{y:.2g}h<extra></extra>"
                ),
            )
        )
        fig.add_trace(
            Bar(
                name="Appointments",
                x=days,
                y=clinic_hours,
                marker={"color": "#34A853"},
                hovertemplate=(
                    "<b>%{x} · Appointments</b>: %{y:.2g}h<extra></extra>"
                ),
            )
        )
        fig.add_trace(
            Bar(
                name="Focus Time",
                x=days,
                y=focus_hours,
                marker={
                    "color": "#D2E3FC",
                    "line": {"color": "#AECBFA", "width": 1},
                },
                hovertemplate=(
                    "<b>%{x} · Open Focus</b>: %{y:.2g}h<extra></extra>"
                ),
            )
        )
        fig.add_hline(y=8.0, line_dash="dash", line_color="#DADCE0")
        for day, b_val, f_val in zip(days, busy, focus_hours):
            fig.add_annotation(
                x=day,
                y=b_val + f_val + 0.35,
                text=f"{b_val:g}h busy",
                showarrow=False,
                font={"size": 11, "color": "#5F6368"},
            )
        fig.update_layout(
            title="Daily Schedule Load vs. Focus Time",
            barmode="stack",
            xaxis={"title": ""},
            yaxis={
                "title": "Hours / Day",
                "range": [0, 9.4],
                "gridcolor": "#ECEFF1",
            },
            legend={
                "orientation": "h",
                "yanchor": "bottom",
                "y": 1.02,
                "xanchor": "left",
                "x": 0.0,
            },
            height=300,
            margin={"l": 16, "r": 16, "t": 68, "b": 28},
        )

    fig.update_layout(
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"color": "#202124", "size": 12},
    )
    return fig


@macro
def CalendarEventRow(
    time_and_title: str,
    location_and_guests: str,
    rsvp_status: str,
    on_yes: Action,
    on_maybe: Action,
    on_no: Action,
) -> Column:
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
    return Column(
        children=[
            Row(
                justify="spaceBetween",
                align="center",
                children=[
                    Text(text=f"**{time_and_title}**", variant="body"),
                    Text(text=rsvp_status, variant="caption"),
                ],
            ),
            Text(text=location_and_guests, variant="caption"),
            Row(
                justify="spaceBetween",
                align="center",
                children=[
                    Text(text="Going?", variant="caption"),
                    Row(
                        justify="end",
                        align="center",
                        children=[
                            Button(
                                child=Text(text="Yes"),
                                action=on_yes,
                                variant="primary",
                            ),
                            Button(
                                child=Text(text="Maybe"),
                                action=on_maybe,
                                variant="default",
                            ),
                            Button(
                                child=Text(text="No"),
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
    on_book_now: Action,
) -> Card:
    """Clinic availability card highlighting conflict-free appointment windows.

    Args:
        specialty: Visit specialty, e.g. 'Dental Checkup'.
        provider_and_suite: Attending clinician, date, and clinic location.
        conflict_free_times: Summary of open non-overlapping time windows.
        on_book_now: Action triggered when user taps Book This Visit.
    """
    return Card(
        child=Column(
            children=[
                Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        Text(text=f"**{specialty}**", variant="body"),
                        Text(text="Conflict-free slots", variant="caption"),
                    ],
                ),
                Text(text=provider_and_suite, variant="caption"),
                Divider(axis="horizontal"),
                Text(
                    text=f"Open windows: {conflict_free_times}",
                    variant="body",
                ),
                Row(
                    justify="end",
                    align="center",
                    children=[
                        Button(
                            child=Text(text="Book This Visit"),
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
    selected_slot: DynamicStringList,
    patient_name: DynamicString,
    visit_notes: DynamicString,
    add_to_calendar: DynamicBoolean,
    on_confirm: Action,
    on_cancel: Action,
) -> Card:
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
        ChoicePickerOption(label=slot, value=slot) for slot in slot_options
    ]
    return Card(
        child=Column(
            children=[
                Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        Text(text=f"**Book · {specialty}**", variant="body"),
                        Text(text="45 min · Open", variant="caption"),
                    ],
                ),
                Text(text=provider_info, variant="caption"),
                Divider(axis="horizontal"),
                ChoicePicker(
                    label="Choose an open time",
                    variant="mutuallyExclusive",
                    display_style="chips",
                    options=options,
                    value=selected_slot,
                ),
                Row(
                    children=[
                        TextField(
                            label="Patient Name",
                            value=patient_name,
                            placeholder="Alex Rivera",
                            weight=1,
                        ),
                        TextField(
                            label="Visit Notes",
                            value=visit_notes,
                            placeholder="Routine checkup",
                            weight=1,
                        ),
                    ],
                ),
                CheckBox(
                    label="Add to my schedule (session demo)",
                    value=add_to_calendar,
                ),
                Row(
                    justify="end",
                    align="center",
                    children=[
                        Button(
                            child=Text(text="Cancel"),
                            action=on_cancel,
                            variant="borderless",
                        ),
                        Button(
                            child=Text(text="Confirm Booking"),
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
    on_reschedule: Action,
) -> Card:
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
    return Card(
        child=Column(
            children=[
                Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        Text(
                            text=f"**Confirmed · {specialty}**", variant="body"
                        ),
                        Text(text=confirmation_id, variant="caption"),
                    ],
                ),
                Divider(axis="horizontal"),
                Row(
                    justify="spaceBetween",
                    children=[
                        Text(
                            text=f"Patient: {patient_name}",
                            variant="body",
                            weight=1,
                        ),
                        Text(
                            text=f"Provider: {provider}",
                            variant="body",
                            weight=1,
                        ),
                    ],
                ),
                Row(
                    justify="spaceBetween",
                    children=[
                        Text(
                            text=f"When: {date_time}",
                            variant="caption",
                            weight=1,
                        ),
                        Text(
                            text=f"Where: {location}",
                            variant="caption",
                            weight=1,
                        ),
                    ],
                ),
                Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        Modal(
                            trigger=Text(
                                text="**Prep & Directions ›**",
                                variant="body",
                            ),
                            content=Column(
                                children=[
                                    Text(
                                        text=(
                                            "**Visit Checklist · "
                                            f"{confirmation_id}**"
                                        ),
                                        variant="body",
                                    ),
                                    Divider(axis="horizontal"),
                                    Text(text=location, variant="body"),
                                    Text(text=prep_notes, variant="caption"),
                                ]
                            ),
                        ),
                        Button(
                            child=Text(text="Reschedule"),
                            action=on_reschedule,
                            variant="primary",
                        ),
                    ],
                ),
            ]
        )
    )


@macro
def ScheduleInsightsCard(
    title: str,
    subtitle: str,
    kpi_badge: str,
    chart_view: str,
    summary_line: str,
    on_switch_view: Action,
    on_view_day: Action,
) -> Card:
    """A2UI summary card paired with an interactive Plotly chart.

    Args:
        title: Insights header, e.g. 'Time Insights · Dec 21-25, 2026'.
        subtitle: Concise note covering sample week or booked appointments.
        kpi_badge: Summary metric badge, e.g. '26.2h open focus'.
        chart_view: Active Plotly chart view, either 'daily' or 'category'.
        summary_line: One-line summary of busy vs. focus hours.
        on_switch_view: Action triggered to toggle the Plotly chart view.
        on_view_day: Action triggered to inspect Tuesday's detailed agenda.
    """
    switch_label = (
        "View Daily Bars" if chart_view == "category" else "View Category Split"
    )
    return Card(
        child=Column(
            children=[
                Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        Text(text=f"**{title}**", variant="body"),
                        Text(text=kpi_badge, variant="caption"),
                    ],
                ),
                Text(text=subtitle, variant="caption"),
                Divider(axis="horizontal"),
                Text(text=summary_line, variant="body"),
                Row(
                    justify="spaceBetween",
                    align="center",
                    children=[
                        Button(
                            child=Text(text=switch_label),
                            action=on_switch_view,
                            variant="default",
                        ),
                        Button(
                            child=Text(text="Inspect Tue Schedule"),
                            action=on_view_day,
                            variant="primary",
                        ),
                    ],
                ),
            ]
        )
    )
