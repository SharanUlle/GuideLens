"""
Runs 4 progressively more sophisticated versions of GuideLens on a folder
of PDFs, saving every version's per-item verdicts to one CSV, ready for
compute_metrics.py. This is what produces the real numbers for the
"Omission-Focused Evaluation" section of the report -- no number in that
section should come from anywhere else.

    V1 (Plain LLM)            - whole PDF text, one generic prompt, no checklist JSON, no retrieval, no verifier
    V2 (Checklist Prompt)     - whole PDF text + the 27-item checklist, still no retrieval, no verifier
    V3 (Checklist + RAG)      - retrieval (step 3) + LLM judge with quotes (step 4), WITHOUT the verifier (step 5)
    V4 (Full GuideLens)       - everything: steps 1-5

Usage:
    python run_ablation.py --pdf-folder ./papers --limit 20 --out results.csv
    python run_ablation.py --pdf-folder ./papers --limit 108 --out results_full.csv

NOTE: this file's syntax and CLI argument handling have been checked, but
the actual LLM calls inside each run_v*() function have not been run in
the sandbox used to build this project (no internet/API keys there).
Run this for real on his machine, with real PDFs and real keys, to get
the real numbers his report needs.
"""

import argparse
import csv
import json
import os
import sys
import time
from typing import List

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import truststore
from dotenv import load_dotenv

truststore.inject_into_ssl()  # corporate TLS inspection
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))  # before step4 reads keys

import pipeline as be_pipeline
import step1_pdf_parser as parser
import step3_retriever as retriever
import step4_llm_judge as judge

# Ablation validity: every version must use the SAME model, so no Groq fallback here.
judge.GROQ_API_KEY = ""
from models import ItemAuditResult, JudgeOutput
from step5_verifier import verify_item

PLAIN_PROMPT_TEMPLATE = """You are reviewing a research paper. Check this paper against the PRISMA 2020 reporting guideline for systematic reviews.
For each of the 27 PRISMA 2020 items, decide if it is "Reported", "Partly Reported", or "Not Reported" in the paper below, and quote the relevant sentence if there is one.
Return a JSON array of 27 objects: {{"id": "1".."27", "judge_verdict": "...", "evidence_quote": "..."}}.

PAPER TEXT:
{full_text}"""


def _simple_llm_call(prompt: str) -> list:
    """One-shot call used by V1 and V2 (whole-document prompts, no
    retrieval). Tries Gemini, then Groq -- same provider order as step 4."""
    import requests

    if judge.GEMINI_API_KEY:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{judge.GEMINI_MODEL}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        last = None
        for attempt in range(6):
            try:
                resp = requests.post(url, headers={"x-goog-api-key": judge.GEMINI_API_KEY}, json=payload, timeout=120)
                resp.raise_for_status()
                raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(raw)
            except Exception as e:  # noqa: BLE001 -- retry same model with backoff
                last = e
                print(f"  Gemini attempt {attempt + 1} failed ({type(e).__name__}: {str(e)[:60]}); retrying")
                time.sleep(min(10 * (attempt + 1), 45))
        if not judge.GROQ_API_KEY:
            raise last

    if judge.GROQ_API_KEY:
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {judge.GROQ_API_KEY}"}
        payload = {
            "model": judge.GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=60)
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"]
        return json.loads(raw)

    raise RuntimeError("No GEMINI_API_KEY or GROQ_API_KEY set -- cannot run V1/V2.")


def run_v1_plain_llm(pdf_path: str) -> List[ItemAuditResult]:
    """V1: whole PDF, one generic prompt, no checklist JSON, no retrieval,
    no verifier. This is the baseline GuideLens is designed to beat on
    'Not Reported' recall."""
    items = be_pipeline.load_checklist()
    paragraphs = parser.parse_pdf(pdf_path)
    full_text = parser.full_text_from_paragraphs(paragraphs)

    raw = _simple_llm_call(PLAIN_PROMPT_TEMPLATE.format(full_text=full_text[:30000]))
    raw_by_id = {str(r["id"]): r for r in raw}

    results = []
    for item in items:
        r = raw_by_id.get(item.id, {})
        results.append(ItemAuditResult(
            item_id=item.id,
            topic=item.topic,
            requirement=item.requirement,
            judge_verdict=r.get("judge_verdict", "Not Reported"),
            final_verdict=r.get("judge_verdict", "Not Reported"),  # V1 has no verifier
            evidence_quote=r.get("evidence_quote") or "",
            quote_verified_in_pdf=False,  # V1 never checks this -- that's the whole point
            verifier_reason="V1 baseline: no verifier applied.",
        ))
    return results


def run_v2_checklist_prompt(pdf_path: str) -> List[ItemAuditResult]:
    """V2: whole PDF + the actual 27-item checklist text in the prompt,
    still no retrieval and no verifier."""
    items = be_pipeline.load_checklist()
    paragraphs = parser.parse_pdf(pdf_path)
    full_text = parser.full_text_from_paragraphs(paragraphs)

    checklist_text = "\n".join(f"Item {i.id} [{i.topic}]: {i.requirement}" for i in items)
    prompt = (
        f"Check this paper against every item of the PRISMA 2020 checklist below.\n\n"
        f"{checklist_text}\n\n"
        f"Return a JSON array of 27 objects: "
        f'{{"id": "1".."27", "judge_verdict": "Reported|Partly Reported|Not Reported", "evidence_quote": "..."}}.\n\n'
        f"PAPER TEXT:\n{full_text[:30000]}"
    )
    raw = _simple_llm_call(prompt)
    raw_by_id = {str(r["id"]): r for r in raw}

    results = []
    for item in items:
        r = raw_by_id.get(item.id, {})
        results.append(ItemAuditResult(
            item_id=item.id,
            topic=item.topic,
            requirement=item.requirement,
            judge_verdict=r.get("judge_verdict", "Not Reported"),
            final_verdict=r.get("judge_verdict", "Not Reported"),
            evidence_quote=r.get("evidence_quote") or "",
            quote_verified_in_pdf=False,
            verifier_reason="V2 baseline: checklist-aware prompt, no verifier applied.",
        ))
    return results


_PIPELINE_CACHE: dict = {}


def _pipeline_once(pdf_path: str) -> List[ItemAuditResult]:
    """Run steps 1-5 once per PDF; V3 and V4 both read this one result so they
    share identical judge outputs and differ ONLY by the verifier."""
    if pdf_path not in _PIPELINE_CACHE:
        res = be_pipeline.run_full_pipeline(pdf_path)
        n_err = sum(any("unavailable" in m for m in r.missing_details) for r in res)
        print(f"  pipeline: {n_err} of {len(res)} items had LLM errors" + ("  <-- EXCLUDE THIS PAPER" if n_err else ""))
        _PIPELINE_CACHE[pdf_path] = res
    return _PIPELINE_CACHE[pdf_path]


def run_v3_rag_no_verifier(pdf_path: str) -> List[ItemAuditResult]:
    """V3: retrieval (step 3) + LLM judge with quotes (step 4); the raw judge
    verdict is final, the Verifier (step 5) is ignored. Built from the same
    judge outputs as V4, so V3 vs V4 isolates the Verifier's effect exactly."""
    results = []
    for r in _pipeline_once(pdf_path):
        results.append(r.model_copy(update={
            "final_verdict": r.judge_verdict,
            "quote_verified_in_pdf": False,
            "verifier_reason": "V3: retrieval + LLM judge, verifier deliberately skipped.",
        }))
    return results


def run_v4_full_guidelens(pdf_path: str) -> List[ItemAuditResult]:
    """V4: the full pipeline, steps 1-5."""
    return _pipeline_once(pdf_path)


VERSION_RUNNERS = {
    "V1": run_v1_plain_llm,
    "V2": run_v2_checklist_prompt,
    "V3": run_v3_rag_no_verifier,
    "V4": run_v4_full_guidelens,
}


def main():
    ap = argparse.ArgumentParser(description="Run V1-V4 ablation over a folder of PDFs.")
    ap.add_argument("--pdf-folder", required=True, help="Folder of systematic review PDFs.")
    ap.add_argument("--limit", type=int, default=20, help="Max number of PDFs to process (e.g. 20 or 108).")
    ap.add_argument("--versions", default="V1,V2,V3,V4", help="Comma-separated subset to run, e.g. V1,V4.")
    ap.add_argument("--out", default="ablation_results.csv", help="Output CSV path.")
    args = ap.parse_args()

    pdf_files = sorted(
        f for f in os.listdir(args.pdf_folder) if f.lower().endswith(".pdf")
    )[: args.limit]
    versions_to_run = [v.strip() for v in args.versions.split(",")]

    rows = []

    def save():
        with open(args.out, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["paper", "version", "item_id", "topic", "predicted_verdict"])
            writer.writeheader()
            writer.writerows(rows)

    for pdf_name in pdf_files:
        pdf_path = os.path.join(args.pdf_folder, pdf_name)
        print(f"Processing {pdf_name} ...")
        for version in versions_to_run:
            runner = VERSION_RUNNERS[version]
            try:
                results = runner(pdf_path)
            except Exception as e:  # noqa: BLE001
                print(f"  {version} FAILED on {pdf_name}: {e}")
                continue
            for r in results:
                rows.append({
                    "paper": pdf_name,
                    "version": version,
                    "item_id": r.item_id,
                    "topic": r.topic,
                    "predicted_verdict": r.final_verdict,
                })
        save()  # checkpoint after every paper

    save()
    print(f"\nWrote {len(rows)} rows to {args.out}")
    print("Next: fill in sample_ground_truth.csv with the true verdict for each "
          "(paper, item_id), then run compute_metrics.py to get real Precision/"
          "Recall/F1/Kappa numbers for the report.")


if __name__ == "__main__":
    main()
