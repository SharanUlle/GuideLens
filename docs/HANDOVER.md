# GuideLens: handover

## Run it (10 min)
```
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put YOUR OWN keys in .env (never commit it)
./run_demo.sh               # opens http://localhost:8000
```
Keys: Gemini (aistudio.google.com, personal Google account) and optionally Groq (console.groq.com).
Free tier has a DAILY per-model request cap (~25 requests per audit). Models are set in `.env`
(`GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `GROQ_MODEL`).
If macOS shows `_encode/_decode` noise or `cd` oddities (gvm hook), they are harmless / use `builtin cd`.

## Layout
`backend/` FastAPI + 6-step pipeline (step5_verifier.py is pure Python, keep it LLM-free) · `web/index.html` UI ·
`frontend/` alternative Streamlit UI · `config/prisma_2020.json` checklist · `evaluation/` ablation + metrics ·
`demo/` saved real run for offline demos · `docs/` report.

## Status (honest)
- Working: upload -> 27-item audit with verified quotes, highlighted PDF, plain-LLM comparison, CSV/JSON export, result cache.
- NOT done: formal evaluation. `evaluation/run_ablation.py` ran on ~11 of 19 papers (partial, mixed models, some V1 rows missing:
  not valid for metrics). Re-run it on one model after labelling.
- To finish: hand-label `evaluation/ground_truth_template.csv` (Reported / Partly Reported / Not Reported / Not Applicable),
  re-run the ablation, run `python evaluation/compute_metrics.py --predictions ... --ground-truth ...`, then update the
  slides/report with ONLY those numbers.
- Known weaknesses: judge sometimes says "Not Reported" when the answer exists (verifier does not audit those);
  verdicts vary run to run; parser/retrieval tuned mostly on one paper; no OCR for scanned PDFs.
