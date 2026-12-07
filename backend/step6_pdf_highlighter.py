"""
STEP 6: Color-coded PDF highlighter.

Draws a colored highlight box around each item's verified evidence quote,
directly on a copy of the uploaded PDF, using the page number the Verifier
already confirmed in step 5. This is what gives the right-hand "Highlighted
PDF Viewer" panel in the Streamlit frontend its content.

Color coding (matches the project blueprint exactly):
    Green  (#28a745) -> Reported
    Yellow (#ffc107) -> Partly Reported
    Blue   (#007bff) -> Check Manually
    (Not Reported and Not Applicable get no highlight -- nothing to point at)

NOTE: requires PyMuPDF installed (`pip install pymupdf`). This file's
syntax has been checked, but highlighting has not been run on a real PDF
in the sandbox used to build this project (no PyMuPDF/no sample PDF
binary available there). Test this module on a real PDF before relying
on it.
"""

from typing import List

import fitz  # PyMuPDF

from models import ItemAuditResult

COLOR_MAP = {
    "Reported": (0.157, 0.655, 0.271),        # #28a745
    "Partly Reported": (1.0, 0.757, 0.027),   # #ffc107
    "Check Manually": (0.0, 0.482, 1.0),      # #007bff
}


def highlight_pdf(input_pdf_path: str, output_pdf_path: str, results: List[ItemAuditResult]) -> str:
    """Create a copy of the PDF with each verified quote highlighted in
    its verdict's color. Returns the output path."""
    doc = fitz.open(input_pdf_path)

    for result in results:
        color = COLOR_MAP.get(result.final_verdict)
        if color is None or not result.quote_verified_in_pdf or not result.evidence_quote:
            continue  # Not Reported / Not Applicable / unverified quotes get no highlight

        page_index = (result.page_number or 1) - 1
        if page_index < 0 or page_index >= len(doc):
            continue

        page = doc[page_index]
        # search_for() does PyMuPDF's own text search on the page, which is
        # more reliable for highlight placement than re-deriving exact
        # character coordinates ourselves.
        matches = page.search_for(result.evidence_quote[:200])
        if not matches:
            # Try a shorter prefix in case of PDF line-wrap/hyphenation noise.
            matches = page.search_for(result.evidence_quote[:80])

        for rect in matches:
            annot = page.add_highlight_annot(rect)
            annot.set_colors(stroke=color)
            annot.update()

    doc.save(output_pdf_path)
    doc.close()
    return output_pdf_path
