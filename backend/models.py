"""
Pydantic data schemas shared across the pipeline and the FastAPI endpoints.
Keeping these in one file means every step speaks the same shape, and the
API's request/response docs (at /docs) are generated automatically.
"""

from typing import List, Optional, Literal
from pydantic import BaseModel, Field

Verdict = Literal["Reported", "Partly Reported", "Not Reported", "Check Manually", "Not Applicable"]


class RequiredElement(BaseModel):
    name: str
    patterns: List[str]


class PrismaItem(BaseModel):
    id: str
    section: str
    topic: str
    requirement: str
    target_sections: List[str]
    check_type: Literal["rule", "llm_plus_verifier"]
    required_elements: List[RequiredElement]
    vague_phrases: List[str] = Field(default_factory=list)
    applicable_if: Optional[str] = None  # e.g. "meta_analysis_performed"


class Paragraph(BaseModel):
    page: int
    section: str
    text: str


class JudgeOutput(BaseModel):
    """What the LLM Judge (step 4) returns for one item, before verification."""
    item_id: str
    judge_verdict: Verdict
    evidence_quote: str = ""
    page_number: Optional[int] = None
    missing_details: List[str] = Field(default_factory=list)


class ItemAuditResult(BaseModel):
    """Final, verified result for one PRISMA item (step 5 output)."""
    item_id: str
    topic: str
    requirement: str
    judge_verdict: Verdict
    final_verdict: Verdict
    evidence_quote: str = ""
    page_number: Optional[int] = None
    quote_verified_in_pdf: bool = False
    missing_details: List[str] = Field(default_factory=list)
    verifier_reason: str = ""


class AuditReport(BaseModel):
    """Full report returned by POST /analyze."""
    filename: str
    total_items: int
    results: List[ItemAuditResult]
    highlighted_pdf_path: Optional[str] = None


class CompareReport(BaseModel):
    """Returned by POST /compare: V1 (plain LLM) vs V4 (full GuideLens)."""
    filename: str
    plain_llm: List[ItemAuditResult]
    guidelens: List[ItemAuditResult]
