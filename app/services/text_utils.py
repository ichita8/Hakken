"""Text helpers for product matching, term detection, and listing normalization."""

import re

STOPWORDS = {
    "a",
    "an",
    "and",
    "the",
    "with",
    "for",
    "of",
    "in",
    "on",
    "to",
    "or",
    "new",
    "used",
    "mint",
    "like",
    "good",
    "fair",
    "excellent",
    "condition",
    "original",
    "authentic",
    "genuine",
    "black",
    "white",
    "blue",
    "red",
    "silver",
    "gray",
    "grey",
    "green",
    "pink",
    "gold",
    "box",
    "boxed",
    "bundle",
    "lot",
    "free",
    "shipping",
    "ship",
    "fast",
    "sale",
    "sealed",
    "open",
    "worn",
    "parts",
    "defective",
}

SUSPICIOUS_TERMS = [
    "replica",
    "reproduction",
    "fake",
    "clone",
    "counterfeit",
    "inspired",
    "unauthorized",
]
POSITIVE_AUTH_TERMS = [
    "authentic",
    "authenticity",
    "receipt",
    "serial",
    "original box",
    "with tags",
    "certificate",
    "certified",
]


def find_terms(text: str, terms: list[str]) -> list[str]:
    lower = (text or "").lower()
    return [term for term in terms if re.search(rf"\b{re.escape(term)}\b", lower)]


def title_tokens(title: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9]+", " ", (title or "").lower())
    tokens = [token for token in cleaned.split() if token and token not in STOPWORDS]
    return sorted(set(tokens))


def product_key(title: str) -> str:
    return "-".join(title_tokens(title))[:220]


def keyword_match(title: str, query: str) -> bool:
    if not query:
        return True
    wanted = [t for t in re.sub(r"[^a-z0-9]+", " ", query.lower()).split() if t]
    have = set(re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).split())
    return all(token in have for token in wanted)
