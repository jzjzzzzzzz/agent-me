"""Dated English and Chinese Markdown notes. Only exact values become candidates."""

import re
from datetime import datetime
from hashlib import sha256

from .decisions import Recorded
from .memory import MemoryInputError
from .memory_models import Entry
from .memory_time import utc

CHOICE = "journal.choice"
LABELS = {
    "事实": "fact",
    "偏好": "preference",
    "经历": "event",
    "事件": "event",
    "决定": "decision",
    "决策": "decision",
    "选择": "choice",
}
STAMP = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)")


def parse_choice(text, at, project):
    fields = [s.strip() for s in text.split("|", 4)]
    if len(fields) != 5:
        raise ValueError("Expected five choice fields")
    topic, menu, conditions, selected, why = fields
    return Recorded(
        context=topic,
        alternatives=re.split("[,，]", menu),
        constraints=re.split("[,，]", conditions) if conditions else [],
        selected=selected,
        rationale=why,
        timestamp=at,
        project_id=project,
    )


def instant(part):
    if not STAMP.fullmatch(part) or (not part.endswith("Z") and int(part[-2:]) >= 60):
        raise ValueError("Use a local timestamp with its offset")
    return utc(datetime.fromisoformat(part))


def rows(content, source, temporal):
    """A bad line rejects the whole run before any insert. No inferred range ends."""
    if any((temporal or {}).values()):
        raise MemoryInputError("Journal dates belong in headings, not in document metadata")
    at = end = None
    offset = 0
    try:
        for line in content.splitlines(keepends=True):
            offset += len(line)
            text = line.strip()
            if not text or text.startswith("# "):
                continue
            if text.startswith("## "):
                start, sep, stop = text[3:].partition("/")
                at = instant(start.strip())
                end = instant(stop.strip()) if sep else None
                if end and end <= at:
                    raise ValueError("Empty journal period")
                continue
            if at is None or not text.startswith(("- ", "* ")):
                raise ValueError("Expected a dated bullet")
            head, body = re.split("[:：]", text[2:], maxsplit=1)
            words = head.split()
            if not 1 <= len(words) <= 2:
                raise ValueError("Expected a label and optionally a key")
            label = LABELS.get(words[0], words[0].lower())
            value = body.strip()
            if label == "choice":
                if len(words) != 1:
                    raise ValueError("Use an unkeyed choice")
                parse_choice(value, at, source.get("entity_id"))
                kind, key = "decision", CHOICE
            elif label in {"fact", "preference", "event", "decision"}:
                if len(words) == 1 and label not in {"event", "decision"}:
                    raise ValueError("Profile fields need a name")
                kind = label
                suffix = sha256(value.encode()).hexdigest()[:16]
                key = words[1] if len(words) > 1 else f"journal.{kind}.{suffix}"
                if key.casefold() == CHOICE:
                    raise ValueError("Reserved choice key")
            else:
                raise ValueError("Unknown label")
            entry = Entry(
                kind=kind,
                key=key,
                content=value,
                sensitivity=source["sensitivity"],
                entity_id=source.get("entity_id"),
                valid_from=at,
                valid_until=end,
                occurred_at=at if kind in {"decision", "event"} else None,
            )
            right = offset - len(line) + len(line.rstrip())
            yield entry, right - len(value), right, value
    except ValueError:
        raise MemoryInputError("Check journal dates, labels, keys and choices") from None
