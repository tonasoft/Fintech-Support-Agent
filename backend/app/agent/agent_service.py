"""The GPT-4o function-calling loop: takes one human chat message, lets the
model call tools (possibly several rounds), and returns the final reply plus a
list of visible tool-call events for the frontend to render."""
import json
import os

from openai import OpenAI

from . import session as session_mod
from .tools import TOOL_SCHEMAS, execute_tool

MAX_TOOL_ITERATIONS = 6

_client = None


def _get_client():
    global _client
    if _client is None:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Add it to backend/.env (see .env.example)."
            )
        _client = OpenAI(api_key=api_key)
    return _client


def _model_name():
    return os.environ.get("OPENAI_MODEL", "gpt-4o")


def _assistant_message_dict(msg):
    out = {"role": "assistant", "content": msg.content}
    if msg.tool_calls:
        out["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
            }
            for tc in msg.tool_calls
        ]
    return out


def handle_user_message(session_id, user_text):
    session = session_mod.get_or_create_session(session_id)

    # Human-confirmation gate: only the raw text the user actually typed can
    # move a pending transfer from "proposed" to "user_confirmed".
    session_mod.apply_confirmation_gate(session, user_text)

    session.history.append({"role": "user", "content": user_text})

    client = _get_client()
    events = []

    for _ in range(MAX_TOOL_ITERATIONS):
        response = client.chat.completions.create(
            model=_model_name(),
            messages=session.history,
            tools=TOOL_SCHEMAS,
            tool_choice="auto",
        )
        msg = response.choices[0].message
        session.history.append(_assistant_message_dict(msg))

        if not msg.tool_calls:
            return msg.content or "", events

        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}

            result, meta = execute_tool(session, name, args)

            events.append({
                "type": "tool_call",
                "name": name,
                "args": args,
                "result": result,
                "meta": meta,
            })

            session.history.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(result, default=str),
            })

    return (
        "Sorry, I wasn't able to finish that request after several tool calls. "
        "Please try rephrasing."
    ), events
