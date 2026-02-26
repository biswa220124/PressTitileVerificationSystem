from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Tuple

import faiss
import numpy as np
from metaphone import doublemetaphone
from rapidfuzz import fuzz
from sentence_transformers import SentenceTransformer

STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "for",
    "to",
    "in",
    "on",
    "at",
    "india",
    "news",
}

NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")
# Matches dot-separated single letters like T.I.M.E.S or H.I.N.D.U
DOT_ACRONYM_RE = re.compile(r'\b([A-Za-z]\.){2,}[A-Za-z]?\b')


@dataclass(frozen=True)
class TitleRecord:
    id: int
    title: str
    normalized_title: str
    tokens: List[str]


@dataclass(frozen=True)
class SimilarityScores:
    semantic_similarity: float
    string_similarity: float
    phonetic_similarity: float
    prefix_suffix_similarity: float
    final_score: float


@dataclass(frozen=True)
class SimilarTitle:
    title: str
    scores: SimilarityScores
    cross_language_flag: bool = False


def basic_tokenize(title: str) -> List[str]:
    # Collapse dot-separated acronyms first: T.I.M.E.S → TIMES
    collapsed = DOT_ACRONYM_RE.sub(lambda m: m.group(0).replace('.', ''), title)
    cleaned = NON_ALNUM_RE.sub(" ", collapsed.lower())
    return [token for token in cleaned.split() if token]


def normalize_title(title: str) -> Tuple[str, List[str]]:
    tokens = basic_tokenize(title)
    filtered = [token for token in tokens if token not in STOPWORDS]
    return " ".join(filtered), filtered


def jaccard_similarity(tokens_a: Iterable[str], tokens_b: Iterable[str]) -> float:
    set_a = set(tokens_a)
    set_b = set(tokens_b)
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def prefix_suffix_similarity(tokens_a: List[str], tokens_b: List[str]) -> float:
    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0
    max_len = max(len(tokens_a), len(tokens_b))

    prefix_len = 0
    for left, right in zip(tokens_a, tokens_b):
        if left == right:
            prefix_len += 1
        else:
            break

    suffix_len = 0
    for left, right in zip(reversed(tokens_a), reversed(tokens_b)):
        if left == right:
            suffix_len += 1
        else:
            break

    return (prefix_len + suffix_len) / (2 * max_len)


def phonetic_code(tokens: Iterable[str]) -> str:
    codes: List[str] = []
    for token in tokens:
        primary, secondary = doublemetaphone(token)
        code = primary or secondary
        if code:
            codes.append(code)
    return " ".join(codes)


def phonetic_similarity(tokens_a: Iterable[str], tokens_b: Iterable[str]) -> float:
    code_a = phonetic_code(tokens_a)
    code_b = phonetic_code(tokens_b)
    if not code_a and not code_b:
        return 1.0
    if not code_a or not code_b:
        return 0.0
    return fuzz.ratio(code_a, code_b) / 100.0


def string_similarity(
    normalized_a: str,
    normalized_b: str,
    tokens_a: Iterable[str],
    tokens_b: Iterable[str],
) -> float:
    if not normalized_a and not normalized_b:
        return 1.0
    if not normalized_a or not normalized_b:
        return 0.0
    levenshtein = fuzz.ratio(normalized_a, normalized_b) / 100.0
    jaccard = jaccard_similarity(tokens_a, tokens_b)
    return 0.6 * levenshtein + 0.4 * jaccard


def ensure_float32(matrix: np.ndarray) -> np.ndarray:
    if matrix.dtype != np.float32:
        return matrix.astype(np.float32)
    return matrix


class SimilarityEngine:
    def __init__(
        self,
        title_records: List[TitleRecord],
        cache_dir: Path,
        model_name: str = "paraphrase-multilingual-MiniLM-L12-v2",
        batch_size: int = 64,
    ) -> None:
        self.title_records = title_records
        self.cache_dir = cache_dir
        self.model_name = model_name
        self.batch_size = batch_size
        self.model = SentenceTransformer(self.model_name)
        self.embeddings: np.ndarray | None = None
        self.index: faiss.Index | None = None
        self._load_or_build_index()

    @property
    def title_set(self) -> set[str]:
        return {record.normalized_title for record in self.title_records}

    def _cache_paths(self) -> Tuple[Path, Path, Path]:
        return (
            self.cache_dir / "embeddings.npy",
            self.cache_dir / "faiss.index",
            self.cache_dir / "index_meta.json",
        )

    def _load_or_build_index(self) -> None:
        embeddings_path, index_path, meta_path = self._cache_paths()
        embeddings_path.parent.mkdir(parents=True, exist_ok=True)

        if embeddings_path.exists() and index_path.exists() and meta_path.exists():
            try:
                with meta_path.open("r", encoding="utf-8") as handle:
                    meta = json.load(handle)
                if (
                    meta.get("count") == len(self.title_records)
                    and meta.get("model_name") == self.model_name
                ):
                    self.embeddings = np.load(embeddings_path)
                    self.index = faiss.read_index(str(index_path))
                    return
            except Exception:
                pass

        self._build_index(embeddings_path, index_path, meta_path)

    def _build_index(self, embeddings_path: Path, index_path: Path, meta_path: Path) -> None:
        corpus = [record.normalized_title for record in self.title_records]
        if not corpus:
            self.embeddings = np.zeros((0, 384), dtype=np.float32)
            self.index = faiss.IndexFlatIP(384)
            return

        embeddings = self.model.encode(
            corpus,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        embeddings = ensure_float32(np.array(embeddings))
        index = faiss.IndexFlatIP(embeddings.shape[1])
        index.add(embeddings)

        np.save(embeddings_path, embeddings)
        faiss.write_index(index, str(index_path))
        meta = {"count": len(self.title_records), "model_name": self.model_name}
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

        self.embeddings = embeddings
        self.index = index

    def query(self, normalized_title: str, tokens: List[str], top_k: int = 5) -> List[SimilarTitle]:
        if not self.index or not self.title_records:
            return []

        embedding = self.model.encode(
            [normalized_title],
            batch_size=1,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        embedding = ensure_float32(np.array(embedding))
        scores, indices = self.index.search(embedding, top_k)

        results: List[SimilarTitle] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self.title_records):
                continue
            record = self.title_records[idx]
            semantic_similarity = float(score)
            string_sim = string_similarity(
                normalized_title,
                record.normalized_title,
                tokens,
                record.tokens,
            )
            phonetic_sim = phonetic_similarity(tokens, record.tokens)
            prefix_suffix_sim = prefix_suffix_similarity(tokens, record.tokens)
            final_score = (
                0.4 * semantic_similarity
                + 0.3 * string_sim
                + 0.2 * phonetic_sim
                + 0.1 * prefix_suffix_sim
            )
            # Cross-language flag: high semantic but low string AND low phonetic similarity
            # Very tight thresholds to avoid false positives
            token_ratio = len(tokens) / max(len(record.tokens), 1)
            is_cross_lang = (
                semantic_similarity >= 0.80
                and string_sim < 0.2
                and phonetic_sim < 0.4
                and final_score >= 0.5
                and 0.5 <= token_ratio <= 2.0  # similar length titles
            )
            results.append(
                SimilarTitle(
                    title=record.title,
                    scores=SimilarityScores(
                        semantic_similarity=semantic_similarity,
                        string_similarity=string_sim,
                        phonetic_similarity=phonetic_sim,
                        prefix_suffix_similarity=prefix_suffix_sim,
                        final_score=final_score,
                    ),
                    cross_language_flag=is_cross_lang,
                )
            )
        return results
