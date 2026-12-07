"""
STEP 2: Rule-based fast checks.

Some PRISMA items don't need an LLM call at all -- a plain regex answers
them reliably and instantly (title wording, a PROSPERO/OSF registration
ID, whether a flow diagram is mentioned). Running these first means fewer,
cheaper LLM calls in Step 4, and these items can never be hallucinated.

Only items marked "check_type": "rule" in prisma_2020.json are handled
here; everything else is left for the LLM Judge (step 4) + Verifier (step 5).
"""

import re
from typing import List

from models import PrismaItem, Paragraph, ItemAuditResult

REGISTRATION_PATTERN = re.compile(
    r"(prospero|crd\d{8,}|osf\.io/\w+|registration\s+number\s*[:#]?\s*\S+)",
    re.IGNORECASE,
)


def run_rule_checks(items: List[PrismaItem], paragraphs: List[Paragraph]) -> List[ItemAuditResult]:
    """Run every "rule"-type item against the extracted paragraphs and
    return finished ItemAuditResult objects (no LLM or verifier needed)."""
    full_text = "\n".join(p.text for p in paragraphs)
    results = []

    for item in items:
        if item.check_type != "rule":
            continue

        match_sentence = None
        match_page = None
        for p in paragraphs:
            for el in item.required_elements:
                for pattern in el.patterns:
                    m = re.search(pattern, p.text, re.IGNORECASE)
                    if m:
                        match_sentence = extract_sentence(p.text, m.start())
                        match_page = p.page
                        break
                if match_sentence:
                    break
            if match_sentence:
                break

        if match_sentence:
            results.append(ItemAuditResult(
                item_id=item.id,
                topic=item.topic,
                requirement=item.requirement,
                judge_verdict="Reported",
                final_verdict="Reported",
                evidence_quote=match_sentence,
                page_number=match_page,
                quote_verified_in_pdf=True,
                missing_details=[],
                verifier_reason="Matched by rule-based check (no LLM call needed for this item).",
            ))
        else:
            results.append(ItemAuditResult(
                item_id=item.id,
                topic=item.topic,
                requirement=item.requirement,
                judge_verdict="Not Reported",
                final_verdict="Not Reported",
                evidence_quote="",
                page_number=None,
                quote_verified_in_pdf=False,
                missing_details=[el.name for el in item.required_elements],
                verifier_reason="No rule-based match found anywhere in the manuscript.",
            ))

    return results


def extract_sentence(text: str, match_start: int) -> str:
    """Return the single sentence containing the regex match, not the
    whole paragraph, so the evidence quote stays tight and checkable."""
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    offset = 0
    for s in sentences:
        if offset <= match_start < offset + len(s) + 1:
            return s.strip()
        offset += len(s) + 1
    return text.strip()[:200]
