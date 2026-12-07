"""
Page 1: PRISMA 2020 Audit -- split-screen UI.

Left panel: the 27 expandable PRISMA items (verdict, quote, missing
details). Right panel: the color-coded highlighted PDF, once the backend
has generated it.
"""

import base64
import json
import os
import sys

import requests
import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from components.item_card import render_item_card

BACKEND_URL = "http://localhost:8000"

st.set_page_config(page_title="GuideLens - PRISMA Audit", layout="wide")
st.title("PRISMA 2020 Audit")

uploaded = st.file_uploader("Upload a systematic review PDF", type=["pdf"])

if "audit_report" not in st.session_state:
    st.session_state.audit_report = None

if uploaded is not None:
    if st.button("Run PRISMA 2020 Check", type="primary"):
        with st.spinner("Running the 6-step pipeline (this can take a minute for the LLM steps)..."):
            try:
                resp = requests.post(
                    f"{BACKEND_URL}/analyze",
                    files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                    timeout=300,
                )
                resp.raise_for_status()
                st.session_state.audit_report = resp.json()
            except Exception as e:  # noqa: BLE001
                st.error(f"Analysis failed: {e}")

DEMO_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "demo")
if st.button("Load saved demo result (real earlier run, not live)"):
    saved = json.load(open(os.path.join(DEMO_DIR, "saved_audit.json")))
    saved["highlighted_pdf_path"] = os.path.join(DEMO_DIR, "demo_highlighted.pdf")
    st.session_state.audit_report = saved
    st.caption("Showing a SAVED real result from an earlier run on demo_paper.pdf.")

report = st.session_state.audit_report

if report:
    results = report["results"]
    total = len(results)
    counts = {}
    for r in results:
        counts[r["final_verdict"]] = counts.get(r["final_verdict"], 0) + 1

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total items", total)
    c2.metric("Reported", counts.get("Reported", 0))
    c3.metric("Partly reported", counts.get("Partly Reported", 0))
    c4.metric("Not reported", counts.get("Not Reported", 0))
    c5.metric("Check manually", counts.get("Check Manually", 0))

    csv_rows = ["item_id,topic,final_verdict,evidence_quote"]
    for r in results:
        quote = r["evidence_quote"].replace('"', "'")
        csv_rows.append(f'{r["item_id"]},"{r["topic"]}",{r["final_verdict"]},"{quote}"')
    st.download_button("Download report as CSV", "\n".join(csv_rows), "guidelens_report.csv", "text/csv")
    st.download_button("Download report as JSON", json.dumps(report, indent=2), "guidelens_report.json", "application/json")

    left, right = st.columns([1, 1])

    with left:
        st.subheader("27-item PRISMA checklist")
        for r in results:
            render_item_card(r)

    with right:
        st.subheader("Highlighted PDF")
        pdf_path = report.get("highlighted_pdf_path")
        if pdf_path and os.path.exists(pdf_path):
            with open(pdf_path, "rb") as f:
                pdf_bytes = f.read()
            b64 = base64.b64encode(pdf_bytes).decode()
            st.markdown(
                f'<iframe src="data:application/pdf;base64,{b64}" width="100%" height="900"></iframe>',
                unsafe_allow_html=True,
            )
        else:
            st.info("No highlighted PDF available for this report.")
else:
    st.info("\U0001F446 Upload a PDF and click \"Run PRISMA 2020 Check\" to generate a report.")
