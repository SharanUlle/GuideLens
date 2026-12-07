# GuideLens demo guide

## Before presenting (5 min)
1. `./run_demo.sh` -> opens http://localhost:8000 (the HTML UI is served by the backend; no Streamlit needed).
   If it says port 8000 is busy: `kill $(lsof -tiTCP:8000 -sTCP:LISTEN)` then rerun.
2. `demo/demo_paper.pdf` is already pre-run and cached: uploading it returns instantly (labelled 'cached result of an earlier live run'). A NEW paper takes ~50 s live (measured once on the demo paper: 49 s, 0 LLM errors). To pre-cache another paper, upload it once beforehand.
3. Fallback: **Load Saved Demo** shows a REAL earlier run with no API calls (title is tagged "SAVED real run"). Say so out loud.
4. Free-tier limits: Gemini free tier has a DAILY request cap per model (a full audit uses ~25 requests). Do not run batch jobs (ablation) before presenting. A live audit takes ~50 s. Start it, then explain the backend while it runs.
5. The Streamlit app (`frontend/`) still works as an alternative, but the HTML UI is the demo UI.

## Flow (about 8 min)
1. Problem: PRISMA 2020 = 27 reporting items; authors omit things and a chatbot says "looks fine".
2. Upload `demo_paper.pdf` -> Run PRISMA 2020 Check. While it runs, walk the 6 steps:
   - S1 PyMuPDF parse, real page numbers, section tagging
   - S2 regex rules (title, registration ID, competing interests): no LLM
   - S3 embeddings retrieval (MiniLM) + section priority + keyword boost -> top-6 passages per item
   - S4 LLM judge (Gemini; Groq fallback) returns verdict + quote
   - S5 Verifier: PURE PYTHON, zero LLM. Fuzzy-checks the quote exists in the PDF, checks required elements, downgrades unsupported "Reported"
   - S6 colour-coded highlighted PDF
3. Show: KPI cards, checklist, Evidence & Verifier Inspector (click an item), quote highlighted in the manuscript, Highlighted PDF button, CSV/JSON export.
4. Toggle 'Plain LLM Baseline' (top right) to compare. In the saved run the plain LLM said Reported for 27/27; GuideLens said 13 Reported / 8 Partly / 3 Check Manually / 3 Not Reported (saved run on demo paper).

## Honest statements (say these before they ask)
- Saved numbers above are ONE run on ONE paper, not an evaluation. Formal metrics (precision/recall/F1/kappa, Not-Reported recall) come from `evaluation/compute_metrics.py` on hand-labelled papers.
- The LLM is non-deterministic: the saved audit (16/6/2/3 Reported/Partly/Check/Not) and the saved comparison's V4 column differ slightly for the same paper.
- Some "Not Reported" verdicts (e.g. items 16, 19, 20 here) may be judge errors: the verifier does not audit "Not Reported". Listed as limitation / future work.
- Verifier guarantees quotes are real text in the PDF (24/24 verified in the saved audit); it does not prove the quote is sufficient.

## Likely questions
- Why not just prompt better? V1/V2 ablation answers that with measured numbers (after labelling).
- Why is the verifier not an LLM? Deterministic, reproducible, cannot hallucinate.
- Scanned PDFs? Out of scope (no OCR). Other guidelines (CONSORT etc.)? Future work.
