"""
STEP 3: Local embeddings & section-aware retrieval.

For each PRISMA item, find the 3-5 paragraphs most likely to contain the
answer -- instead of sending the LLM Judge the entire paper (slow,
expensive, and dilutes its attention). Uses sentence-transformers'
all-MiniLM-L6-v2, a small (~80MB) model that runs on CPU, so this needs no
GPU and no paid API. Paragraphs already tagged (step 1) with the item's
own target_sections are boosted, since a Methods-only item shouldn't
retrieve its best match from the Abstract's dense summary sentence.

NOTE: requires `sentence-transformers` installed (first run downloads the
model, so it needs internet once). This file's syntax has been checked,
but embedding generation has not been run in the sandbox used to build
this project (no internet there to download the model). Test this module
first on his machine before relying on it.
"""

import re
from typing import List, Tuple

import numpy as np
from sentence_transformers import SentenceTransformer

from models import PrismaItem, Paragraph

LEXICAL_WEIGHT = 0.10
_MODEL_NAME = "all-MiniLM-L6-v2"
_model = None  # lazy-loaded singleton, so the model loads once per process


def get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(_MODEL_NAME)
    return _model


def embed_paragraphs(paragraphs: List[Paragraph]) -> np.ndarray:
    model = get_model()
    texts = [p.text for p in paragraphs]
    return model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)


def cosine_sim(query_vec: np.ndarray, doc_vecs: np.ndarray) -> np.ndarray:
    # Both sides are already L2-normalised, so dot product == cosine similarity.
    return doc_vecs @ query_vec


def retrieve_top_k(
    item: PrismaItem,
    paragraphs: List[Paragraph],
    paragraph_embeddings: np.ndarray,
    k: int = 6,
    n_section: int = 3,
) -> List[Tuple[Paragraph, float]]:
    """Two-pool retrieval. Pool A: the best `n_section` paragraphs inside the
    item's own target sections (needed for structural items like Abstract or
    Rationale, whose requirement text is about location, not content, so
    similarity alone ranks them far down). Pool B: the best paragraphs
    across the whole paper to fill the rest of `k`. References are ignored."""
    model = get_model()
    query_vec = model.encode(item.requirement, convert_to_numpy=True, normalize_embeddings=True)
    scores = cosine_sim(query_vec, paragraph_embeddings)

    # Lexical boost: reuse the item's required_elements regexes (the same ones the
    # verifier checks) so paragraphs containing concrete cues (database names,
    # "search terms", ...) rank above merely topical ones.
    groups = [g.get("patterns", []) for g in item.required_elements if isinstance(g, dict)]
    if groups:
        for i, p in enumerate(paragraphs):
            low = p.text.lower()
            matched = sum(any(re.search(pt, low) for pt in pats) for pats in groups)
            scores[i] += LEXICAL_WEIGHT * matched / len(groups)

    usable = [i for i, p in enumerate(paragraphs) if p.section != "References"]
    ranked = sorted(usable, key=lambda i: -scores[i])

    chosen = [i for i in ranked if paragraphs[i].section in item.target_sections][:n_section]
    for i in ranked:
        if len(chosen) >= k:
            break
        if i not in chosen:
            chosen.append(i)
    chosen.sort(key=lambda i: -scores[i])
    return [(paragraphs[i], float(scores[i])) for i in chosen]


def build_context_for_item(item: PrismaItem, paragraphs: List[Paragraph],
                            paragraph_embeddings: np.ndarray, k: int = 5) -> str:
    """Convenience wrapper: retrieve top-k paragraphs and join them into
    one context string for step 4's LLM Judge prompt, each tagged with its
    real page number so the Judge can report it."""
    top = retrieve_top_k(item, paragraphs, paragraph_embeddings, k=k)
    return "\n\n".join(f"[Page {p.page}] {p.text}" for p, _score in top)
