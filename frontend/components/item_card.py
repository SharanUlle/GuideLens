"""
Reusable Streamlit component: one expandable card for a single PRISMA item
result. Used by both frontend pages so the two pages look consistent.
"""

import streamlit as st

VERDICT_COLOR = {
    "Reported": "#28a745",
    "Partly Reported": "#ffc107",
    "Not Reported": "#dc3545",
    "Check Manually": "#007bff",
    "Not Applicable": "#6c757d",
}

VERDICT_ICON = {
    "Reported": "\u2705",
    "Partly Reported": "\u26a0\ufe0f",
    "Not Reported": "\u274c",
    "Check Manually": "\U0001F535",
    "Not Applicable": "\u26aa",
}


def render_item_card(result: dict):
    """`result` is one ItemAuditResult, as a dict (e.g. from the backend's
    JSON response -- call .model_dump() / .dict() on the Pydantic object
    before passing it in here)."""
    verdict = result.get("final_verdict", "Not Reported")
    color = VERDICT_COLOR.get(verdict, "#6c757d")
    icon = VERDICT_ICON.get(verdict, "")

    header = f"{icon} Item {result['item_id']} \u2014 {result['topic']} ({verdict})"

    with st.expander(header):
        st.markdown(
            f'<div style="border-left: 4px solid {color}; padding-left: 0.6rem;">'
            f'<b>PRISMA requirement:</b> {result["requirement"]}</div>',
            unsafe_allow_html=True,
        )

        if result.get("evidence_quote"):
            st.markdown("**Evidence quote:**")
            st.markdown(f"> {result['evidence_quote']}")
            if result.get("page_number"):
                st.caption(f"Page {result['page_number']}")

        if result.get("missing_details"):
            st.markdown("**Missing details:** " + ", ".join(result["missing_details"]))

        if result.get("verifier_reason"):
            st.caption(f"Verifier note: {result['verifier_reason']}")

        if result.get("judge_verdict") != verdict:
            st.caption(
                f"\u26a0\ufe0f Verifier changed the verdict: judge said "
                f"\"{result.get('judge_verdict')}\", final verdict is \"{verdict}\"."
            )
