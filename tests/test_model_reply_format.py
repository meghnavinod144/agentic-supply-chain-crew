"""Newer Gemini models return a list of parts, not one string. Agents must handle both."""
from langchain_core.messages import AIMessage, HumanMessage

import graph
import llm


def test_a_plain_string_reply_is_unchanged():
    assert llm.content_text("FINISH") == "FINISH"


def test_a_list_reply_becomes_plain_text():
    content = [{"type": "text", "text": "RISK: "}, {"type": "text", "text": "HIGH"}]
    assert llm.content_text(content) == "RISK: HIGH"


def test_parts_that_are_not_text_are_skipped():
    content = [{"type": "thinking", "thinking": "hmm"}, "visible", {"type": "text", "text": "!"}]
    assert llm.content_text(content) == "visible!"


def test_an_unexpected_reply_gives_empty_text():
    assert llm.content_text(None) == ""


def test_agent_reports_include_list_replies():
    messages = [
        HumanMessage(content="ignored"),
        AIMessage(content=[{"type": "text", "text": "First finding"}]),
        AIMessage(content=""),
        AIMessage(content="Second finding"),
    ]
    assert graph._agent_report(messages) == "First finding\nSecond finding"
