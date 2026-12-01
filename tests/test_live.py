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
