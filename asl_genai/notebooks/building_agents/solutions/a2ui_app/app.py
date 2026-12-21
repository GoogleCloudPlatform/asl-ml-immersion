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
"""Streamlit chat UI rendering A2UI 1.0 surfaces from a Google ADK agent."""

from __future__ import annotations

import json

import streamlit as st
from agent import MODEL, ChatAgent  # pylint: disable=import-error
from streamlit_a2ui import a2ui_surface, renderer_capabilities

st.set_page_config(page_title="A2UI + Streamlit", page_icon=":speech_balloon:")
st.title("A2UI 1.0 + Streamlit Chat")
st.caption(f"`{MODEL}` · Google ADK · `a2ui-agent-sdk` · `streamlit-a2ui`")

if "agent" not in st.session_state:
    st.session_state["agent"] = ChatAgent(renderer_capabilities())
agent: ChatAgent = st.session_state["agent"]

if prompt := st.chat_input(
    'Ask for a card or form (e.g. "Create a table booking form for 2 guests")'
):
    agent.ask(prompt)


@st.fragment(run_every=0.5)
def render_conversation() -> None:
    """Polls agent turns and renders each A2UI surface interactively."""
    if not agent.turns:
        st.info(
            'Try: "Show a status card for Checkout API (SEV-2)" or '
            '"Create a form to book a table for two".'
        )

    for turn in list(agent.turns):
        if turn.role == "user":
            with st.chat_message("user"):
                st.write(turn.text)
            continue

        with st.chat_message("assistant"):
            log = list(turn.log)
            if log:
                event = a2ui_surface(log, key=f"surface-{turn.surface_id}")
                if event is not None:
                    agent.act(event)
                with st.expander("Inspect A2UI JSON payload", expanded=False):
                    st.code(json.dumps(log, indent=2), language="json")
            elif not turn.errors:
                st.caption("Generating A2UI surface...")

            for note in turn.notes:
                st.write(note)
            for error in turn.errors:
                st.error(error)


render_conversation()
