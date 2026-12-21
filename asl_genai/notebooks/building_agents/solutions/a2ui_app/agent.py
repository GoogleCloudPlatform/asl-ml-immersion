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
"""Google ADK agent that emits A2UI 1.0 surfaces for Streamlit."""

from __future__ import annotations

import asyncio
import json
import os
import threading
from dataclasses import dataclass, field
from typing import Any

import google.auth
from a2ui.agent import (
    A2uiGenerator,
    A2uiPart,
    CatalogConfig,
    ErrorPart,
    TextPart,
    read_renderer_capabilities,
    to_message_dicts,
)
from a2ui.core.basic_catalog import BasicCatalog
from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import InMemoryRunner
from google.genai import types

if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
    _, _project_id = google.auth.default()
    if _project_id:
        os.environ["GOOGLE_CLOUD_PROJECT"] = _project_id

os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")

MODEL = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")

TASK = """You are a UI-writing assistant inside a Streamlit chat app.
Answer by building clean, compact user interfaces with A2UI (cards, forms,
lists, or status panels). Keep every surface compact with a Card or Column as
the root.

Rules:
- Each user message starts with "New surface id: <id>". Use that exact id as
  surface("<id>") when creating the surface for that turn.
- Never recreate an existing surface id. To update an existing surface after
  a user action, output surface("<its id>", update=true) and reassign only the
  components that change, reusing their variable names.
- Every interactive form must include a Button whose action is an Event that
  carries the form field values in its context. When the user submits, update
  the same surface with a confirmation view showing the submitted values.
- Do not add validation checks (`?required` or `?` check modifiers) on fields.
- Prefer Text components over Icon components so surfaces do not depend on
  external icon fonts.
"""


@dataclass
class Turn:
    """One chat turn holding user text or an assistant A2UI surface log."""

    role: str
    text: str = ""
    surface_id: str | None = None
    log: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class ChatAgent:
    """Thread-backed ADK runner translating prompts and UI events into A2UI."""

    def __init__(self, capabilities: dict[str, Any]) -> None:
        caps = read_renderer_capabilities(
            {"a2uiRendererCapabilities": capabilities}
        )
        generator = A2uiGenerator([CatalogConfig(catalog=BasicCatalog("1.0"))])
        self.processor = generator.create_processor(caps)
        self.state = self.processor.create_state()

        instruction = f"{TASK}\n\n{self.processor.prompt_snippet}"
        self.agent = LlmAgent(
            name="a2ui_streamlit_agent",
            model=MODEL,
            instruction=lambda _ctx: instruction,
        )
        self.runner = InMemoryRunner(
            agent=self.agent, app_name="a2ui_streamlit_app"
        )
        self.session_id: str | None = None
        self.turns: list[Turn] = []
        self.busy = False
        self._owner: dict[str, Turn] = {}
        self._counter = 0

        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()

    def ask(self, text: str) -> None:
        """Submits a user prompt and creates a new assistant surface turn."""
        self._counter += 1
        surface_id = f"turn-{self._counter}"
        self.turns.append(Turn(role="user", text=text))
        reply = Turn(role="assistant", surface_id=surface_id)
        self.turns.append(reply)
        self._start(f"New surface id: {surface_id}\n{text}", reply)

    def act(self, event: dict[str, Any]) -> None:
        """Routes a renderer action event back to the agent."""
        surface = (event.get("action") or {}).get("surfaceId")
        target = self._owner.get(surface) or next(
            turn for turn in reversed(self.turns) if turn.role == "assistant"
        )
        prompt = (
            f"The renderer sent this A2UI action from surface `{surface}`:\n"
            f"{json.dumps(event)}\n"
            f'Surface `{surface}` already exists: output surface("{surface}", '
            "update=true) and update the existing components to confirm the "
            "submitted values. Do not create the surface again."
        )
        self._start(prompt, target)

    def _start(self, prompt: str, target: Turn) -> None:
        self.busy = True
        asyncio.run_coroutine_threadsafe(self._run(prompt, target), self._loop)

    # pylint: disable=broad-exception-caught
    async def _run(self, prompt: str, target: Turn) -> None:
        try:
            if self.session_id is None:
                session = await self.runner.session_service.create_session(
                    app_name="a2ui_streamlit_app", user_id="user"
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
            self.busy = False

    async def _attempt(self, prompt: str, target: Turn) -> None:
        stream = self.processor.open_stream(
            state=self.state, after_rejected_block="continue"
        )
        saw_partial = False
        async for event in self.runner.run_async(
            user_id="user",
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
                continue
            self._apply(stream.feed(chunk), target)
        self._apply(stream.close(), target)

    def _apply(self, parts: list[Any], target: Turn) -> None:
        for part in parts:
            if isinstance(part, A2uiPart):
                for message in to_message_dicts(part.a2ui):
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
                if part.text.strip():
                    target.notes.append(part.text.strip())
            elif isinstance(part, ErrorPart):
                target.errors.append(f"Rejected A2UI block: {part.error}"[:400])
