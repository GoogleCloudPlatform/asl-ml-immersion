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
"""Streamlit chat UI powered by ADK InMemoryRunner, a2ui-adk, and Plotly."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import streamlit as st
from a2ui.constants import A2UI_TOOL_NAME, A2UI_VALIDATED_JSON_KEY
from agent import (  # pylint: disable=import-error
    MODEL,
    expand_a2ui_messages,
    root_agent,
)
from google.adk.runners import InMemoryRunner
from google.genai import types
from streamlit_a2ui import a2ui_surface
from templates import BuildWeeklyPlotlyFigure  # pylint: disable=import-error

APP_NAME = "a2ui_concierge"


async def _invoke_agent(
    prompt: str,
    target_turn: dict[str, Any],
) -> None:
    """Runs one ADK turn and collects validated A2UI JSON and chart state."""
    runner: InMemoryRunner = st.session_state["runner"]
    session_id: str = st.session_state["session_id"]
    surface_catalogs: dict[str, str | None] = st.session_state[
        "surface_catalogs"
    ]
    note_chunks: list[str] = []

    async for adk_event in runner.run_async(
        user_id="patient",
        session_id=session_id,
        new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
    ):
        delta = adk_event.actions.state_delta if adk_event.actions else {}
        if "chart_spec" in delta:
            target_turn["chart_spec"] = delta["chart_spec"]
        for fr in adk_event.get_function_responses():
            if fr.name == A2UI_TOOL_NAME and fr.response:
                raw_msgs = fr.response.get(A2UI_VALIDATED_JSON_KEY)
                if raw_msgs:
                    target_turn["log"].extend(
                        expand_a2ui_messages(raw_msgs, surface_catalogs)
                    )
        if adk_event.content and adk_event.content.parts:
            for part in adk_event.content.parts:
                if not part.thought and part.text:
                    note_chunks.append(part.text)

    target_turn["note_text"] = "".join(note_chunks)


def run_turn(
    prompt: str,
    surface_id: str,
    target_turn: dict[str, Any] | None = None,
) -> None:
    """Executes one user or interactive A2UI event turn synchronously."""
    if target_turn is None:
        st.session_state["turns"].append({"role": "user", "text": prompt})
        target_turn = {
            "role": "assistant",
            "surface_id": surface_id,
            "log": [],
            "chart_spec": None,
            "note_text": "",
        }
        st.session_state["turns"].append(target_turn)
        full_prompt = f"New surface id: {surface_id}\n{prompt}"
    else:
        full_prompt = prompt

    asyncio.run(_invoke_agent(full_prompt, target_turn))


def main() -> None:
    """Renders the Streamlit chat page and handles user and A2UI events."""
    st.set_page_config(
        page_title="Schedule & Clinic Concierge · A2UI",
        page_icon=":calendar:",
    )
    st.title("Schedule & Clinic Concierge")
    st.caption(
        f"Powered by `{MODEL}` · Google ADK · `a2ui-adk` · `streamlit-a2ui`"
    )

    if "runner" not in st.session_state:
        runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
        session = asyncio.run(
            runner.session_service.create_session(
                app_name=APP_NAME, user_id="patient"
            )
        )
        st.session_state["runner"] = runner
        st.session_state["session_id"] = session.id
        st.session_state["turns"] = []
        st.session_state["surface_catalogs"] = {}
        st.session_state["turn_counter"] = 0

    if not st.session_state["turns"]:
        st.info(
            "Try a multi-turn journey:\n"
            "1. \"What's on my schedule tomorrow and when am I free for a "
            'dental checkup?"\n'
            '2. "I want to book the 11:00 AM dental checkup tomorrow."\n'
            '3. "Show my updated schedule for tomorrow."\n'
            '4. "How busy is my week, and how much focus time do I have left?"'
        )

    pending_action: tuple[dict[str, Any], dict[str, Any]] | None = None
    for turn in st.session_state["turns"]:
        if turn["role"] == "user":
            with st.chat_message("user"):
                st.write(turn["text"])
            continue

        surface_id = turn["surface_id"]
        with st.chat_message("assistant"):
            if turn["chart_spec"]:
                chart_view = turn["chart_spec"]["chart_view"]
                with st.container(border=True):
                    st.plotly_chart(
                        BuildWeeklyPlotlyFigure(**turn["chart_spec"]),
                        width="stretch",
                        config={"displayModeBar": False},
                        key=f"plotly-{surface_id}-{chart_view}",
                    )
            if turn["log"]:
                surface_event = a2ui_surface(
                    turn["log"], key=f"surface-{surface_id}"
                )
                if surface_event is not None and pending_action is None:
                    pending_action = (turn, surface_event)
                with st.expander("Inspect A2UI JSON payload", expanded=False):
                    st.code(json.dumps(turn["log"], indent=2), language="json")
            if turn["note_text"].strip():
                st.markdown(turn["note_text"].strip())

    if pending_action is not None:
        target_turn, surface_event = pending_action
        surface = (surface_event.get("action") or {}).get(
            "surfaceId", target_turn["surface_id"]
        )
        action_prompt = (
            f"The user interacted with surface `{surface}`:\n"
            f"{json.dumps(surface_event)}\n"
            "Handle the action with the appropriate tool, then call "
            "`send_a2ui_json_to_client` with "
            f'surface("{surface}", update=true) to update it in place.'
        )
        with st.spinner("Updating surface..."):
            run_turn(action_prompt, surface_id=surface, target_turn=target_turn)
        st.rerun()

    if prompt := st.chat_input(
        'Try: "What\'s on my schedule tomorrow?" or "Book a dental checkup"'
    ):
        turn_num = st.session_state["turn_counter"] + 1
        st.session_state["turn_counter"] = turn_num
        next_surface = f"turn-{turn_num}"
        with st.chat_message("user"):
            st.write(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Checking calendar & availability..."):
                run_turn(prompt, surface_id=next_surface)
        st.rerun()


main()
