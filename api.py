from __future__ import annotations

from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from database import SessionLocal, bootstrap_sample_data, delete_title, init_db, load_titles, upsert_titles
from rule_engine import evaluate_rules, build_precomputed_data
from similarity_engine import TitleRecord, basic_tokenize, normalize_title, SimilarityEngine

SIMILARITY_REJECT_THRESHOLD = 0.85
SIMILARITY_MIN_THRESHOLD = 0.50
SEMANTIC_THRESHOLD = 0.85
STRING_THRESHOLD = 0.85
PHONETIC_THRESHOLD = 0.85
HYBRID_THRESHOLD = 0.85
TOP_K_WEIGHTS = [0.6, 0.3, 0.1]

DATA_DIR = Path("data")
SAMPLE_TITLES = DATA_DIR / "sample_titles.csv"
FRONTEND_DIR = Path("frontend")

app = FastAPI(title="Title Similarity & Compliance Validation API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount frontend static files — must be AFTER all API routes are defined
# We'll do the actual mount at the bottom of the file


class TitleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class SimilarTitleResponse(BaseModel):
    title: str
    semantic_similarity: float
    string_similarity: float
    phonetic_similarity: float
    prefix_suffix_similarity: float
    final_score: float
    cross_language_flag: bool = False


class TitleResponse(BaseModel):
    status: str
    probability: int
    similar_titles: List[SimilarTitleResponse]
    violations: List[str]
    explanation: dict
    cross_language_flag: bool = False
    summary: dict = {}


@app.on_event("startup")
def startup() -> None:
    init_db()
    session = SessionLocal()
    try:
        bootstrap_sample_data(session, SAMPLE_TITLES, normalize_title)
        titles = load_titles(session)
        records: List[TitleRecord] = []
        for row in titles:
            tokens = row.normalized_title.split()
            records.append(
                TitleRecord(
                    id=row.id,
                    title=row.title,
                    normalized_title=row.normalized_title,
                    tokens=tokens,
                )
            )
        app.state.similarity_engine = SimilarityEngine(records, cache_dir=DATA_DIR)
        app.state.precomputed = build_precomputed_data(app.state.similarity_engine.title_set)
    finally:
        session.close()


@app.post("/verify-title", response_model=TitleResponse)
def verify_title(payload: TitleRequest) -> TitleResponse:
    raw_title = payload.title.strip()
    if not raw_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty")

    normalized_title, normalized_tokens = normalize_title(raw_title)
    raw_tokens = basic_tokenize(raw_title)

    engine: SimilarityEngine = app.state.similarity_engine

    similar_titles = engine.query(normalized_title, normalized_tokens, top_k=5)

    # Filter out low-quality results that FAISS returns as noise
    similar_titles = [
        item for item in similar_titles
        if item.scores.final_score >= SIMILARITY_MIN_THRESHOLD
    ]

    # Quality gate: only keep results where at least one non-semantic
    # metric corroborates the similarity.  Pure semantic-only matches
    # are embedding noise (especially for short/unique titles).
    # A result passes the gate if ANY of these hold:
    #   - string_similarity  >= 0.30  (words/characters overlap)
    #   - phonetic_similarity >= 0.70  (sounds alike)
    #   - prefix_suffix_similarity >= 0.25  (shared prefix/suffix tokens)
    #   - final_score >= SIMILARITY_REJECT_THRESHOLD  (overwhelming combined)
    similar_titles = [
        item for item in similar_titles
        if (
            item.scores.string_similarity >= 0.30
            or item.scores.phonetic_similarity >= 0.70
            or item.scores.prefix_suffix_similarity >= 0.25
            or item.scores.final_score >= SIMILARITY_REJECT_THRESHOLD
        )
    ]

    max_score = max((item.scores.final_score for item in similar_titles), default=0.0)

    # Simple intuitive probability: 100% similarity → 0% probability
    probability_before_rules = max(0, min(100, round(100 * (1 - max_score))))

    rule_result = evaluate_rules(
        raw_title=raw_title,
        raw_tokens=raw_tokens,
        normalized_title=normalized_title,
        normalized_tokens=normalized_tokens,
        title_set=engine.title_set,
        normalize_fn=normalize_title,
        precomputed=getattr(app.state, 'precomputed', None),
    )

    violations = list(rule_result.violations)
    similarity_flags: List[str] = []
    any_cross_language = any(item.cross_language_flag for item in similar_titles)

    # -------------------------------------------------------------------
    # Similarity flags: individual metrics (semantic, string, phonetic)
    # can fire as informational, but they only cause REJECTION when
    # corroborated by a meaningful combined final_score (>= 0.65).
    # This prevents false rejections for short/unique titles where the
    # embedding model produces high cosine noise.
    # -------------------------------------------------------------------
    CORROBORATION_THRESHOLD = 0.65  # final_score must reach this for flags to reject

    if similar_titles:
        top = similar_titles[0]
        if top.scores.semantic_similarity >= SEMANTIC_THRESHOLD:
            similarity_flags.append("High semantic similarity")
        if top.scores.string_similarity >= STRING_THRESHOLD:
            similarity_flags.append("High string similarity")
        if top.scores.phonetic_similarity >= PHONETIC_THRESHOLD:
            similarity_flags.append("High phonetic similarity")
        if top.scores.final_score >= HYBRID_THRESHOLD:
            similarity_flags.append("High hybrid similarity")

    # Only add similarity flags to violations if the final_score is high
    # enough to corroborate the concern.  If the final_score is low, the
    # flags are unreliable (model noise) and should NOT cause rejection.
    if max_score >= CORROBORATION_THRESHOLD:
        violations.extend(similarity_flags)
    # If not corroborated, similarity_flags are still available in the
    # explanation but won't trigger rejection.

    if any_cross_language:
        violations.append("Cross-language similarity detected")
    if violations:
        violations = list(dict.fromkeys(violations))

    probability = probability_before_rules
    if rule_result.hard_violations:
        probability = 0

    status = "Accepted"
    if violations or max_score >= SIMILARITY_REJECT_THRESHOLD:
        status = "Rejected"

    response_similar_titles = [
        SimilarTitleResponse(
            title=item.title,
            semantic_similarity=round(item.scores.semantic_similarity, 4),
            string_similarity=round(item.scores.string_similarity, 4),
            phonetic_similarity=round(item.scores.phonetic_similarity, 4),
            prefix_suffix_similarity=round(item.scores.prefix_suffix_similarity, 4),
            final_score=round(item.scores.final_score, 4),
            cross_language_flag=item.cross_language_flag,
        )
        for item in similar_titles
    ]

    top_match = None
    if similar_titles:
        top_item = similar_titles[0]
        top_match = {
            "title": top_item.title,
            "semantic_similarity": round(top_item.scores.semantic_similarity, 4),
            "string_similarity": round(top_item.scores.string_similarity, 4),
            "phonetic_similarity": round(top_item.scores.phonetic_similarity, 4),
            "prefix_suffix_similarity": round(top_item.scores.prefix_suffix_similarity, 4),
            "final_score": round(top_item.scores.final_score, 4),
        }

    explanation = {
        "normalized_title": normalized_title,
        "max_similarity_score": round(max_score, 4),
        "probability_before_rules": probability_before_rules,
        "probability_after_rules": probability,
        "rules_triggered": violations,
        "hard_violations": rule_result.hard_violations,
        "top_match": top_match,
    }

    summary = _generate_layman_summary(
        raw_title=raw_title,
        status=status,
        probability=probability,
        similar_titles=similar_titles,
        violations=violations,
        rule_result=rule_result,
        max_score=max_score,
        any_cross_language=any_cross_language,
    )

    return TitleResponse(
        status=status,
        probability=probability,
        similar_titles=response_similar_titles,
        violations=violations,
        explanation=explanation,
        cross_language_flag=any_cross_language,
        summary=summary,
    )

def _generate_layman_summary(
    raw_title: str,
    status: str,
    probability: int,
    similar_titles,
    violations: List[str],
    rule_result,
    max_score: float,
    any_cross_language: bool,
) -> dict:
    """Generate a human-readable summary for non-technical users."""
    raw_tokens = basic_tokenize(raw_title)
    title_words = [t for t in raw_tokens if len(t) > 2]

    # --- Status Label --- must directly match the actual status
    if status == "Accepted":
        status_label = "Accepted — Title Appears Unique"
    else:
        status_label = "Rejected"

    # --- Reasons ---
    reasons: List[str] = []

    # Hard violations in plain language
    for hv in rule_result.hard_violations:
        if "disallowed" in hv.lower():
            reasons.append(f"Contains a restricted word")
        elif "periodicity" in hv.lower():
            reasons.append("Too similar to an existing title with a different frequency word (e.g., Daily/Weekly)")
        elif "combination" in hv.lower():
            reasons.append("Appears to combine parts of existing titles")
        elif "conceptual" in hv.lower() or "theme" in hv.lower():
            reasons.append("Shares a similar theme/concept with an existing title")
        else:
            reasons.append(hv)

    # Top similar title
    if similar_titles:
        top = similar_titles[0]
        top_pct = round(top.scores.final_score * 100)
        if top_pct >= 80:
            reasons.append(f'Very high similarity with "{top.title}" ({top_pct}% match)')
        elif top_pct >= 60:
            reasons.append(f'Moderate-to-high similarity with "{top.title}" ({top_pct}% match)')
        elif top_pct >= 40:
            reasons.append(f'Moderate similarity with "{top.title}" ({top_pct}% match)')

        # Check for shared common words
        top_tokens = set(top.title.lower().split())
        shared = [w for w in title_words if w.lower() in top_tokens and len(w) > 3]
        if shared:
            common_words = ", ".join(f'"{w}"' for w in shared[:3])
            reasons.append(f"Uses common term {common_words}")

    # Cross-language note
    if any_cross_language:
        reasons.append("The title may be a translation of an existing title")

    # Unique words (positive signal)
    if similar_titles:
        all_match_tokens = set()
        for st in similar_titles[:3]:
            all_match_tokens.update(st.title.lower().split())
        unique_words = [w for w in title_words if w.lower() not in all_match_tokens and len(w) > 3]
        if unique_words and probability >= 30:
            words_str = ", ".join(f'"{w}"' for w in unique_words[:3])
            reasons.append(f"Contains unique word(s) {words_str}")

    # No close matches
    if not similar_titles or max_score < 0.3:
        reasons.append("No significantly similar titles found in the database")

    # --- Similarity Score ---
    similarity_pct = round(max_score * 100)

    return {
        "title": raw_title,
        "status_label": status_label,
        "reasons": reasons,
        "similarity_score": similarity_pct,
        "verification_probability": probability,
    }


def _rebuild_engine() -> None:
    """Reload titles from DB and rebuild the similarity engine."""
    session = SessionLocal()
    try:
        titles = load_titles(session)
        records: List[TitleRecord] = []
        for row in titles:
            tokens = row.normalized_title.split()
            records.append(
                TitleRecord(
                    id=row.id,
                    title=row.title,
                    normalized_title=row.normalized_title,
                    tokens=tokens,
                )
            )
        app.state.similarity_engine = SimilarityEngine(records, cache_dir=DATA_DIR)
        app.state.precomputed = build_precomputed_data(app.state.similarity_engine.title_set)
    finally:
        session.close()


class TitleDeleteRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


@app.post("/confirm-title")
def confirm_title(payload: TitleRequest):
    raw_title = payload.title.strip()
    if not raw_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty")
    session = SessionLocal()
    try:
        inserted = upsert_titles(session, [raw_title], normalize_title)
    finally:
        session.close()
    if inserted == 0:
        return {"status": "already_exists", "message": "Title already registered."}
    _rebuild_engine()
    return {"status": "confirmed", "message": f"'{raw_title}' registered successfully."}


@app.delete("/remove-title")
def remove_title(payload: TitleDeleteRequest):
    raw_title = payload.title.strip()
    if not raw_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty")
    session = SessionLocal()
    try:
        removed = delete_title(session, raw_title)
    finally:
        session.close()
    if not removed:
        raise HTTPException(status_code=404, detail="Title not found.")
    _rebuild_engine()
    return {"status": "removed", "message": f"'{raw_title}' removed successfully."}


@app.get("/titles")
def list_titles(q: str = "", limit: int = 100, offset: int = 0):
    session = SessionLocal()
    try:
        from database import Title
        query = session.query(Title)
        if q:
            query = query.filter(Title.title.ilike(f"%{q}%"))
        total = query.count()
        titles = query.order_by(Title.title).offset(offset).limit(limit).all()
        return {
            "total": total,
            "titles": [{"id": t.id, "title": t.title, "normalized_title": t.normalized_title} for t in titles],
        }
    finally:
        session.close()


# ---- Mount frontend AFTER all API routes ----
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
