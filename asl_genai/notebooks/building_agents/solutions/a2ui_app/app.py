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
"""Streamlit chat UI pairing A2UI 1.0 surfaces with interactive Plotly."""

from __future__ import annotations

import json

import streamlit as st
from agent import MODEL, ChatAgent  # pylint: disable=import-error
from streamlit_a2ui import a2ui_surface, renderer_capabilities
from templates import BuildWeeklyPlotlyFigure  # pylint: disable=import-error

st.set_page_config(
    page_title="Schedule & Clinic Concierge · A2UI",
    page_icon=":calendar:",
)
st.title("Schedule & Clinic Concierge")
st.caption(
    f"Powered by `{MODEL}` · Google ADK · `a2ui-agent-sdk` · `streamlit-a2ui`"
)

if "agent" not in st.session_state:
    st.session_state["agent"] = ChatAgent(renderer_capabilities())
agent: ChatAgent = st.session_state["agent"]

if prompt := st.chat_input(
    'Try: "What\'s on my schedule tomorrow?" or "Book a dental checkup"'
):
    agent.ask(prompt)


@st.fragment(run_every=0.5)
def render_conversation() -> None:
    """Polls concierge turns and renders A2UI surfaces plus Plotly charts."""
    if not agent.turns:
        st.info(
            "Try a multi-turn journey:\n"
            "1. \"What's on my schedule tomorrow and when am I free for a "
            'dental checkup?"\n'
            '2. "I want to book the 11:00 AM dental checkup tomorrow."\n'
            '3. "Show my updated schedule for tomorrow."\n'
            '4. "How busy is my week, and how much focus time do I have left?"'
        )

    for turn in list(agent.turns):
        if turn.role == "user":
            with st.chat_message("user"):
                st.write(turn.text)
            continue

        with st.chat_message("assistant"):
            if turn.chart_spec:
                chart_view = turn.chart_spec["chart_view"]
                with st.container(border=True):
                    st.plotly_chart(
                        BuildWeeklyPlotlyFigure(**turn.chart_spec),
                        width="stretch",
                        config={"displayModeBar": False},
                        key=f"plotly-{turn.surface_id}-{chart_view}",
                    )
            log = list(turn.log)
            if log:
                event = a2ui_surface(log, key=f"surface-{turn.surface_id}")
                if event is not None:
                    agent.act(event)
                with st.expander("Inspect A2UI JSON payload", expanded=False):
                    st.code(json.dumps(log, indent=2), language="json")
            elif not turn.errors:
                st.caption("Checking calendar & availability...")

            if turn.note_text.strip():
                st.markdown(turn.note_text.strip())
            for error in turn.errors:
                st.error(error)


render_conversation()
