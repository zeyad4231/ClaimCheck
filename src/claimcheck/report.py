"""Report (SPEC 5.6): terminal receipt, JSON, and a saved markdown copy."""

from datetime import datetime
from pathlib import Path

import typer
from pydantic import BaseModel

from claimcheck.models import Changes, Finding, TestRun, Turn

READ_FIRST_MAX = 3
INFO_SHOWN_MAX = 5
_ORDER = {"error": 0, "warning": 1, "info": 2}
_LABEL = {"error": ("ERROR", "red"), "warning": ("WARN", "yellow"), "info": ("INFO", "blue")}


class ReadFirst(BaseModel):
    file: str
    added: int
    removed: int
    reason: str


class Receipt(BaseModel):
    session: str | None
    prompt_index: int | None
    has_final_message: bool
    claims_checked: bool = False  # claim layer not built yet
    test_runs: list[TestRun]
    findings: list[Finding]
    read_first: list[ReadFirst]
    warnings: list[str]
    exit_code: int


def build_receipt(session: Path | None, turn: Turn, changes: Changes, test_runs: list[TestRun],
                  findings: list[Finding], extra_warnings: list[str] = ()) -> Receipt:
    findings = sorted(findings, key=lambda f: (_ORDER[f.severity], f.file or "", f.line or 0))
    return Receipt(
        session=str(session) if session else None,
        prompt_index=turn.prompt_index,
        has_final_message=turn.final_message is not None,
        test_runs=test_runs,
        findings=findings,
        read_first=_read_first(changes, findings),
        warnings=[*extra_warnings, *changes.warnings],
        exit_code=1 if any(f.severity == "error" for f in findings) else 0,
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


def _where(f: Finding) -> str:
    return f"{f.file}:{f.line}" if f.file and f.line else (f.file or "")


def _lines(receipt: Receipt, style) -> list[str]:
    """Receipt as text lines; `style(text, colour)` adds colour (identity for markdown)."""
    session = Path(receipt.session).name if receipt.session else "none"
    prompt = "-" if receipt.prompt_index is None else f"#{receipt.prompt_index}"
    out = [
        style("ClaimCheck receipt", "bold"),
        f"Session {session}  |  prompt {prompt}  |  final message: {'yes' if receipt.has_final_message else 'no'}",
        f"Tests: {_tests_line(receipt.test_runs)}",
        "Claims: not checked (claim layer not built yet)",
    ]
    by_sev = {s: [f for f in receipt.findings if f.severity == s] for s in _ORDER}
    for sev in _ORDER:  # false claims would go first; errors, warnings, info follow
        items = by_sev[sev]
        if not items:
            continue
        label, colour = _LABEL[sev]
        out.append("")
        out.append(style(f"{label} ({len(items)})", colour))
        shown = items if sev != "info" else items[:INFO_SHOWN_MAX]
        for f in shown:
            where = _where(f)
            out.append(f"  [{f.check}] {where + ' ' if where else ''}{f.message}")
            if f.evidence and sev != "info":
                out.append(f"      {f.evidence}")
        if len(items) > len(shown):
            out.append(f"  ... and {len(items) - len(shown)} more")
    if not receipt.findings:
        out += ["", style("No findings.", "green")]
    if receipt.read_first:
        out += ["", style("Read first", "bold")]
        out += [f"  {i}. {r.file} (+{r.added} -{r.removed}) {r.reason}" for i, r in enumerate(receipt.read_first, 1)]
    if receipt.warnings:
        out += ["", *(f"Note: {w}" for w in receipt.warnings)]
    return out


def render_terminal(receipt: Receipt) -> str:
    def style(text: str, colour: str) -> str:
        return typer.style(text, bold=True) if colour == "bold" else typer.style(text, fg=colour, bold=True)
    return "\n".join(_lines(receipt, style))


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
