"""
Master orchestrator: runs Steps 1 -> 6 in sequence for one uploaded PDF.

This is the single place that ties every module together, so main.py's
endpoints stay thin, and evaluation/run_ablation.py can reuse the exact
same pipeline (or a cut-down version of it for V1/V2/V3) when generating
real metrics.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import List

import numpy as np

import step1_pdf_parser as parser
import step2_rule_checker as rules
import step3_retriever as retriever
import step4_llm_judge as judge
import step6_pdf_highlighter as highlighter
from models import PrismaItem, RequiredElement, ItemAuditResult
from step5_verifier import verify_item

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "prisma_2020.json")


def load_checklist() -> List[PrismaItem]:
    raw_items = json.load(open(CONFIG_PATH))
    items = []
    for r in raw_items:
        r = dict(r)
        r["required_elements"] = [RequiredElement(**e) for e in r["required_elements"]]
        items.append(PrismaItem(**r))
    return items


def run_full_pipeline(pdf_path: str, highlighted_output_path: str = None) -> List[ItemAuditResult]:
    """Runs the complete V4 (Full GuideLens) pipeline: Steps 1-6."""
    items = load_checklist()

    # Step 1: parse
    paragraphs = parser.parse_pdf(pdf_path)
    full_text = parser.full_text_from_paragraphs(paragraphs)

    # Step 2: rule-based items (no LLM needed)
    rule_results = rules.run_rule_checks(items, paragraphs)
    rule_item_ids = {r.item_id for r in rule_results}

    # Steps 3 + 4 + 5: embeddings retrieval -> LLM judge -> verifier, for
    # every item NOT already handled by the rule checker.
    llm_items = [i for i in items if i.id not in rule_item_ids]
    paragraph_embeddings = retriever.embed_paragraphs(paragraphs)

    verified_results = list(rule_results)

    # Retrieval is local and fast; do it sequentially, then run the LLM judge
    # calls (the slow part) concurrently. Each item is independent.
    contexts = {i.id: retriever.build_context_for_item(i, paragraphs, paragraph_embeddings) for i in llm_items}

    def judge_one(item):
        try:
            return judge.judge_item(item, contexts[item.id])
        except Exception as e:  # noqa: BLE001
            # Both LLM providers failed (e.g. no key, or rate-limited) --
            # flag for manual review rather than silently guessing.
            return _manual_review_fallback(item, str(e))

    workers = int(os.environ.get("GUIDELENS_WORKERS", "4"))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        judge_outputs = list(pool.map(judge_one, llm_items))  # keeps checklist order

    for item, judge_output in zip(llm_items, judge_outputs):
        verified_results.append(verify_item(item, judge_output, full_text, context=contexts[item.id]))

    # Keep items in checklist order (1-27), not the processing order above.
    order = {i.id: idx for idx, i in enumerate(items)}
    verified_results.sort(key=lambda r: order[r.item_id])

    # Step 6: highlight the verified quotes on a copy of the PDF
    if highlighted_output_path:
        highlighter.highlight_pdf(pdf_path, highlighted_output_path, verified_results)

    return verified_results


def _manual_review_fallback(item: PrismaItem, error_message: str):
    from models import JudgeOutput
    return JudgeOutput(
        item_id=item.id,
        judge_verdict="Check Manually",
        evidence_quote="",
        page_number=None,
        missing_details=[f"LLM Judge unavailable: {error_message}"],
    )
