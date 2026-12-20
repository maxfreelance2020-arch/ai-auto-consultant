"""Small, inspectable keyword index and the public tariff table."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = json.loads((ROOT / "data/knowledge_base.json").read_text(encoding="utf-8"))
RATES = KB["rates"]
DOCUMENTS = {item["id"]: item for item in KB["documents"]}


def normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-zа-я0-9³¥₩]+", text.lower().replace("ё", "е")))


def retrieve(question: str, previous: str = "") -> list[dict]:
    """Match word prefixes (Russian inflections) and give phrases extra weight."""
    query = " " + normalize(question)
    scores = {}
    for key, doc in DOCUMENTS.items():
        score = sum(1 + term.count(" ") for term in doc["keys"] if " " + term in query)
        if score:
            scores[key] = score
    if not scores:
        if previous and re.match(r"^(а |и |если |для |тогда |он|эт|в |с |\d)", query.strip()):
            return retrieve(previous)
        return []

    matches = sorted(scores, key=scores.get, reverse=True)
    if any("car" in DOCUMENTS[key] for key in matches) and "cost" not in matches:
        matches.append("cost")
    if "cost" in matches and not any("car" in DOCUMENTS[k] for k in matches) and previous:
        matches.extend(d["id"] for d in retrieve(previous) if "car" in d)
    return [{k: v for k, v in DOCUMENTS[key].items() if k != "keys"} for key in matches[:4]]
