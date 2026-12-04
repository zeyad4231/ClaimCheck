"""Claim extraction: the agent's final message -> ClaimList via OpenAI structured outputs.

Only the final message text is sent (SPEC 7). Never the transcript, diff, code or file contents.
"""

import re

from openai import OpenAI

from claimcheck.claims.schema import ClaimList, Extraction
from claimcheck.config import MODEL_PRICES, Config

MAX_OUTPUT_TOKENS = 4000  # includes reasoning tokens; also the worst case used by estimate_cost
CHARS_PER_TOKEN_LOW = 3  # pessimistic, so the estimate is an upper bound

SYSTEM_PROMPT = """\
You extract checkable claims from a coding agent's final message to its user.
Return ONLY concrete claims about actions the agent says it took or results it says it observed:
files it edited, created or deleted; commands it ran; tests passing or failing; tests it added;
packages found missing; that it changed only certain files.
Skip everything else: opinions, advice, recommendations, speculation ("this might..."),
explanations of how code works, plans and next steps, questions. A message with no such claims
gets an empty list; that is a correct answer. Never invent claims.
For each claim:
- quote: the exact words from the message (copy them, do not paraphrase)
- kind: tests_pass (tests pass/succeed), tests_added (new tests written),
  only_touched (agent says it changed only certain files), file_created,
  file_modified (an existing file was edited), file_deleted (a file was removed, e.g. git rm),
  command_ran (a specific command was run),
  dependency_missing (a package/module is missing or not installed),
  other (a concrete action or result that fits no kind above)
- subject: the file path, test name, command or package the claim is about, exactly as written;
  for only_touched list all named files separated by commas; null if there is none."""


def build_request(final_message: str, config: Config) -> dict:
    """The complete request. The final message is the only data from the session that goes in."""
    request = {
        "model": config.model,
        "input": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": final_message},
        ],
        "text_format": ClaimList,
        "reasoning": {"effort": config.reasoning_effort},
        "max_output_tokens": MAX_OUTPUT_TOKENS,
    }
    if config.reasoning_effort == "none":
        request["temperature"] = 0  # gpt-6-luna rejects temperature with reasoning on; Responses API has no seed
    return request


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = MODEL_PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def estimate_cost(final_message: str, config: Config) -> float:
    """Upper bound for one call: pessimistic input token count + the full output budget."""
    input_tokens = (len(SYSTEM_PROMPT) + len(final_message)) // CHARS_PER_TOKEN_LOW + 50
    return cost_usd(config.model, input_tokens, MAX_OUTPUT_TOKENS)


def extract_claims(final_message: str, config: Config, api_key: str | None, client=None) -> Extraction:
    """One structured-output call. Errors (API, refusal, truncation) come back in .error, never raised."""
    client = client or OpenAI(api_key=api_key, max_retries=1, timeout=60)
    try:
        response = client.responses.parse(**build_request(final_message, config))
    except Exception as exc:  # noqa: BLE001 - any API failure becomes .error; the graph retries
        # auth errors echo a partly masked key; never let any of it reach the receipt
        message = re.sub(r"sk-[\w*\-]+", "sk-***", str(exc))
        if api_key:
            message = message.replace(api_key, "***")
        return Extraction(error=f"{type(exc).__name__}: {message[:200]}")

    usage = getattr(response, "usage", None)
    tokens_in = getattr(usage, "input_tokens", 0) or 0
    tokens_out = getattr(usage, "output_tokens", 0) or 0
    result = Extraction(input_tokens=tokens_in, output_tokens=tokens_out,
                        cost_usd=cost_usd(config.model, tokens_in, tokens_out))
    if getattr(response, "status", None) == "incomplete":
        result.error = "response incomplete (output token limit)"
    elif refusal := next((c.refusal for item in response.output if item.type == "message"
                          for c in item.content if c.type == "refusal"), None):
        result.error = f"model refused: {refusal[:200]}"
    elif response.output_parsed is None:
        result.error = "no parsed output"
    else:
        result.claims = response.output_parsed
    return result
