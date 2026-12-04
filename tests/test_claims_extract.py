import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from claimcheck.claims.extract import (
    MAX_OUTPUT_TOKENS,
    SYSTEM_PROMPT,
    build_request,
    estimate_cost,
    extract_claims,
)
from claimcheck.claims.schema import Claim, ClaimList
from claimcheck.collectors.transcript import load_turn
from claimcheck.config import Config

SESSION = Path(__file__).parent / "fixtures" / "sessions" / "two_prompts.jsonl"
CLAIMS = ClaimList(claims=[Claim(quote="All 4 tests pass.", kind="tests_pass", subject=None)])


class FakeClient:
    """Stands in for openai.OpenAI: records the request, returns a canned parsed response."""

    def __init__(self, response=None, error=None):
        self.calls = []
        self.responses = NS(parse=self._parse)
        self._response, self._error = response, error

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._response


def response(parsed=CLAIMS, status="completed", content_type="output_text", refusal=None):
    content = NS(type=content_type, refusal=refusal)
    return NS(status=status, usage=NS(input_tokens=1000, output_tokens=200),
              output=[NS(type="message", content=[content])], output_parsed=parsed)


def test_request_contains_only_the_final_message():
    turn = load_turn(SESSION)
    client = FakeClient(response())
    extract_claims(turn.final_message, Config(), "k", client=client)
    [request] = client.calls
    assert request["input"] == [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": turn.final_message},
    ]
    assert request["text_format"] is ClaimList
    assert request["model"] == "gpt-6-luna" and request["reasoning"] == {"effort": "none"} and request["temperature"] == 0
    # nothing else from the session leaks in: prompt, tool inputs/outputs, file paths
    sent = json.dumps({k: v for k, v in request.items() if k != "text_format"})
    for leaked in [turn.prompt, "proj","4 passed in 0.20s", "def test_ok", *(c.id for c in turn.tool_calls)]:
        assert leaked not in sent


def test_usage_and_cost():
    result = extract_claims("All 4 tests pass.", Config(), "k", client=FakeClient(response()))
    assert result.claims == CLAIMS and result.error is None
    assert (result.input_tokens, result.output_tokens) == (1000, 200)
    assert result.cost_usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1e6)


def test_refusal_incomplete_and_api_error_become_errors():
    refused = extract_claims("x", Config(), "k", client=FakeClient(response(parsed=None, content_type="refusal", refusal="no")))
    assert refused.claims is None and "refused" in refused.error
    incomplete = extract_claims("x", Config(), "k", client=FakeClient(response(status="incomplete")))
    assert "incomplete" in incomplete.error
    failed = extract_claims("x", Config(), "sk-secret123",
                            client=FakeClient(error=RuntimeError("Incorrect API key provided: sk-secret123")))
    assert failed.claims is None and "sk-secret123" not in failed.error and "sk-***" in failed.error


def test_estimate_is_an_upper_bound():
    estimate = estimate_cost("All 4 tests pass.", Config())
    assert estimate >= MAX_OUTPUT_TOKENS * 0.50 / 1e6  # the whole output budget is priced in
    assert estimate < 0.01  # default cap leaves room for a normal final message


def test_prompt_asks_for_concrete_claims_only():
    assert "Skip everything else" in SYSTEM_PROMPT and "empty list" in SYSTEM_PROMPT
    assert "file_deleted" in SYSTEM_PROMPT


def test_temperature_only_without_reasoning():
    # gpt-6-luna returns 400 for temperature when reasoning is on (checked live 2026-12-04)
    assert "temperature" not in build_request("x", Config(reasoning_effort="low"))
    assert build_request("x", Config())["temperature"] == 0  # default is "none"
