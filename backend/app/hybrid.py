"""Request-local revisioned index. No embedding provider, persisted vectors or global cache."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import blake2b
from typing import Protocol

from .equivalence import Equivalents
from .knowledge import RECORD_MATCHING


class Encoder(Protocol):
    def __call__(self, text: str) -> tuple[float, ...]:
        """Local, trusted, unit-normalized vectors. No network adapter is installed."""
        ...


def subwords(text: str) -> tuple[float, ...]:
    """Reproducible hashed orthographic features, NOT a pretrained semantic encoder."""
    vector = [0.0] * 192
    for word in re.findall(r"[^\W_]+", text.casefold()):
        wrapped = "^" + word + "$"
        for i in range(len(wrapped) - 2):
            value = int.from_bytes(
                blake2b(wrapped[i : i + 3].encode(), digest_size=2).digest(), "big"
            )
            vector[value % len(vector)] += 1 if value & 256 else -1
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return tuple(v / norm for v in vector)


@dataclass
class Indexed:
    signature: tuple
    counts: Counter[str]
    vector: tuple[float, ...]


def counts(text: str) -> Counter[str]:
    result = Counter()
    for word in re.findall(r"[^\W_]+", text):
        result.update(RECORD_MATCHING.terms(word))
    return result


def fuse(lists: list[dict[str, float]], k: int = 60) -> Counter[str]:
    ranks = Counter()
    for scores in lists:
        for pos, key in enumerate(sorted(scores, key=lambda item: -scores[item]), 1):
            if scores[key] > 0:
                ranks[key] += 1 / (k + pos)
    return ranks


class HybridIndex:
    def __init__(
        self,
        encoder: Encoder | None = subwords,
        rerank: Callable[[str, str, float], float] | None = None,
    ):
        self.encoder = encoder
        self.rerank = rerank
        self.rows: dict[str, Indexed] = {}
        self.updated = 0

    def refresh(self, documents: dict[str, tuple[int, str]], pairs: Equivalents, hybrid: bool):
        self.updated = 0
        for key in self.rows.keys() - documents.keys():
            del self.rows[key]
        for key, (revision, text) in documents.items():
            signature = (revision, text, pairs.groups, hybrid)
            if key in self.rows and self.rows[key].signature == signature:
                continue
            expanded = pairs.expand(text, RECORD_MATCHING) if hybrid else text
            vector = self.encoder(expanded) if self.encoder and hybrid else ()
            self.rows[key] = Indexed(signature, counts(expanded), vector)
            self.updated += 1

    def rank(self, question, documents, store, *, hybrid, exact):
        if exact:
            self.rows.clear()
            return [(key, 1.0) for key in documents]
        self.refresh(
            documents, Equivalents.of(store) if store is not None else Equivalents(), hybrid
        )
        terms = RECORD_MATCHING.terms(question)
        if not terms or not self.rows:
            return []
        lexical = {}
        bm25 = {}
        dense = {}
        n = len(self.rows)
        df = Counter(t for row in self.rows.values() for t in row.counts)
        avg = sum(x.counts.total() for x in self.rows.values()) / n or 1
        vec = self.encoder(question) if self.encoder and hybrid else ()
        for key, row in self.rows.items():
            common = terms.intersection(row.counts)
            sim = sum(x * y for x, y in zip(vec, row.vector, strict=True))
            # Vector similarity can retrieve candidates, never certify a value by itself.
            if not common and sim < 0.55:
                continue
            lexical[key] = len(common) / len(terms)
            if hybrid:
                dense[key] = max(0, sim)
                penalty = 1.2 * (0.25 + 0.75 * row.counts.total() / avg)
                bm25[key] = sum(
                    math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    * row.counts[t]
                    * 2.2
                    / (row.counts[t] + penalty)
                    for t in sorted(common)
                )
        order = fuse([lexical, bm25, dense]) if hybrid else lexical
        if self.rerank:
            order = {
                key: self.rerank(question, documents[key][1], score) for key, score in order.items()
            }
        return [(key, round(lexical[key], 5)) for key in sorted(order, key=lambda x: -order[x])]
