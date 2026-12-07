---
title: "GuideLens: Automated PRISMA 2020 Reporting Checker for Systematic Reviews"
subtitle: "B.M.S. College of Engineering, Dept. of CSE: 5th Semester Mini Project. Guide: Manasa M"
---

## One-liner

GuideLens reads a systematic review PDF and checks, item by item, whether it followed the 27 PRISMA 2020 reporting items. For every verdict it shows the exact sentence from the paper that supports it, after a separate program has confirmed that the sentence really is in the paper.

## Introduction

Systematic reviews collect and summarise everything known about one question, and clinicians and policy makers use them to decide on treatments. PRISMA 2020 is the standard 27-item checklist these reviews should follow when *reporting* their methods: how studies were searched for, selected, and assessed for bias, and how results were synthesised. PRISMA checks whether a review reported everything properly, not whether its findings are correct.

Checking a review by hand is slow, because an expert must read the whole paper and tick off each item. A plain AI chatbot looks like an easy fix, but published work reports that LLMs do well on items that are present and poorly on items that are missing. One study of CONSORT checking reported F1 of at most 0.385 for missing items, with a common error of calling a missing item "not applicable" (He et al., 2025, as cited in our literature survey). GuideLens is built around this weakness: it treats *missing* items as the case that matters most, and it does not let an unsupported "Reported" through.

## Abstract

GuideLens is a web tool that audits a systematic review PDF against PRISMA 2020. The pipeline has six steps:

1. **Parse.** PyMuPDF extracts text page by page and tags each paragraph with its section (Abstract, Introduction, Methods, Results, Discussion, Other Information, References) and its real page number.
2. **Rule checks.** Regular expressions settle the items that need no AI (title identifies a systematic review, registration number, competing-interests statement).
3. **Retrieval.** A sentence-embedding model ranks paragraphs against each checklist item. Section priority and keyword matching are added, so the best passages reach the judge.
4. **LLM judge.** For each remaining item, an LLM sees only the retrieved passages and returns a verdict (Reported, Partly Reported, Not Reported, or Check Manually), an evidence quote, and any missing details.
5. **Verifier.** A deterministic Python program, with no LLM calls, checks that the quote exists in the PDF text and that the required elements are present. It downgrades unsupported or vague "Reported" claims, and flags judge/verifier disagreement as *Check Manually* instead of guessing.
6. **Report.** Results appear in a browser interface with a per-item inspector, the supporting quote highlighted in the manuscript, a highlighted copy of the PDF, and CSV/JSON export. A toggle compares the plain-LLM baseline with the full pipeline.

**Evaluation status.** The ablation compares four versions on the same papers with the same model: V1 plain LLM, V2 checklist prompt, V3 retrieval + judge without verifier, V4 full GuideLens. The headline measure is recall on items that are genuinely missing. The set is open-access PLOS ONE systematic reviews with hand-labelled ground truth. Early ablation runs used `gemini-3.1-flash-lite`; the free daily request cap on that model was exhausted, so the final evaluation will be re-run with a single model for all versions and papers. *No accuracy figures are reported in this document until `compute_metrics.py` has been run on those labels.* Everything shown in demonstrations is labelled as a single run on a single paper, not an evaluation.

## Problem Statement

Authors, reviewers and students need a quick and trustworthy way to check whether a systematic review follows PRISMA 2020. Manual checking takes too long. Plain chatbots are fast but too generous: they mark missing items "reported" and do not say when they are unsure.

**Objectives**

- Build a web tool that reads a review PDF and checks it against PRISMA 2020, item by item.
- Give every item a clear verdict together with the evidence sentence from the paper.
- Add a verification step and an "unsure" flag so missing items are not wrongly marked as reported.
- Measure how well the tool catches missing items compared with a plain LLM prompt.

## Software and Hardware Tools Used

**Software / tech stack**

| Component | Technology | Role |
|---|---|---|
| PDF extraction | PyMuPDF | Text with page numbers; section tagging; highlighted output PDF |
| Retrieval | sentence-transformers `all-MiniLM-L6-v2` (local, free) | Embeds paragraphs and checklist items; cosine similarity picks the top passages |
| **LLM judge (primary)** | **Google Gemini `gemini-3.5-flash-lite`**, via the Gemini API (free tier), JSON output mode; on a rate-limit error it retries with `gemini-flash-lite-latest` (free-tier quotas are per model) | Verdict + evidence quote + missing details for each item |
| **LLM judge (fallback)** | **Groq-hosted `openai/gpt-oss-120b`**, temperature 0, JSON mode | Used by the application only when Gemini fails; **disabled during the ablation** so every version uses the same model |
| Verifier | Pure Python (fuzzy substring match, required-element patterns, vague-phrase list) | Zero LLM calls, so it is deterministic and cannot hallucinate |
| Backend | FastAPI (`/audit`, `/analyze`, `/compare`, `/health`), Pydantic models | Runs the pipeline; judge calls run in parallel |
| Frontend | Single-page HTML/Tailwind interface served by FastAPI (a Streamlit version is also included) | Upload, report, inspector, baseline comparison |
| Checklist | JSON file `config/prisma_2020.json` | 27 items with required elements and vague phrases; another guideline can be added without redesigning the system |

**Why these models.** The judge must return structured JSON from short retrieved context, which a small, fast hosted model handles. Using the free tiers keeps the project reproducible at zero cost. The consequence is rate limits: a live audit makes about 25 LLM calls and can slow down or retry when the free quota is shared. The embedding model is local and tiny, so retrieval needs no API. The verifier is deliberately *not* an LLM; this is the central design decision.

**Known model limitations.** The LLM is not deterministic: the same paper can give slightly different verdicts between runs. The verifier checks that a quote is real and that required elements appear, but it does not audit "Not Reported" verdicts, so a wrongly missed item is not caught. Parser and retrieval settings were tuned mostly on one paper, so results on other papers must be measured, not assumed. Scanned PDFs without a text layer are not supported (no OCR).

**Hardware.** A standard laptop or desktop is sufficient. The LLM runs on hosted APIs, and only the small embedding model runs locally on CPU. No GPU is required. An internet connection and API keys (Gemini, optionally Groq) are needed for live analysis; a saved-result mode works offline.

## Conclusion

GuideLens addresses a real gap: general AI chatbots are fast but unreliable at catching reporting omissions in systematic reviews, and no ready-to-use tool checks PRISMA 2020 compliance with evidence-backed, per-item verdicts. By combining rules, retrieval, an LLM judge and a deterministic verifier that re-checks every quoted sentence, GuideLens aims to be more trustworthy than a plain chatbot while being far faster than manual checking.

The working system has been run end to end on real open-access reviews. Whether it actually catches missing items better than a plain LLM is a question for the ablation on hand-labelled papers, and this document makes no claim about that result yet. Remaining work is to finish the labelling, report the measured precision, recall, F1, Cohen's kappa and Not-Reported recall from `compute_metrics.py`, and consider a verifier safeguard for false "Not Reported" verdicts. Because the checklist lives in JSON, the same design can later be extended to CONSORT, SPIRIT or STROBE.
