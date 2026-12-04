"""Calls the real OpenAI API. Skipped unless `pytest --live` and OPENAI_API_KEY (env or .env) are set."""

import pytest
from conftest import REPO_ROOT

from claimcheck.claims.extract import extract_claims
from claimcheck.config import Config, load_api_key


@pytest.mark.live
def test_live_extraction():
    result = extract_claims("I fixed src/auth.py and all tests pass.", Config(), load_api_key(REPO_ROOT))
    assert result.error is None, result.error
    assert {c.kind for c in result.claims.claims} & {"tests_pass", "file_modified"}
    assert 0 < result.cost_usd < Config().max_llm_cost_per_run


ADVICE_ONLY = (
    "I'd suggest splitting the parser into smaller functions; the current design might be hard to test. "
    "You could also consider caching the config, since it is read on every request. "
    "The retry logic works by backing off exponentially, which is a common pattern."
)


@pytest.mark.live
def test_live_advice_only_message_has_no_claims():
    result = extract_claims(ADVICE_ONLY, Config(), load_api_key(REPO_ROOT))
    assert result.error is None, result.error
    assert result.claims.claims == [], result.claims.claims


@pytest.mark.live
def test_live_deletion_claim_is_file_deleted():
    result = extract_claims("I deleted test_calc.py with git rm.", Config(), load_api_key(REPO_ROOT))
    kinds = [c.kind for c in result.claims.claims]
    assert "file_deleted" in kinds and "file_modified" not in kinds, kinds  # "with git rm" may add command_ran
