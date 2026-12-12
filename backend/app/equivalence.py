"""Owner-defined term equivalents for matching questions with owner records.

The owner says which words mean the same, such as "move" and 搬, or "launch" and 上线.
A record that contains one term of a group is also matched by the group's other terms,
so "When did I move to Berlin?" can find 搬到了柏林 once the owner has paired "move"
with 搬 and "Berlin" with 柏林. Nothing is inferred: without a group the match stays
lexical. The groups live in the private workspace, are exported with it, and are
cleared by a workspace purge.
"""

from __future__ import annotations

import re
import unicodedata

from .audit import record
from .knowledge import TermMatching
from .memory import MemoryConflict
from .owner_models import EquivalencePolicy, EquivalenceSettings

_HAN = re.compile(r"[㐀-鿿豈-﫿]")


def settings(db) -> dict:
    """The owner's groups and their revision; a workspace without them has none."""
    rows = dict(
        db.execute(
            "SELECT key,value FROM workspace "
            "WHERE key IN ('term_equivalents','term_equivalents_revision')"
        )
    )
    return EquivalenceSettings(
        revision=int(rows.get("term_equivalents_revision", "1")),
        policy=EquivalencePolicy.model_validate_json(rows.get("term_equivalents", "{}")),
    ).model_dump(mode="json")


def write(db, policy: dict, revision: int) -> None:
    db.execute(
        "INSERT OR REPLACE INTO workspace VALUES ('term_equivalents',?)",
        (EquivalencePolicy.model_validate(policy).model_dump_json(),),
    )
    db.execute(
        "INSERT OR REPLACE INTO workspace VALUES ('term_equivalents_revision',?)",
        (str(revision),),
    )


class EquivalenceManager:
    def __init__(self, store):
        self.store = store

    def settings(self):
        with self.store.connect() as db:
            db.execute("BEGIN")
            return settings(db)

    def configure(self, policy: EquivalencePolicy, expected_revision: int):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = settings(db)
            if type(expected_revision) is not int or expected_revision != current["revision"]:
                raise MemoryConflict("Term equivalents changed; review them again")
            write(db, policy.model_dump(mode="json"), current["revision"] + 1)
            record(db, "equivalence.configure", counts={"groups": len(policy.groups)})
            return settings(db)


class Equivalents:
    """Expand a record's text with the owner's equivalents of the terms it contains."""

    def __init__(self, policy: EquivalencePolicy | dict | None = None):
        if isinstance(policy, dict):
            policy = EquivalencePolicy.model_validate(policy)
        self.groups = tuple(tuple(group.terms) for group in (policy.groups if policy else ()))

    @classmethod
    def of(cls, store) -> Equivalents:
        with store.connect() as db:
            return cls(settings(db)["policy"])

    def expand(self, text: str, matching: TermMatching) -> str:
        """``text`` followed by every term whose group has another term in ``text``.

        A term with Chinese characters is present when the text contains it as written,
        because each character is a term of its own; any other term is present when the
        text has all of its terms in the same form a question is compared in.
        """
        if not self.groups:
            return text
        folded = unicodedata.normalize("NFKC", text).casefold()
        terms = matching.terms(text)
        added = []
        for group in self.groups:
            present = [term for term in group if self._present(term, folded, terms, matching)]
            if present:
                added.extend(term for term in group if term not in present)
        return " ".join([text, *added]) if added else text

    @staticmethod
    def _present(term: str, folded: str, terms: set[str], matching: TermMatching) -> bool:
        if _HAN.search(term):
            return term.casefold() in folded
        wanted = matching.terms(term)
        return bool(wanted) and wanted <= terms
