"""
Page 2: Compare Mode -- Plain LLM (V1) vs. Full GuideLens (V4), side by
side on the same uploaded PDF. This is the page that visually makes the
project's core argument: a plain LLM over-rates missing items; GuideLens
catches them.
"""

import json
import os
import sys

import requests
import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from components.item_card import render_item_card

BACKEND_URL = "http://localhost:8000"

st.set_page_config(page_title="GuideLens - Compare Mode", layout="wide")
st.title("Plain LLM vs. GuideLens")
st.caption(
    "Runs V1 (a plain LLM prompt, no checklist, no retrieval, no verifier) "
    "and V4 (the full GuideLens pipeline) on the same paper, so you can see "
    "exactly where they disagree."
)

uploaded = st.file_uploader("Upload a systematic review PDF", type=["pdf"], key="compare_uploader")

if "compare_report" not in st.session_state:
    st.session_state.compare_report = None

if uploaded is not None:
    if st.button("Run Comparison", type="primary"):
        with st.spinner("Running both versions (this calls the LLM twice as many times as a single audit)..."):
            try:
                resp = requests.post(
                    f"{BACKEND_URL}/compare",
                    files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                    timeout=600,
                )
                resp.raise_for_status()
                st.session_state.compare_report = resp.json()
            except Exception as e:  # noqa: BLE001
                st.error(f"Comparison failed: {e}")

if st.button("Load saved comparison (real earlier run, not live)"):
    st.session_state.compare_report = json.load(
        open(os.path.join(os.path.dirname(__file__), "..", "..", "demo", "saved_compare.json")))
    st.caption("Showing a SAVED real comparison from an earlier run on demo_paper.pdf.")

report = st.session_state.compare_report

if report:
    plain = {r["item_id"]: r for r in report["plain_llm"]}
    full = {r["item_id"]: r for r in report["guidelens"]}

    disagreements = [
        item_id for item_id in plain
        if plain[item_id]["final_verdict"] != full.get(item_id, {}).get("final_verdict")
    ]
    st.metric("Items where Plain LLM and GuideLens disagree", len(disagreements))

    left, right = st.columns(2)
    with left:
        st.subheader("V1 \u2014 Plain LLM")
        for item_id in sorted(plain, key=int):
            render_item_card(plain[item_id])
    with right:
        st.subheader("V4 \u2014 Full GuideLens")
        for item_id in sorted(full, key=int):
            render_item_card(full[item_id])
else:
    st.info("\U0001F446 Upload a PDF and click \"Run Comparison\" to see both versions side by side.")
