from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, List, Tuple

DISALLOWED_WORDS = {
    # Law enforcement
    "police",
    "cop",
    "cops",
    "detective",
    "constable",
    "inspector",
    "sheriff",
    # Military & paramilitary
    "army",
    "navy",
    "airforce",
    "military",
    "paramilitary",
    "commando",
    "soldier",
    "defence",
    "defense",
    "bsf",
    "crpf",
    "cisf",
    "itbp",
    "ssb",
    "nsg",
    # Intelligence & investigation agencies
    "cbi",
    "cid",
    "nia",
    "raw",
    "ib",
    "interpol",
    "enforcement",
    # Crime & violence
    "crime",
    "criminal",
    "murder",
    "terrorism",
    "terrorist",
    "smuggling",
    "trafficking",
    "extortion",
    "kidnapping",
    "robbery",
    "scam",
    "fraud",
    "mafia",
    "gangster",
    "underworld",
    "narcotic",
    "narcotics",
    "drug",
    "drugs",
    # Corruption & misconduct
    "corruption",
    "corrupt",
    "bribery",
    "bribe",
    # Judiciary & legal
    "court",
    "tribunal",
    "judiciary",
    # Government institutions
    "parliament",
    "ministry",
    "secretariat",
    "gazette",
}

PERIODICITY_WORDS = {
    # English
    "daily",
    "weekly",
    "monthly",
    "morning",
    "evening",
    # Hindi (transliterated)
    "dainik",
    "pratidin",
    "sandhya",
    "subah",
    "saptahik",
    "masik",
    "pratah",
    "sham",
    "dopahar",
    # Odia (transliterated)
    "sakala",
    # Bengali (transliterated)
    "protidin",
    "shondhya",
    "shokal",
    "saptahik",
    # Common newspaper / periodical terms (Indian languages)
    "samachar",
    "khabar",
    "sandesh",
    "barta",
    "varta",
    "patrika",
    "samachar",
    "jagran",
    "jagaran",
    "rashtra",
    "desh",
    "lok",
    "jan",
    "jansatta",
    "prabhat",
    "navbharat",
    "hindustan",
}

# Adjust these lists to align with policy constraints.
DISALLOWED_PREFIXES = {
    "official",
    "government",
    "state",
    "central",
}

DISALLOWED_SUFFIXES = {
    "official",
    "edition",
}

# ---------------------------------------------------------------------------
# Conceptual theme clusters: each key is a canonical theme, values are
# synonym sets (English + transliterated Indian languages).
# ---------------------------------------------------------------------------
THEME_CLUSTERS: dict[str, set[str]] = {
    "daily": {
        "daily", "everyday",
        "dainik", "pratidin", "protidin", "pratidina",
        "dinapatrika", "dinlipi",
    },
    "weekly": {
        "weekly",
        "saptahik", "saptaahik", "hafta", "haftawar",
    },
    "morning": {
        "morning", "sunrise", "dawn", "daybreak", "daylight",
        "subah", "pratah", "prabhat", "prabhaat", "uday", "udaya",
        "arun", "aruna", "bhor", "sakala", "shokal", "savera",
        "pratar", "ushodaya",
    },
    "evening": {
        "evening", "dusk", "twilight", "sunset", "nightfall",
        "sandhya", "shaam", "sham", "godhuli", "pradosh",
        "shondhya", "sayam", "sayahna",
    },
    "night": {
        "night", "midnight", "nightly",
        "raat", "raatri", "ratri", "nisha", "rajani",
    },
    "chronicle": {
        "herald", "chronicle", "dispatch", "times", "tribune",
        "gazette", "post", "express", "bulletin", "sentinel",
        "observer", "mirror", "journal", "messenger", "courier",
        "register", "recorder", "review", "reporter",
        "samay", "sandarbh", "vaarta", "varta", "patrika",
        "samachar", "khabar", "sandesh", "barta",
    },
    "national": {
        "national", "nation",
        "rashtra", "rashtriya", "desh", "deshiya",
        "bharat", "bharatiya", "qaumi", "mulk",
    },
    "people": {
        "people", "peoples", "public",
        "jana", "jan", "lok", "janta", "praja", "awam",
    },
}

# Reverse lookup: token → set of theme keys it belongs to
_TOKEN_TO_THEMES: dict[str, set[str]] = {}
for _theme, _words in THEME_CLUSTERS.items():
    for _word in _words:
        _TOKEN_TO_THEMES.setdefault(_word, set()).add(_theme)


@dataclass(frozen=True)
class RuleResult:
    violations: List[str]
    hard_violations: List[str]


def _has_disallowed_words(tokens: Iterable[str]) -> bool:
    return any(token in DISALLOWED_WORDS for token in tokens)


def _has_disallowed_prefix(tokens: List[str]) -> bool:
    return bool(tokens) and tokens[0] in DISALLOWED_PREFIXES


def _has_disallowed_suffix(tokens: List[str]) -> bool:
    return bool(tokens) and tokens[-1] in DISALLOWED_SUFFIXES


def _get_themes(tokens: Iterable[str]) -> set[str]:
    """Return the set of canonical theme keys present in *tokens*."""
    themes: set[str] = set()
    for token in tokens:
        if token in _TOKEN_TO_THEMES:
            themes.update(_TOKEN_TO_THEMES[token])
    return themes


def _periodicity_manipulation(
    raw_tokens: List[str],
    normalize_fn: Callable[[str], Tuple[str, List[str]]],
    title_set: set[str],
    stripped_bases: set[str] | None = None,
) -> bool:
    """Detect periodicity manipulation in both directions.

    1. Strip periodicity words from the *new* title and check if the
       remainder matches an existing title.
    2. Compare stripped base against pre-computed stripped bases of
       existing titles (O(1) lookup instead of O(n) loop).
    """
    has_periodicity = any(token in PERIODICITY_WORDS for token in raw_tokens)
    if not has_periodicity:
        return False

    # Forward check: strip periodicity → match existing title
    stripped_tokens = [t for t in raw_tokens if t not in PERIODICITY_WORDS]
    stripped_title = " ".join(stripped_tokens)
    normalized_stripped, _ = normalize_fn(stripped_title)
    if normalized_stripped and normalized_stripped in title_set:
        return True

    # Reverse check: compare stripped bases using pre-computed set (O(1))
    if normalized_stripped and stripped_bases and normalized_stripped in stripped_bases:
        return True

    return False


def _conceptual_theme_overlap(
    raw_tokens: List[str],
    title_set: set[str],
    theme_index: dict | None = None,
) -> str | None:
    """Detect if *raw_tokens* convey the same conceptual theme as an existing
    title even when the words are completely different.

    Uses pre-computed theme_index for O(1) lookup when available.
    Returns a human-readable description of the overlap, or ``None``.
    """
    new_themes = _get_themes(raw_tokens)
    if len(new_themes) < 2:
        return None

    new_key = frozenset(new_themes)

    # Use pre-computed index if available
    if theme_index:
        for existing_key, existing_title in theme_index.items():
            overlap = new_key & existing_key
            if len(overlap) >= 2:
                return (
                    f"Shares conceptual theme with '{existing_title}' "
                    f"(themes: {', '.join(sorted(overlap))})"
                )
        return None

    # Fallback: scan all titles
    for existing_title in title_set:
        existing_tokens = existing_title.split()
        existing_themes = _get_themes(existing_tokens)
        if len(existing_themes) < 2:
            continue
        overlap = new_themes & existing_themes
        if len(overlap) >= 2:
            return (
                f"Shares conceptual theme with '{existing_title}' "
                f"(themes: {', '.join(sorted(overlap))})"
            )

    return None


def _combination_of_titles(tokens: List[str], title_set: set[str]) -> bool:
    if len(tokens) < 2:
        return False
    for idx in range(1, len(tokens)):
        left = " ".join(tokens[:idx])
        right = " ".join(tokens[idx:])
        if left in title_set and right in title_set:
            return True
    return False


def build_precomputed_data(title_set: set[str]) -> dict:
    """Pre-compute stripped bases and theme index for O(1) lookups."""
    stripped_bases: set[str] = set()
    theme_index: dict[frozenset[str], str] = {}

    for existing in title_set:
        existing_tokens = existing.split()
        # Stripped bases for periodicity check
        existing_stripped = [t for t in existing_tokens if t not in PERIODICITY_WORDS]
        if existing_stripped != existing_tokens:
            stripped_bases.add(" ".join(existing_stripped))
        # Theme index for conceptual overlap
        themes = _get_themes(existing_tokens)
        if len(themes) >= 2:
            key = frozenset(themes)
            if key not in theme_index:
                theme_index[key] = existing

    return {"stripped_bases": stripped_bases, "theme_index": theme_index}


def evaluate_rules(
    raw_title: str,
    raw_tokens: List[str],
    normalized_title: str,
    normalized_tokens: List[str],
    title_set: set[str],
    normalize_fn: Callable[[str], Tuple[str, List[str]]],
    precomputed: dict | None = None,
) -> RuleResult:
    violations: List[str] = []
    hard: List[str] = []

    if _has_disallowed_words(raw_tokens):
        violations.append("Disallowed word detected")
        hard.append("Disallowed word detected")

    if _has_disallowed_prefix(raw_tokens):
        violations.append("Disallowed prefix detected")
        hard.append("Disallowed prefix detected")

    if _has_disallowed_suffix(raw_tokens):
        violations.append("Disallowed suffix detected")
        hard.append("Disallowed suffix detected")

    stripped_bases = precomputed.get("stripped_bases") if precomputed else None
    if _periodicity_manipulation(raw_tokens, normalize_fn, title_set, stripped_bases):
        violations.append("Periodicity manipulation detected")
        hard.append("Periodicity manipulation detected")

    if _combination_of_titles(normalized_tokens, title_set):
        violations.append("Combination of existing titles detected")
        hard.append("Combination of existing titles detected")

    theme_index = precomputed.get("theme_index") if precomputed else None
    theme_msg = _conceptual_theme_overlap(raw_tokens, title_set, theme_index)
    if theme_msg:
        violations.append(theme_msg)
        hard.append(theme_msg)

    if not normalized_title:
        violations.append("Title is empty after normalization")
        hard.append("Title is empty after normalization")

    return RuleResult(violations=violations, hard_violations=hard)
