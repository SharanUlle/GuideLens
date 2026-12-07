"""
STEP 1: PDF text & section parsing.

Uses PyMuPDF (fitz) to read the uploaded PDF page by page, so every
extracted paragraph keeps its real page number (needed later for the
highlighted PDF in step 6, and for pointing a human reviewer at the right
page for "Check Manually" items). Paragraphs are also tagged with a rough
PRISMA section (Title/Abstract/Introduction/Methods/Results/Discussion/
Other Information) using heading keywords, which step 3's retrieval uses
to prioritise the right part of the paper for each checklist item.

NOTE: requires PyMuPDF installed (`pip install pymupdf`, imported as
`fitz`). This file's syntax has been checked, but the actual PDF
extraction has not been run in the sandbox used to build this project,
since PyMuPDF and a sample PDF binary aren't available there. Test this
module first, on a real PDF, before relying on it.
"""

import re
from typing import List

import fitz  # PyMuPDF

from models import Paragraph

SECTION_HEADINGS = {
    "Abstract": ["abstract"],
    "Introduction": ["introduction", "background"],
    "Methods": ["methods", "materials and methods", "methodology"],
    "Results": ["results", "findings"],
    "Discussion": ["discussion", "conclusion", "conclusions"],
    "Other Information": [
        "funding", "competing interests", "conflict of interest",
        "data availability", "acknowledgements", "registration", "supplementary",
    ],
    "References": ["references", "bibliography"],
}


def heading_of(line: str):
    """Return the section a single line introduces, or None."""
    line = line.strip().lower()
    for section, keywords in SECTION_HEADINGS.items():
        for kw in keywords:
            if re.fullmatch(rf"(\d+\.?\s*)?{kw}\s*:?", line):
                return section
    for kw in SECTION_HEADINGS["Other Information"]:
        if re.match(rf"{kw}(\s+statement)?\s*:", line):
            return "Other Information"
    return None


def split_at_headings(chunk: str, current_section: str):
    """Yield (section, text) pieces, starting a new piece at every heading
    line. The heading line itself is kept at the top of its piece."""
    section, buf = current_section, []
    for line in chunk.split("\n"):
        h = heading_of(line)
        if h is not None and h != section:
            if buf:
                yield section, "\n".join(buf)
            buf, section = [], h
        buf.append(line)
    if buf:
        yield section, "\n".join(buf)


def split_into_paragraphs(page_text: str) -> List[str]:
    """Split a page's raw text into paragraph-sized chunks. PyMuPDF
    preserves blank lines fairly well for born-digital academic PDFs, so a
    blank-line split is the first attempt, falling back to sentence
    grouping for pages that extract as one dense block."""
    # Heading lines are hard boundaries: otherwise the sentence-grouping
    # fallback below re-joins lines with spaces and glues a heading onto the
    # end of the previous sentence ("...evidence. Results").
    page_text = "\n".join(f"\n\n{l}\n\n" if heading_of(l) else l for l in page_text.split("\n"))
    raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", page_text) if p.strip()]
    if len(raw_paragraphs) >= 2:
        return raw_paragraphs

    # Fallback: group sentences into ~500-character chunks.
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", page_text.strip())
    chunks, current = [], ""
    for s in sentences:
        if len(current) + len(s) > 500 and current:
            chunks.append(current.strip())
            current = s
        else:
            current += " " + s
    if current.strip():
        chunks.append(current.strip())
    return chunks


MAX_CHUNK_CHARS = 700  # MiniLM only embeds ~256 tokens; longer paragraphs lose their tail


def split_long(text: str, limit: int = MAX_CHUNK_CHARS) -> List[str]:
    """Split an over-long paragraph at sentence boundaries into <=limit pieces
    (a single over-long sentence is kept whole). Pieces are exact substrings."""
    if len(text) <= limit:
        return [text]
    pieces, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
        if cur and len(cur) + 1 + len(sent) > limit:
            pieces.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}" if cur else sent
    if cur:
        pieces.append(cur)
    return pieces


def parse_pdf(pdf_path: str) -> List[Paragraph]:
    """Extract every paragraph from the PDF, each tagged with its real
    page number and an inferred PRISMA section."""
    doc = fitz.open(pdf_path)
    paragraphs: List[Paragraph] = []
    current_section = "Title"
    seen_intro = False

    for page_index in range(len(doc)):
        page = doc[page_index]
        page_text = page.get_text()
        for raw in split_into_paragraphs(page_text):
            for section, text in split_at_headings(raw, current_section):
                # Structured-abstract sub-headings ("Methods", "Results"...) appear
                # before the Introduction and belong to the Abstract.
                if not seen_intro and section in ("Methods", "Results", "Discussion"):
                    section = "Abstract"
                seen_intro = seen_intro or section == "Introduction"
                current_section = section
                if len(text) < 20:
                    continue  # skip bare headings, headers/footers, page numbers
                for piece in split_long(text):
                    paragraphs.append(Paragraph(page=page_index + 1, section=section, text=piece))

    doc.close()
    return paragraphs


def full_text_from_paragraphs(paragraphs: List[Paragraph]) -> str:
    return "\n\n".join(p.text for p in paragraphs)
