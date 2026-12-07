"""
STEP 5: Deterministic Python Verifier.

This is GuideLens's core engineering contribution: a zero-LLM-calls check
that audits the LLM Judge's own output. It never trusts the Judge's verdict
on its word -- it re-derives the verdict from the actual PDF text.

Logic (matches the project blueprint exactly):
1. If judge_verdict is "Not Reported" or "Not Applicable", keep it as-is
   (nothing to verify -- there's no quote to check).
2. Quote existence check: fuzzy-match the quoted evidence against the full
   PDF text (rapidfuzz.fuzz.partial_ratio >= 85, tolerant of whitespace/
   line-break artifacts from PDF extraction, but not of fabricated quotes).
   If it doesn't exist -> override to "Check Manually".
3. Required-elements & vague-phrase check: does the quote (plus nearby
   context) actually contain every mandatory sub-element for this item?
   Does it match a known vague-phrase pattern? If so, downgrade
   "Reported" -> "Partly Reported" (or "Check Manually" if the judge and
   verifier now disagree on basically everything).
4. Otherwise, the judge's verdict stands, verified.
"""

import re
from typing import List

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover - only hit if rapidfuzz isn't installed yet
    fuzz = None

from models import PrismaItem, JudgeOutput, ItemAuditResult

QUOTE_MATCH_THRESHOLD = 85


def normalize(text: str) -> str:
    """Collapse whitespace and lowercase, so PDF line-break artifacts and
    hyphenation don't cause false "quote not found" results."""
    text = text.replace("-\n", "").replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def quote_exists_in_text(quote: str, full_text: str) -> bool:
    """Fuzzy substring check: does `quote` appear in `full_text`, tolerating
    minor PDF-extraction noise but not a fabricated or paraphrased quote?"""
    if not quote or len(quote.strip()) < 10:
        return False

    norm_quote = normalize(quote)
    norm_text = normalize(full_text)

    if norm_quote in norm_text:
        return True

    if fuzz is None:
        # rapidfuzz not installed in this environment -- fall back to a
        # stricter prefix check so the verifier never silently passes an
        # unverifiable quote. Install rapidfuzz for the full fuzzy check.
        prefix = norm_quote[:60]
        return len(prefix) >= 20 and prefix in norm_text

    # Slide a window the length of the quote across the text and take the
    # best partial-ratio score, so one fuzzy match is enough (partial_ratio
    # alone on very long texts can be unreliable; this keeps it bounded).
    window = len(norm_quote)
    best = 0
    step = max(1, window // 2)
    for start in range(0, max(1, len(norm_text) - window + 1), step):
        chunk = norm_text[start:start + window]
        score = fuzz.partial_ratio(norm_quote, chunk)
        if score > best:
            best = score
        if best >= QUOTE_MATCH_THRESHOLD:
            break
    return best >= QUOTE_MATCH_THRESHOLD


def find_missing_elements(item: PrismaItem, quote: str, context: str) -> List[str]:
    """Which of this item's required_elements are NOT found in the quote
    (or its surrounding context)? Returns the list of missing element names."""
    haystack = normalize((quote or "") + " " + (context or ""))
    missing = []
    for el in item.required_elements:
        found = any(re.search(p, haystack, re.IGNORECASE) for p in el.patterns)
        if not found:
            missing.append(el.name)
    return missing


def matches_vague_phrase(item: PrismaItem, quote: str) -> str:
    """Returns the matched vague phrase if the quote is a known vague
    claim for this item, otherwise an empty string."""
    low = normalize(quote)
    for phrase in item.vague_phrases:
        if phrase.lower() in low:
            return phrase
    return ""


def verify_item(item: PrismaItem, judge_output: JudgeOutput, full_text: str,
                 context: str = "") -> ItemAuditResult:
    """Apply the full verifier logic to one item and return the final,
    verified ItemAuditResult."""
    verdict = judge_output.judge_verdict
    quote = (judge_output.evidence_quote or "").strip()
    missing: List[str] = []
    reason = ""

    if verdict in ("Not Reported", "Not Applicable"):
        return ItemAuditResult(
            item_id=item.id,
            topic=item.topic,
            requirement=item.requirement,
            judge_verdict=verdict,
            final_verdict=verdict,
            evidence_quote="",
            page_number=judge_output.page_number,
            quote_verified_in_pdf=False,
            missing_details=[],
            verifier_reason="No verification needed: judge found no evidence to check."
            if verdict == "Not Reported" else "Item not applicable to this review.",
        )

    quote_ok = quote_exists_in_text(quote, full_text)
    if not quote_ok:
        return ItemAuditResult(
            item_id=item.id,
            topic=item.topic,
            requirement=item.requirement,
            judge_verdict=verdict,
            final_verdict="Check Manually",
            evidence_quote=quote,
            page_number=judge_output.page_number,
            quote_verified_in_pdf=False,
            missing_details=judge_output.missing_details,
            verifier_reason="Hallucinated or unverified quote: the judge's quoted "
                             "text could not be matched against the extracted PDF text.",
        )

    missing = find_missing_elements(item, quote, context)
    vague_hit = matches_vague_phrase(item, quote)

    final_verdict = verdict
    if vague_hit or missing:
        if verdict == "Reported":
            if not missing and not vague_hit:
                final_verdict = "Reported"
            elif len(missing) >= len(item.required_elements):
                # Judge said Reported but the verifier finds *zero*
                # required elements present -- strong disagreement.
                final_verdict = "Check Manually"
                reason = (
                    f"Judge/Verifier disagreement: judge said Reported, but none of the "
                    f"required elements {[e.name for e in item.required_elements]} were "
                    f"found in the quoted text. Flagged for human review."
                )
            else:
                final_verdict = "Partly Reported"
                parts = []
                if vague_hit:
                    parts.append(f'vague phrasing ("{vague_hit}")')
                if missing:
                    parts.append(f"missing detail(s): {', '.join(missing)}")
                reason = "Downgraded to Partly Reported -- " + " and ".join(parts) + "."
        else:
            reason = f"Verified as {verdict}; missing detail(s): {', '.join(missing)}." if missing else f"Verified as {verdict}."
    else:
        reason = "Quote verified in source; all required elements present."

    return ItemAuditResult(
        item_id=item.id,
        topic=item.topic,
        requirement=item.requirement,
        judge_verdict=verdict,
        final_verdict=final_verdict,
        evidence_quote=quote,
        page_number=judge_output.page_number,
        quote_verified_in_pdf=True,
        missing_details=missing,
        verifier_reason=reason,
    )
