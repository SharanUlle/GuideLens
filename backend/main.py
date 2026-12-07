"""
FastAPI server exposing /analyze, /compare, and /health.

Run with:
    uvicorn main:app --reload --port 8000

See ../README.md for full setup instructions (API keys, dependency
install, and how the Streamlit frontend talks to this server).
"""

import os
import shutil
import sys
import tempfile

import truststore
from dotenv import load_dotenv

truststore.inject_into_ssl()  # use the OS trust store (corporate TLS inspection breaks certifi)

# Must run before importing pipeline: step4_llm_judge reads the keys at import time.
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # so `evaluation` is importable for /compare

from models import AuditReport, CompareReport
from pipeline import run_full_pipeline, load_checklist

app = FastAPI(title="GuideLens backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Streamlit runs locally by default; tighten this if deployed publicly
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "outputs")
os.makedirs(OUTPUT_DIR, exist_ok=True)


@app.get("/health")
def health():
    checklist = load_checklist()
    return {
        "status": "ok",
        "checklist_items_loaded": len(checklist),
        "gemini_key_set": bool(os.environ.get("GEMINI_API_KEY")),
        "groq_key_set": bool(os.environ.get("GROQ_API_KEY")),
    }


@app.post("/analyze", response_model=AuditReport)
async def analyze(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_in:
        shutil.copyfileobj(file.file, tmp_in)
        input_path = tmp_in.name

    output_path = os.path.join(OUTPUT_DIR, f"highlighted_{file.filename}")

    try:
        results = run_full_pipeline(input_path, highlighted_output_path=output_path)
    finally:
        os.unlink(input_path)

    return AuditReport(
        filename=file.filename,
        total_items=len(results),
        results=results,
        highlighted_pdf_path=output_path,
    )


@app.post("/compare", response_model=CompareReport)
async def compare(file: UploadFile = File(...)):
    """Runs V1 (plain LLM, no checklist/retrieval/verifier) and V4 (full
    GuideLens) on the same PDF, for the frontend's side-by-side Compare
    Mode page. See evaluation/run_ablation.py for V1-V4 definitions used
    in the formal evaluation; this endpoint reuses the same V1 logic."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_in:
        shutil.copyfileobj(file.file, tmp_in)
        input_path = tmp_in.name

    try:
        guidelens_results = run_full_pipeline(input_path)

        from evaluation.run_ablation import run_v1_plain_llm
        plain_llm_results = run_v1_plain_llm(input_path)
    finally:
        os.unlink(input_path)

    return CompareReport(
        filename=file.filename,
        plain_llm=plain_llm_results,
        guidelens=guidelens_results,
    )


# ---------------------------------------------------------------------------
# Web UI (web/index.html) -- served from the same origin as the API.
# ---------------------------------------------------------------------------
ROOT = os.path.join(os.path.dirname(__file__), "..")
WEB_DIR = os.path.join(ROOT, "web")
DEMO_DIR = os.path.join(ROOT, "demo")


def _page_count(pdf_path: str) -> int:
    import fitz
    with fitz.open(pdf_path) as doc:
        return len(doc)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(WEB_DIR, "index.html"))


_JOBS: dict = {}  # job_id -> saved upload path (for the background plain-LLM baseline)
CACHE_DIR = os.path.join(OUTPUT_DIR, "cache")
os.makedirs(CACHE_DIR, exist_ok=True)


@app.post("/audit")
async def audit(file: UploadFile = File(...)):
    """Web UI call: full GuideLens result (V4) + parsed paragraphs. The slow,
    optional plain-LLM baseline is fetched separately via /plain/{job_id}.
    Repeat uploads of identical bytes are served from a disk cache."""
    import hashlib, json
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")
    data = await file.read()
    job_id = hashlib.sha256(data).hexdigest()[:16]

    cached = os.path.join(CACHE_DIR, f"{job_id}.json")
    pdf_path = os.path.join(CACHE_DIR, f"{job_id}.pdf")
    if not os.path.exists(pdf_path):
        open(pdf_path, "wb").write(data)
    _JOBS[job_id] = pdf_path
    if os.path.exists(cached):
        payload = json.load(open(cached))
        payload.update(filename=file.filename, job_id=job_id, source="cached")
        return payload

    import step1_pdf_parser
    output_name = f"highlighted_{job_id}.pdf"
    paragraphs = step1_pdf_parser.parse_pdf(pdf_path)
    guidelens = run_full_pipeline(pdf_path, highlighted_output_path=os.path.join(OUTPUT_DIR, output_name))
    payload = {
        "filename": file.filename,
        "pages": _page_count(pdf_path),
        "paragraphs": [p.model_dump() for p in paragraphs],
        "guidelens": [r.model_dump() for r in guidelens],
        "plain_llm": None,
        "highlighted_pdf": output_name,
        "job_id": job_id,
        "source": "live",
    }
    # Only cache runs where every item got a real LLM verdict.
    if not any(any("unavailable" in m for m in r.missing_details) for r in guidelens):
        json.dump(payload, open(cached, "w"))
    return payload


@app.post("/plain/{job_id}")
def plain(job_id: str):
    """Plain-LLM baseline (V1) for an already-uploaded PDF."""
    import json
    path = _JOBS.get(job_id)
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Unknown job; upload the PDF again.")
    cache = os.path.join(CACHE_DIR, f"{job_id}.plain.json")
    if os.path.exists(cache):
        return json.load(open(cache))
    from evaluation.run_ablation import run_v1_plain_llm
    try:
        out = [r.model_dump() for r in run_v1_plain_llm(path)]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"plain-LLM baseline failed: {type(e).__name__}")
    json.dump(out, open(cache, "w"))
    return out


@app.get("/demo", include_in_schema=False)
def demo():
    """Replays a SAVED real run (no LLM calls) for offline / rate-limited demos."""
    import json
    import step1_pdf_parser
    pdf = os.path.join(DEMO_DIR, "demo_paper.pdf")
    audit_saved = json.load(open(os.path.join(DEMO_DIR, "saved_audit.json")))
    compare_saved = json.load(open(os.path.join(DEMO_DIR, "saved_compare.json")))
    return {
        "filename": "demo_paper.pdf",
        "pages": _page_count(pdf),
        "paragraphs": [p.model_dump() for p in step1_pdf_parser.parse_pdf(pdf)],
        "guidelens": audit_saved["results"],
        "plain_llm": compare_saved["plain_llm"],
        "highlighted_pdf": None,
        "source": "saved",
    }


@app.get("/highlighted/{name}", include_in_schema=False)
def highlighted(name: str):
    path = os.path.join(OUTPUT_DIR, os.path.basename(name))
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="No highlighted PDF for this report.")
    return FileResponse(path, media_type="application/pdf")


@app.get("/demo-pdf", include_in_schema=False)
def demo_pdf():
    return FileResponse(os.path.join(DEMO_DIR, "demo_highlighted.pdf"), media_type="application/pdf")
