"""In-memory BM25 retrieval for FAQ fragments and normalized vehicle attributes."""
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = json.loads((ROOT / "data/knowledge_base.json").read_text(encoding="utf-8"))
RATES = KB["rates"]
DOCUMENTS = {item["id"]: item for item in KB["documents"]}


def normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-zа-я0-9³¥₩]+", text.lower().replace("ё", "е")))


def _phrase(words: list[str], key: str, exact: bool = False) -> str:
    """Return actual query terms for display. Only FAQ and facet keys use stems."""
    parts = key.split()
    for i in range(len(words) - len(parts) + 1):
        if all(words[i + j] == part if exact else words[i + j].startswith(part)
               for j, part in enumerate(parts)):
            return " ".join(words[i:i + len(parts)])
    return ""


def _facets(words: list[str]) -> dict:
    hits = {}
    for field, variants in KB["facets"].items():
        for value, aliases in variants.items():
            for alias in aliases:
                term = _phrase(words, alias)
                if term:
                    hits.setdefault(field, {})[value] = term
                    break
    return hits


def _index_terms(doc: dict) -> list[str]:
    if "car" in doc:
        # Count each attribute once, regardless of how many aliases it has.
        attrs = {**doc, "country": doc["car"]["country"], "make": doc["title"].split()[0]}
        return ["model:" + doc["id"], *(f"{field}:{attrs[field]}" for field in KB["facets"])]
    # Include curated phrases and match Russian word forms to the same prefix.
    words = normalize(doc["title"] + " " + doc["text"]).split()
    return [*doc["keys"], *(next((k for k in doc["keys"] if w.startswith(k)), w) for w in words)]


class BM25:
    """Okapi BM25 with positive IDF. Keep parameters in sync with web/demo.js."""

    def __init__(self, documents: list[list[str]]):
        self.tf = [Counter(tokens) for tokens in documents]
        self.df = Counter(term for counts in self.tf for term in counts)
        self.length = [len(tokens) for tokens in documents]
        self.average = sum(self.length) / len(documents)

    def score(self, index: int, term: str) -> float:
        k1, b = 1.2, 0.75
        frequency = self.tf[index][term]
        if not frequency:
            return 0.0
        count = self.df[term]
        idf = math.log1p((len(self.tf) - count + 0.5) / (count + 0.5))
        norm = 1 - b + b * self.length[index] / self.average
        return idf * frequency * (k1 + 1) / (frequency + k1 * norm)


INDEX = BM25([_index_terms(doc) for doc in DOCUMENTS.values()])


def retrieve(question: str, previous: str = "") -> list[dict]:
    """Boost model names and filter vehicle matches by the requested features."""
    query = normalize(question)
    words = query.split()
    facets = _facets(words)
    docs = list(DOCUMENTS.values())
    matches = [
        {key: term for key in doc["keys"] if (term := _phrase(words, key, exact="car" in doc))}
        for doc in docs
    ]
    named = any("car" in doc and terms for doc, terms in zip(docs, matches))
    # Fall back to the full FAQ text for uncommon words outside the curated vocabulary.
    fallback = not any(matches) and not facets
    hits = []
    for i, (doc, keys) in enumerate(zip(docs, matches)):
        if "car" in doc:
            matched = {field + ":" + value: term for field, values in facets.items()
                       for value, term in values.items() if field + ":" + value in INDEX.tf[i]}
            if named:
                if not keys:
                    continue
            elif not (facets.keys() - {"country"}) or len(matched) != len(facets):
                continue
            name = max(keys.values(), key=len, default="")
            weight = 3 * INDEX.score(i, "model:" + doc["id"]) if name else 0
            weight += 2.5 * sum(INDEX.score(i, tag) for tag in matched)
            terms = ([name] if name else []) + [t for t in matched.values() if t not in name]
        else:
            if fallback:
                keys = {w: w for w in words if len(w) >= 5 and w in INDEX.tf[i]}
            if not keys:
                continue
            terms = list(keys.values())
            weight = sum(INDEX.score(i, key) * len(key.split()) for key in keys)
        hits.append({**{k: v for k, v in doc.items() if k != "keys"},
                     "score": math.floor(100 * weight / (weight + 2)),
                     "matched_terms": list(dict.fromkeys(terms))})

    if previous and not named and not any("car" in h for h in hits):
        if not hits and re.match(r"^(а |и |если |для |тогда |он|эт|в |с |\d)", query):
            return retrieve(previous)
        if any(h["id"] == "cost" for h in hits):
            hits.extend(h for h in retrieve(previous) if "car" in h)
    return sorted(hits, key=lambda hit: -hit["score"])[:4]
