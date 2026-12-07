"""
Streamlit entry point. With files under pages/, Streamlit automatically
builds the sidebar navigation between "1 PRISMA Audit" and "2 Compare
Mode" -- this file is just the landing page shown before either is picked.

Run with:
    streamlit run app.py
(run this from inside the frontend/ folder, with the backend already
running separately via `uvicorn main:app` inside backend/)
"""

import streamlit as st

st.set_page_config(page_title="GuideLens", page_icon="\U0001F4CB", layout="wide")

st.title("\U0001F4CB GuideLens")
st.subheader("Automated PRISMA 2020 Reporting Checker for Systematic Reviews")

st.markdown(
    """
Use the sidebar to pick a page:

- **1 PRISMA Audit** \u2014 upload a systematic review PDF and get a full
  27-item PRISMA 2020 report, with a highlighted PDF viewer alongside it.
- **2 Compare Mode** \u2014 run a Plain LLM baseline and the full GuideLens
  pipeline side by side on the same paper, to see the difference the
  Verifier makes.

Make sure the backend is running first (`uvicorn main:app --reload --port 8000`
inside the `backend/` folder), otherwise the pages above will show a
connection error.
"""
)

BACKEND_URL = "http://localhost:8000"
try:
    import requests
    health = requests.get(f"{BACKEND_URL}/health", timeout=3).json()
    st.success(
        f"Backend connected \u2014 {health['checklist_items_loaded']} PRISMA items loaded. "
        f"Gemini key set: {health['gemini_key_set']}, Groq key set: {health['groq_key_set']}."
    )
except Exception:
    st.error(
        "Could not reach the backend at "
        f"{BACKEND_URL}. Start it with `uvicorn main:app --reload --port 8000` "
        "inside the backend/ folder, then reload this page."
    )
