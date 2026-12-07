# GuideLens

Automated PRISMA 2020 Reporting Checker for Systematic Reviews.
FastAPI backend (6-step pipeline) + Streamlit frontend (split-screen audit
+ compare mode) + an evaluation harness for real, reproducible metrics.

## What's been tested, and what hasn't

Being built in a sandbox with **no internet access and no way to install
packages**, not everything here could be run live. Here's the honest
breakdown, so testing effort is spent in the right place first:

| Module | Status |
|---|---|
| `backend/step5_verifier.py` (the core contribution) | **Tested** -- 5 scenarios pass: full match, partial match with correct downgrade, zero-match disagreement, hallucinated quote detection, Not-Reported passthrough |
| `backend/step2_rule_checker.py` | **Tested** -- runs against the real 27-item checklist and sample paragraphs, finds Title/Registration/Competing-interests correctly |
| `config/prisma_2020.json` | **Tested** -- validated as well-formed, all 27 items structurally correct |
| `evaluation/compute_metrics.py` | **Tested end to end** -- ran against synthetic predictions + ground truth, confirmed it correctly measures a plain-LLM-style 0% Not-Reported-recall vs. a verified 100% |
| `backend/step1_pdf_parser.py` | Syntax checked + pure-logic helpers (paragraph splitting, section inference) tested. The actual `fitz`-based PDF extraction needs a real PDF + PyMuPDF installed -- **test this first** on a real paper |
| `backend/step3_retriever.py` | Syntax checked, core cosine-similarity math tested. Needs `sentence-transformers` installed (first run downloads the ~80MB model, so needs internet once) |
| `backend/step4_llm_judge.py` | Syntax checked, prompt-building logic tested. The actual Gemini/Groq API calls need real keys -- **test this second** |
| `backend/step6_pdf_highlighter.py` | Syntax checked only. Needs a real PDF + PyMuPDF to confirm highlight placement looks right |
| `backend/main.py`, `pipeline.py` | Syntax checked only (they import everything above) |
| `frontend/*` (Streamlit) | Syntax checked only -- Streamlit itself wasn't installed in the sandbox, so nothing has actually been *seen* rendered |
| `evaluation/run_ablation.py` | Syntax checked only -- needs real PDFs + API keys to run for real |

**Recommended test order:** 1) rule checker + verifier (already done, trust these), 2) PDF parser on one real paper, 3) a single `/analyze` call end to end with one key set, 4) the Streamlit pages, 5) the full ablation run.

## 1. Get API keys

**Gemini (primary):**
1. Go to https://aistudio.google.com/ and sign in.
   - **Important:** if signing in with a college/school Google account shows
     "you do not have access to AI Studio" or similar, that's the
     organization's Google Workspace admin blocking it for managed
     accounts -- it's not fixable from the browser. Use a personal
     `@gmail.com` account instead.
2. Click **Get API key** -> **Create API key**, copy it.

**Groq (fallback, independent of Google):**
1. Go to https://console.groq.com/ and sign up (also free).
2. Create an API key under API Keys in the dashboard.

## 2. Install and configure

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and paste in your real keys.

## 3. Run the backend

```bash
cd backend
uvicorn main:app --reload --port 8000
```

Open http://localhost:8000/health -- you should see
`"checklist_items_loaded": 27` and both key flags reflecting what you set.

## 4. Run the frontend (separate terminal)

```bash
cd frontend
streamlit run app.py
```

This opens in your browser. The landing page confirms it can reach the
backend; use the sidebar to open **1 PRISMA Audit** or **2 Compare Mode**.

## 5. Run the evaluation harness (for real report numbers)

Put a folder of systematic review PDFs together (the blueprint suggests
15-20 to start, scaling to the full 108-paper benchmark later), then:

```bash
cd evaluation
python run_ablation.py --pdf-folder ./papers --limit 20 --out ablation_results.csv
```

Fill in `sample_ground_truth.csv` with the true verdict for each
`(paper, item_id)` pair you want to score against (a few team members
labelling a subset by hand is the realistic path here), then:

```bash
python compute_metrics.py --predictions ablation_results.csv --ground-truth sample_ground_truth.csv --out metrics_table.csv
```

Copy the printed table straight into the report -- never hand-type a
number here, per the project blueprint's own rule against fabricated
metrics.

## Folder structure

```text
guidelens/
├── .env.example
├── requirements.txt
├── config/prisma_2020.json
├── backend/
│   ├── main.py, models.py, pipeline.py
│   ├── step1_pdf_parser.py
│   ├── step2_rule_checker.py
│   ├── step3_retriever.py
│   ├── step4_llm_judge.py
│   ├── step5_verifier.py
│   └── step6_pdf_highlighter.py
├── frontend/
│   ├── app.py
│   ├── pages/1_PRISMA_Audit.py
│   ├── pages/2_Compare_Mode.py
│   └── components/item_card.py
└── evaluation/
    ├── run_ablation.py
    ├── compute_metrics.py
    └── sample_ground_truth.csv
```
