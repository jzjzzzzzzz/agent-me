"""Offline candidate matching; scoped to the current answer."""

from .equivalence import Equivalents
from .knowledge import RECORD_MATCHING


class HybridIndex:
    def rank(self, question, documents, store, *, hybrid, exact):
        pairs = Equivalents.of(store)
        terms = RECORD_MATCHING.terms(question)
        ranked = []
        for key, (_, text) in documents.items():
            overlap = terms & RECORD_MATCHING.terms(pairs.expand(text, RECORD_MATCHING))
            if exact or overlap:
                ranked.append((key, 1.0 if exact else len(overlap) / len(terms)))
        return sorted(ranked, key=lambda pair: -pair[1])
