"""Minimal BM25 evidence retrieval over a local corpus.

A small model cannot be trusted to "know" facts, so in practice you pair it
with a corpus you trust (fact-check archives, reference articles, internal
documentation). The corpus is a .txt file (one passage per line) or a .jsonl
file with a ``text`` field; passages are split into sentences and indexed.
"""

from __future__ import annotations

import json
import re

from rank_bm25 import BM25Okapi

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")
_TOKEN = re.compile(r"\w+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def load_passages(path: str) -> list[str]:
    with open(path, encoding="utf-8") as f:
        if path.endswith(".jsonl"):
            return [json.loads(line)["text"] for line in f if line.strip()]
        return [line.strip() for line in f if line.strip()]


class BM25Retriever:
    def __init__(self, passages: list[str]):
        self.sentences = [s.strip() for p in passages for s in _SENT_SPLIT.split(p) if len(s.split()) >= 4]
        if not self.sentences:
            raise ValueError("corpus has no usable sentences")
        self.index = BM25Okapi([_tokenize(s) for s in self.sentences])

    @classmethod
    def from_file(cls, path: str) -> "BM25Retriever":
        return cls(load_passages(path))

    def search(self, query: str, k: int = 5, min_score: float = 0.0) -> list[str]:
        scores = self.index.get_scores(_tokenize(query))
        ranked = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:k]
        return [self.sentences[i] for i in ranked if scores[i] > min_score]
