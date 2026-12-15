"""Checks that an agent waits and retries when the AI service is briefly too busy."""
import pytest
from langchain_core.messages import AIMessage

from agents.runner import is_rate_limited, run_agent


class FlakyAgent:
    def __init__(self, errors):
        self.errors = list(errors)
        self.calls = 0

    def invoke(self, state, config):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return {"messages": [AIMessage(content="Report ready.")]}


class GoogleRateLimitError(Exception):
    pass


def test_a_brief_rate_limit_is_retried_after_a_wait():
    waits = []
    agent = FlakyAgent([GoogleRateLimitError("429 per minute")])
    assert run_agent(agent, "go", sleep=waits.append)["report"] == "Report ready."
    assert (agent.calls, waits) == (2, [20])


def test_it_gives_up_after_two_retries():
    waits = []
    agent = FlakyAgent([GoogleRateLimitError("429")] * 3)
    with pytest.raises(GoogleRateLimitError):
        run_agent(agent, "go", sleep=waits.append)
    assert (agent.calls, waits) == (3, [20, 40])


@pytest.mark.parametrize(
    "error",
    [ValueError("bad input"), GoogleRateLimitError("429 GenerateRequestsPerDay exceeded")],
)
def test_other_errors_and_daily_limits_are_not_retried(error):
    waits = []
    agent = FlakyAgent([error])
    with pytest.raises(type(error)):
        run_agent(agent, "go", sleep=waits.append)
    assert (agent.calls, waits) == (1, [])


def test_recognising_a_rate_limit():
    assert is_rate_limited(Exception("429 RESOURCE_EXHAUSTED"))
    assert not is_rate_limited(Exception("503 overloaded"))
    assert not is_rate_limited(Exception("429 limit per day"))
