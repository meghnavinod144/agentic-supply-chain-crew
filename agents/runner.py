"""The code every crew member shares for building and running one ReAct agent."""
from __future__ import annotations

import time
from pathlib import Path

from langgraph.prebuilt import create_react_agent

from llm import content_text, get_chat_model

PROMPTS = Path(__file__).parent.parent / "prompts"
MAX_STEPS = 12  # stops a confused model from looping forever and using up the free quota


class AgentDidNotFinish(RuntimeError):
    """The agent stopped without producing a usable report."""


def build_agent(name: str, prompt_file: str, tools: list, model=None):
    return create_react_agent(
        model or get_chat_model(),
        tools,
        prompt=(PROMPTS / prompt_file).read_text(encoding="utf-8"),
        name=name,
    )


RETRY_WAITS_SECONDS = (20, 40)  # free tiers limit requests per minute, so wait and retry


def is_rate_limited(exc: Exception) -> bool:
    """True when the AI service said "too many requests" for now, not for the whole day."""
    text = f"{type(exc).__name__} {exc}"
    busy = "RateLimit" in text or "429" in text or "RESOURCE_EXHAUSTED" in text
    return busy and "PerDay" not in text and "per day" not in text.lower()


def _invoke(agent, conversation: list, sleep):
    for wait in (*RETRY_WAITS_SECONDS, None):
        try:
            return agent.invoke(
                {"messages": conversation},
                config={"recursion_limit": MAX_STEPS},
            )
        except Exception as exc:
            if wait is None or not is_rate_limited(exc):
                raise
            sleep(wait)


def run_agent(agent, request: str | list, sleep=time.sleep) -> dict:
    """Run an agent once and return its final report and the tools it used.

    request is one message, or a whole conversation as (role, text) pairs for chat.
    """
    conversation = request if isinstance(request, list) else [("user", request)]
    result = _invoke(agent, conversation, sleep)
    everything = result["messages"]
    # Only the new messages count. The earlier chat turns are inputs, not this run's work.
    messages = everything[len(conversation):] if len(everything) > len(conversation) \
        else everything
    tool_calls = [
        {"tool": call["name"], "args": call["args"]}
        for message in messages
        for call in getattr(message, "tool_calls", [])
    ]
    report = content_text(messages[-1].content)
    # LangGraph writes this message when the step limit is reached. It isn't a real report,
    # so it must never be passed to the crew or a human as if it were one.
    if report.startswith("Sorry, need more steps"):
        raise AgentDidNotFinish(f"Stopped after {len(tool_calls)} tool calls without a report.")
    if not report.strip():
        raise AgentDidNotFinish("The model returned an empty report.")
    model_calls = sum(1 for message in messages if message.__class__.__name__ == "AIMessage")
    return {"report": report, "tool_calls": tool_calls, "model_calls": model_calls}
