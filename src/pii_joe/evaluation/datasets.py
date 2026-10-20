"""Strict authored synthetic loader with explicit Category mappings and exclusions."""

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..offsets import Interval
from ..policy import Policy


@dataclass(frozen=True)
class GoldSpan:
    start: int
    end: int
    category: str


@dataclass(frozen=True)
class Document:
    id: str
    text: str = field(repr=False)
    gold_spans: tuple[GoldSpan, ...]
    excluded: tuple[Interval, ...] = ()
    source: str = "authored-synthetic-v1"
    split: str = "probe"
    language: str = "en"


def load_synthetic(path: Path, mapping_path: Path) -> tuple[tuple[Document, ...], Policy]:
    mapping = json.loads(mapping_path.read_text())["mapping"]
    # Historical authored pilots used v1; keep their replay policy stable.
    defaults = Policy.default(version="v1")
    names = {category.name for category in defaults.categories}
    if not mapping or any(value is not None and value not in names for value in mapping.values()):
        raise ValueError("Invalid explicit Category mapping")
    policy = Policy(tuple(c for c in defaults.categories if c.name in mapping.values()))
    documents = []
    seen = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["id"] in seen or row["split"] != "probe" or row["source"] != "authored-synthetic-v1":
            raise ValueError(
                "Only unique authored probe documents are allowed; reserved data excluded"
            )
        seen.add(row["id"])
        text = row["text"]
        if not isinstance(text, str):
            raise ValueError("Document text must be a string")
        spans, excluded = [], []
        for span in row["gold_spans"]:
            a, b = span["start"], span["end"]
            if type(a) is not int or type(b) is not int or not 0 <= a < b <= len(text):
                raise ValueError("Invalid gold offsets")
            if text[a:b] != span["value"] or span["category"] not in mapping:
                raise ValueError("Gold value disagrees with text or Category mapping is missing")
            category = mapping[span["category"]]
            if category is None:
                excluded.append((a, b))
            else:
                spans.append(GoldSpan(a, b, category))
        documents.append(
            Document(
                row["id"],
                text,
                tuple(spans),
                tuple(excluded),
                row["source"],
                row["split"],
                row["language"],
            )
        )
    if not documents:
        raise ValueError("Probe set is empty")
    return tuple(documents), policy
