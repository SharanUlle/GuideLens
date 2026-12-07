"""
STEP 4: LLM Judge.

Takes the top-k retrieved paragraphs for ONE PRISMA item (from step 3) and
asks an LLM for a verdict + a verbatim quote. Tries Gemini first (primary,
per the project blueprint); if that call fails or the key isn't set, falls
back to Groq's free-tier API. This step's output is never trusted as
final -- step 5 (the Verifier) always re-checks it against the real PDF
text afterwards.

Needs GEMINI_API_KEY and/or GROQ_API_KEY set as environment variables
(see .env.example). NOTE: this file's syntax has been checked, but no live
API call has been made from the sandbox used to build this project (no
internet access there). Test this module with a real key before relying
on it, the same way we tested the HTML prototype's equivalent function.
"""

import json
import os
import time

from models import PrismaItem, JudgeOutput

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
# Free-tier quotas are per model: on a 429, try the next model before giving up.
GEMINI_FALLBACK_MODELS = [m for m in os.environ.get("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

SYSTEM_INSTRUCTION = """You are the GuideLens LLM Judge auditing ONE item of a systematic review manuscript against its PRISMA 2020 requirement.
Rules:
1. Base your verdict strictly on the provided excerpt paragraphs. Do not assume anything not written there.
2. Assign 'judge_verdict' as one of: "Reported", "Partly Reported", "Not Reported", "Check Manually".
   - "Reported" ONLY when every required sub-detail is explicitly present.
   - "Partly Reported" when the topic is mentioned vaguely or partially.
   - "Not Reported" when genuinely absent from the excerpts.
   - "Check Manually" when the excerpts are ambiguous or contradictory.
3. If verdict is "Reported" or "Partly Reported", 'evidence_quote' MUST be an EXACT VERBATIM substring copied character-for-character from the excerpts, including its page number from the "[Page N]" tag it appeared under. For "Not Reported", leave evidence_quote empty.
4. List any 'missing_details' (by required-element name, if given) that are absent.
Return ONLY a JSON object: {"judge_verdict": "...", "evidence_quote": "...", "page_number": N or null, "missing_details": ["..."]}"""


def build_prompt(item: PrismaItem, context: str) -> str:
    return (
        f"PRISMA ITEM {item.id} [{item.section} - {item.topic}]\n"
        f"Requirement: {item.requirement}\n\n"
        f"Required elements to look for: {[e.name for e in item.required_elements]}\n\n"
        f"EXCERPT PARAGRAPHS (each tagged with its real page number):\n{context}"
    )


def _call_gemini(item: PrismaItem, context: str, model: str = None) -> dict:
    import requests  # local import: only needed if this path is actually used

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model or GEMINI_MODEL}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": build_prompt(item, context)}]}],
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "judge_verdict": {"type": "STRING"},
                    "evidence_quote": {"type": "STRING"},
                    "page_number": {"type": "INTEGER"},
                    "missing_details": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["judge_verdict", "evidence_quote", "missing_details"],
            },
        },
    }
    resp = requests.post(url, headers={"x-goog-api-key": GEMINI_API_KEY}, json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    raw = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(raw)


def _call_groq(item: PrismaItem, context: str) -> dict:
    import requests

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_INSTRUCTION},
            {"role": "user", "content": build_prompt(item, context)},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    raw = data["choices"][0]["message"]["content"]
    return json.loads(raw)


def judge_item(item: PrismaItem, context: str, max_retries: int = 6) -> JudgeOutput:
    """Try Gemini first, then Groq, with simple retry/backoff. Raises if
    both providers fail or neither key is configured -- the caller
    (pipeline.py) is expected to catch this and fall back further if it
    wants to (e.g. to the offline heuristic judge from the HTML prototype)."""
    last_error = None

    for attempt in range(max_retries):
        if GEMINI_API_KEY:
            try:
                raw = _call_gemini(item, context)
                return JudgeOutput(item_id=item.id, **raw)
            except Exception as e:  # noqa: BLE001
                last_error = e
                for alt in GEMINI_FALLBACK_MODELS:  # another model has its own free quota
                    try:
                        raw = _call_gemini(item, context, model=alt)
                        return JudgeOutput(item_id=item.id, **raw)
                    except Exception as e2:  # noqa: BLE001
                        last_error = e2
        if GROQ_API_KEY:
            try:
                raw = _call_groq(item, context)
                return JudgeOutput(item_id=item.id, **raw)
            except Exception as e:  # noqa: BLE001
                last_error = e
        # Back off; on a 429 honour the provider's Retry-After (free tiers cap tokens/minute).
        retry_after = 0.0
        resp = getattr(last_error, "response", None)
        if resp is not None and resp.status_code == 429:
            try:
                retry_after = float(resp.headers.get("retry-after", 0))
            except ValueError:
                retry_after = 0.0
            retry_after = retry_after or 8.0
        time.sleep(min(max(1.5 * (attempt + 1), retry_after), 30))

    raise RuntimeError(
        f"LLM Judge failed for item {item.id} after {max_retries} attempts "
        f"(Gemini key set: {bool(GEMINI_API_KEY)}, Groq key set: {bool(GROQ_API_KEY)}). "
        f"Last error: {last_error}"
    )
