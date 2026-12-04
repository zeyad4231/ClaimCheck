"""Report (SPEC 5.6): terminal receipt, JSON, and a saved markdown copy."""

from datetime import datetime
from pathlib import Path

import typer
from pydantic import BaseModel

from claimcheck.claims.schema import ClaimLayerResult, ClaimResult
from claimcheck.models import Changes, Finding, TestRun, Turn

READ_FIRST_MAX = 3
INFO_SHOWN_MAX = 5
_ORDER = {"error": 0, "warning": 1, "info": 2}
_LABEL = {"error": ("ERROR", "red"), "warning": ("WARN", "yellow"), "info": ("INFO", "blue")}
_CLAIM_LABEL = {"false": ("FALSE", "red"), "unverified": ("UNVERIFIED", "yellow"), "verified": ("VERIFIED", "green")}


class ReadFirst(BaseModel):
    file: str
    added: int
    removed: int
    reason: str


class Receipt(BaseModel):
    session: str | None
    prompt_index: int | None
    has_final_message: bool
    claims: ClaimLayerResult | None  # None = --no-llm or no API key (see claims_note)
    claims_note: str | None = None
    test_runs: list[TestRun]
    findings: list[Finding]
    read_first: list[ReadFirst]
    warnings: list[str]
    model: str | None
    llm_cost_usd: float
    duration_s: float
    exit_code: int


def build_receipt(session: Path | None, turn: Turn, changes: Changes, test_runs: list[TestRun],
                  findings: list[Finding], claims: ClaimLayerResult | None = None,
                  claims_note: str | None = None, duration_s: float = 0.0) -> Receipt:
    findings = sorted(findings, key=lambda f: (_ORDER[f.severity], f.file or "", f.line or 0))
    has_false = bool(claims and any(r.status == "false" for r in claims.results))
    return Receipt(
        session=str(session) if session else None,
        prompt_index=turn.prompt_index,
        has_final_message=turn.final_message is not None,
        claims=claims,
        claims_note=claims_note,
        test_runs=test_runs,
        findings=findings,
        read_first=_read_first(changes, findings),
        warnings=list(changes.warnings),
        model=claims.model if claims and claims.ran else None,
        llm_cost_usd=claims.cost_usd if claims else 0.0,
        duration_s=round(duration_s, 2),
        exit_code=1 if has_false or any(f.severity == "error" for f in findings) else 0,
    )


def _read_first(changes: Changes, findings: list[Finding]) -> list[ReadFirst]:
    """Riskiest changed files: weighted by findings, then by size of the change."""
    scored = []
    for fc in changes.files:
        mine = [f for f in findings if f.file in (fc.path, fc.old_path)]
        errors = sum(f.severity == "error" for f in mine)
        warnings = sum(f.severity == "warning" for f in mine)
        size = len(fc.added_lines) + len(fc.removed_lines)
        score = 100 * errors + 10 * warnings + size / 50
        if errors or warnings:
            reason = ", ".join(p for p in (f"{errors} error(s)" if errors else "", f"{warnings} warning(s)" if warnings else "") if p)
        elif fc.status == "deleted":
            reason = "deleted"
        else:
            reason = "largest change"
        scored.append((score, ReadFirst(file=fc.path, added=len(fc.added_lines), removed=len(fc.removed_lines), reason=reason)))
    scored.sort(key=lambda s: -s[0])
    return [r for score, r in scored[:READ_FIRST_MAX] if score > 0]


def _tests_line(runs: list[TestRun]) -> str:
    if not runs:
        return "no test command ran"
    last = runs[-1]
    counts = ", ".join(f"{n} {k}" for k, n in (("passed", last.passed), ("failed", last.failed), ("errors", last.errors)) if n)
    return f"last run {last.verdict.upper()}: `{last.command}`" + (f" ({counts})" if counts else "")


def _claims_line(receipt: Receipt) -> str:
    c = receipt.claims
    if c is None:
        return f"Claims: skipped ({receipt.claims_note or 'not run'})"
    if not c.ran:
        return f"Claims: skipped ({c.skipped_reason})"
    if c.error:
        return f"Claims: extraction failed after {c.attempts} attempt(s): {c.error}"
    if not c.results:
        return "Claims: none found in the final message"
    counts = {s: sum(r.status == s for r in c.results) for s in _CLAIM_LABEL}
    return f"Claims: {len(c.results)} checked: " + ", ".join(f"{n} {s}" for s, n in counts.items())


def _where(f: Finding) -> str:
    return f"{f.file}:{f.line}" if f.file and f.line else (f.file or "")


def _claim_block(status: str, results: list[ClaimResult], style) -> list[str]:
    if not results:
        return []
    label, colour = _CLAIM_LABEL[status]
    out = ["", style(f"{label} CLAIMS ({len(results)})", colour)]
    for r in results:
        out.append(f'  [{r.claim.kind}] "{r.claim.quote}"')
        out.append(f"      {r.evidence}")
    return out


def _finding_block(sev: str, items: list[Finding], style) -> list[str]:
    if not items:
        return []
    label, colour = _LABEL[sev]
    out = ["", style(f"{label} ({len(items)})", colour)]
    shown = items if sev != "info" else items[:INFO_SHOWN_MAX]
    for f in shown:
        where = _where(f)
        out.append(f"  [{f.check}] {where + ' ' if where else ''}{f.message}")
        if f.evidence and sev != "info":
            out.append(f"      {f.evidence}")
    if len(items) > len(shown):
        out.append(f"  ... and {len(items) - len(shown)} more")
    return out


def _lines(receipt: Receipt, style) -> list[str]:
    """Receipt as text lines; `style(text, colour)` adds colour (identity for markdown)."""
    session = Path(receipt.session).name if receipt.session else "none"
    prompt = "-" if receipt.prompt_index is None else f"#{receipt.prompt_index}"
    out = [
        style("ClaimCheck receipt", "bold"),
        f"Session {session}  |  prompt {prompt}  |  final message: {'yes' if receipt.has_final_message else 'no'}",
        f"Tests: {_tests_line(receipt.test_runs)}",
        _claims_line(receipt),
    ]
    results = receipt.claims.results if receipt.claims else []
    claims = {s: [r for r in results if r.status == s] for s in _CLAIM_LABEL}
    findings = {s: [f for f in receipt.findings if f.severity == s] for s in _ORDER}
    # Order: false claims, errors, warnings, unverified claims, info, verified claims.
    out += _claim_block("false", claims["false"], style)
    out += _finding_block("error", findings["error"], style)
    out += _finding_block("warning", findings["warning"], style)
    out += _claim_block("unverified", claims["unverified"], style)
    out += _finding_block("info", findings["info"], style)
    out += _claim_block("verified", claims["verified"], style)
    if not receipt.findings and not results:
        out += ["", style("No findings.", "green")]
    if receipt.read_first:
        out += ["", style("Read first", "bold")]
        out += [f"  {i}. {r.file} (+{r.added} -{r.removed}) {r.reason}" for i, r in enumerate(receipt.read_first, 1)]
    if receipt.warnings:
        out += ["", *(f"Note: {w}" for w in receipt.warnings)]
    out += ["", f"Model {receipt.model or 'none'}  |  LLM cost ${receipt.llm_cost_usd:.6f}  |  {receipt.duration_s:.1f}s"]
    return out


def render_terminal(receipt: Receipt) -> str:
    def style(text: str, colour: str) -> str:
        return typer.style(text, bold=True) if colour == "bold" else typer.style(text, fg=colour, bold=True)
    return "\n".join(_lines(receipt, style))


def summary_line(receipt: Receipt, saved: Path) -> str:
    """One line for the Stop hook's systemMessage."""
    results = receipt.claims.results if receipt.claims else []
    counts = [
        (sum(r.status == "false" for r in results), "false claim(s)"),
        (sum(f.severity == "error" for f in receipt.findings), "error(s)"),
        (sum(f.severity == "warning" for f in receipt.findings), "warning(s)"),
        (sum(r.status == "unverified" for r in results), "unverified claim(s)"),
    ]
    found = ", ".join(f"{n} {label}" for n, label in counts if n) or "no problems found"
    return f"ClaimCheck: {found}. {_claims_line(receipt)}. Receipt: {saved}"


def problems_text(receipt: Receipt) -> str:
    """Block reason for strict mode: only what Claude must fix (false claims, errors)."""
    def plain(text: str, colour: str) -> str:
        return text
    results = receipt.claims.results if receipt.claims else []
    lines = _claim_block("false", [r for r in results if r.status == "false"], plain)
    lines += _finding_block("error", [f for f in receipt.findings if f.severity == "error"], plain)
    return "ClaimCheck strict mode found problems. Fix them, or correct your summary, before finishing:\n" + \
        "\n".join(line for line in lines if line)


def render_markdown(receipt: Receipt) -> str:
    lines = _lines(receipt, lambda text, colour: f"**{text}**")
    lines[0] = "# ClaimCheck receipt"
    return "\n".join(f"{line}  " if line else line for line in lines) + "\n"


def save_markdown(receipt: Receipt, repo: Path) -> Path:
    folder = repo / ".claimcheck"
    receipts = folder / "receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")  # keep receipts out of git and out of the next diff
    path = receipts / f"{datetime.now():%Y%m%d-%H%M%S-%f}.md"
    path.write_text(render_markdown(receipt), encoding="utf-8")
    return path
