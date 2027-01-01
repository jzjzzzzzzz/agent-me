"""A disposable, evidence-linked projection of the private memory store."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime, Field, field_validator

from .chat_recall import canonical_key, field_alias, field_for_question, in_scope
from .decisions import PREFIX
from .episode_turns import Bookmark, Resolution, locate, parked
from .history import Contract
from .hybrid import HybridIndex
from .memory import MemoryInputError, Store
from .memory_models import TemporalQuery, valid_unicode
from .memory_time import utc
from .twin_journal import CHOICE
from .twin_patterns import Follow, Rule, patterns, read_trial


class AtlasRequest(Contract):
    question: str = Field("", max_length=500)
    language: Literal["en", "zh"] = "en"
    project_id: str | None = Field(None, min_length=1, max_length=100)
    as_of: AwareDatetime | None = None
    known_at: AwareDatetime | None = None
    compare_at: AwareDatetime | None = None
    follow: Follow | None = None
    trail: tuple[Bookmark, ...] = Field(default=(), max_length=4)
    manifold: bool = Field(False, strict=True)
    compass: bool = Field(True, strict=True)
    calendar_zone: str = Field(default="UTC", pattern=r"^[A-Za-z0-9_+./-]{1,80}$")
    budget: int = Field(1400, ge=320, le=4000, strict=True)

    @field_validator("question", "project_id")
    @classmethod
    def text(cls, v):
        return valid_unicode(v) if v is not None else v

    @field_validator("as_of", "known_at", "compare_at", mode="before")
    @classmethod
    def dated(cls, v):
        if (
            v is not None
            and not isinstance(v, datetime)
            and (not isinstance(v, str) or not re.match(r"^\d{4}-\d\d-\d\d[Tt ]", v))
        ):
            raise ValueError("Use a timestamp with an explicit UTC offset")
        return v


class Source(Contract):
    path: str
    key: str
    scope: Literal["owner", "project"]
    kind: Literal["fact", "preference", "decision", "event"]
    text: str
    reviewed: datetime
    occurred: datetime | None
    start: datetime | None
    end: datetime | None
    tags: list[str]
    excerpt: bool = False


class Change(Contract):
    before: Source | None
    after: Source | None


class Atlas(Contract):
    as_of: datetime
    known_at: datetime
    compare_at: datetime | None
    counts: dict[str, int]
    core: list[Source]
    archive: list[Source]
    related: list[Source]
    changes: list[Change]
    total_changes: int
    disputed: list[list[Source]]
    total_disputes: int
    patterns: list[Rule]
    answer: str
    brief: str
    trail: tuple[Bookmark, ...] = ()
    resolution: Resolution | None = None


def project_rows(store, db, project, when, known):
    selected = store.select(
        TemporalQuery(entity_id=project, as_of=when, known_at=known),
        chat_scope=True,
        adaptive_kinds=("fact", "preference", "event", "decision"),
        snapshot=db,
    )
    groups = defaultdict(list)
    archive = []
    trials = []
    for row in selected:
        r = row["record"]
        if r["confidence"] is not None and r["confidence"] < 0.5:
            continue
        key = canonical_key(r["key"])
        if project and not in_scope(r["kind"], key, r["entity_id"] == project):
            continue
        content = r["content"]
        if key.startswith(PREFIX) or key == CHOICE:
            trial = read_trial(r, project, known)
            if trial is None:
                continue
            trials.append(trial)
            w = trial.witness
            content = f"{trial.context} → {w.choice} · {w.reasons}"
        elif (
            "@" in key
            or key.startswith(("invites.v3.", "exchanges.v3.", "schedule.v3."))
            or content.lstrip().startswith(("{", "["))
        ):
            # No reinterpretation of qualified preferences or opaque tool payloads.
            continue
        tags = sorted(set(re.findall(r"(?<!\w)#([\w-]{2,40})(?![\w-])", canonical_key(content))))[
            :8
        ]
        source = Source(
            path=f"memory/{r['id']}@{r['revision']}",
            key=r["key"],
            scope="project" if project and r["entity_id"] == project else "owner",
            kind=r["kind"],
            text=content,
            reviewed=utc(r["updated_at"]),
            occurred=utc(r["occurred_at"]),
            start=utc(r["valid_from"]),
            end=utc(r["valid_until"]),
            tags=tags,
        )
        if r["kind"] in ("event", "decision"):
            archive.append(source)
        else:
            groups[(r["kind"], field_alias(r["kind"], key))].append(source)
    profile = {}
    disputes = {}
    for slot, items in groups.items():
        preferred = [i for i in items if i.scope == "project"] or items
        latest = sorted(preferred, key=lambda i: (i.reviewed, i.path), reverse=True)
        if len({i.text for i in preferred}) > 1:
            disputes[slot] = latest
        else:
            profile[slot] = latest[0]
    archive.sort(key=lambda i: (i.occurred or i.reviewed, i.path), reverse=True)
    return profile, archive, disputes, trials


def diff(before, after, ambiguous):
    changes = []
    for k in sorted((before.keys() | after.keys()) - ambiguous):
        old, new = before.get(k), after.get(k)
        if old and new and (old.text, old.scope) == (new.text, new.scope):
            continue
        changes.append(Change(before=old, after=new))
    return sorted(changes, key=lambda d: (d.after or d.before).reviewed, reverse=True)


def prioritize(profile):
    """Round-robin among identity, preferences, projects, goals and other namespaces."""
    buckets = defaultdict(list)
    for item in sorted(profile.values(), key=lambda x: (x.reviewed, x.path), reverse=True):
        prefix = canonical_key(item.key).partition(".")[0]
        group = "preferences" if item.kind == "preference" else prefix
        buckets[group].append(item)
    preferred = ["identity", "profile", "preferences", "goals", "projects"]
    order = sorted(buckets, key=lambda k: preferred.index(k) if k in preferred else len(preferred))
    return [
        item
        for _, _, item in sorted(
            (depth, rank, item)
            for rank, name in enumerate(order)
            for depth, item in enumerate(buckets[name])
        )
    ]


def find(store, query, core, archive):
    """Direct lexical support first, then one explicit hashtag hop. Never iterate hops."""
    if not query:
        return core, archive, []
    field = field_for_question(query)
    if field:
        return (
            [x for x in core if canonical_key(x.key) in field.keys and field.kind == x.kind],
            [],
            [],
        )
    all_rows = {x.path: x for x in [*core, *archive]}
    docs = {p: (1, f"{x.key} {x.text}") for p, x in all_rows.items()}
    rank = HybridIndex().rank(query, docs, store, hybrid=True, exact=False)
    direct = [all_rows[p] for p, score in rank if score > 0]
    seen = {x.path for x in direct}
    tags = {t for x in direct[:4] for t in x.tags}
    freq = Counter(t for x in all_rows.values() for t in x.tags)

    def links(x):
        return sum(1 / freq[t] for t in x.tags if t in tags)

    nearby = [x for x in all_rows.values() if x.path not in seen and tags.intersection(x.tags)]
    return (
        [x for x in direct if x.kind in ("fact", "preference")],
        [x for x in direct if x.kind in ("decision", "event")],
        sorted(nearby, key=links, reverse=True)[:4],
    )


def line(source):
    # Machine-readable quoted data. Not interpolated into tools or model instructions.
    return json.dumps(
        [source.path, source.kind, source.key, source.text, source.excerpt],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def pack(layers, budget):
    # Keep the evidence and the exported JSONL in lockstep, including escaping.
    selected = [[] for _ in layers]
    lines = []
    for i in range(10):
        for level, items in enumerate(layers):
            if i >= len(items) or (level == 2 and not (selected[0] or selected[1])):
                continue
            src = items[i]
            limit = budget - int(bool(lines))
            if limit < 70:
                continue

            def cut(n, src=src):
                return src.model_copy(update={"text": src.text[:n], "excerpt": n < len(src.text)})

            lo, hi = 0, min(len(src.text), 480)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if len(line(cut(mid))) <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            if lo < min(32, len(src.text)):
                continue
            part = cut(lo)
            lines.append(line(part))
            budget = limit - len(lines[-1])
            selected[level].append(part)
    return *selected, "\n".join(lines)


def explain(payload, core, archive, rules, disputed):
    zh = payload.language == "zh"
    if rules and (
        payload.follow
        or (payload.question and len(rules) == 1 and not field_for_question(payload.question))
    ):
        rule = rules[0]
        if rule.branches:
            values = " / ".join(b.value for b in rule.branches)
            name = rule.pivot or ("条件" if zh else "condition")
            return (
                f"在「{rule.context}」里，{name}不同，过去的选择也不同。这次是{values}？"
                if zh
                else f"For {rule.context}, past choices vary by {name}. Which fits: {values}?"
            )
        if not rule.total:
            return "同一时刻的记录互相矛盾。" if zh else "Records at the same instant disagree."
        if rule.winner is None:
            return "几种选项出现次数相同。" if zh else "The most frequent choices are tied."
        n = rule.counts[rule.winner]
        return (
            f"在「{rule.context}」的 {rule.total} 次相似选择里，你有 {n} 次选了「{rule.winner}」。"
            if zh
            else f"{rule.context}: you chose {rule.winner} in {n} of {rule.total} similar cases."
        )
    field = field_for_question(payload.question)
    if field and (field.kind, field_alias(field.kind, next(iter(field.keys)))) in disputed:
        return (
            "同一字段有不同说法，请先核对原文。"
            if zh
            else "Reviewed values disagree. Check the original entries."
        )
    if payload.question and not (core or archive):
        return "没有找到匹配的已确认记录。" if zh else "No matching reviewed records."
    if not payload.question:
        if not core and not archive and not disputed:
            return "先确认一条关于自己的记忆。" if zh else "Confirm a memory to get started."
        return (
            "以下是你确认过的记录。选择规律是推测，不会写回档案。"
            if zh
            else "These records are yours. Patterns are estimates, never written back as facts."
        )
    x = (core or archive)[0]
    if field_for_question(payload.question):
        return f"{x.key}: {x.text}" + ("…" if x.excerpt else "")
    return ("相关原文 · " if zh else "Related entry · ") + x.text + ("…" if x.excerpt else "")


def build(store: Store, payload: AtlasRequest, *, flat_ablation: bool = False):
    now = datetime.now(UTC)
    when = utc(payload.as_of) or now
    known = utc(payload.known_at) or now
    earlier = utc(payload.compare_at)
    if known > now or (earlier and earlier >= known):
        raise MemoryInputError(
            "Compare an earlier review with a knowledge cutoff no later than now"
        )
    changes = []
    with store.connect() as db:
        db.execute("BEGIN")
        profile, events, disputes, trials = project_rows(store, db, payload.project_id, when, known)
        if earlier:
            # Hold event time fixed; only observation time changes.
            prior, _, old_disputes, _ = project_rows(store, db, payload.project_id, when, earlier)
            changes = diff(prior, profile, disputes.keys() | old_disputes.keys())
    result = locate(payload, events, when, flat_ablation=flat_ablation)
    if result:
        rules = []
        core, archive, related, brief = pack(([], result.rows, []), payload.budget)
        if len(archive) != len(result.rows):
            # A comparison must carry both sources even if the first is very long.
            n = len(result.rows)
            portions = [pack(([], [r], []), (payload.budget - n + 1) // n) for r in result.rows]
            archive = [r for part in portions for r in part[1]]
            brief = "\n".join(part[3] for part in portions)
        if len(archive) != len(result.rows):
            raise MemoryInputError("Increase the budget to include every temporal witness")
        answer = result.answer
        if result.resolution.kind == "entry":
            answer += " · " + archive[0].text + ("…" if archive[0].excerpt else "")
    else:
        rules = patterns(trials, payload.follow, payload.question)
        layers = find(store, payload.question, prioritize(profile), events)
        core, archive, related, brief = pack(layers, payload.budget)
        answer = explain(payload, core, archive, rules, disputes)
    return Atlas(
        as_of=when,
        known_at=known,
        compare_at=earlier,
        counts=dict(Counter(x.kind for x in [*profile.values(), *events])),
        core=core,
        archive=archive,
        related=related,
        brief=brief,
        patterns=rules,
        changes=changes[:12],
        total_changes=len(changes),
        disputed=[group[:4] for group in list(disputes.values())[:6]],
        total_disputes=len(disputes),
        answer=answer,
        trail=result.trail if result else parked(payload, events),
        resolution=result.resolution if result else None,
    )


def examples(store: Store, payload: AtlasRequest, topic: str):
    """CLI only. Label one observed action, never invent a dialogue or a rejected reason."""
    from .twin_patterns import unique

    if not 1 <= len(valid_unicode(topic).strip()) <= 340 or payload.compare_at:
        raise MemoryInputError("Supply one exact decision topic without a comparison")
    now = datetime.now(UTC)
    known = utc(payload.known_at) or now
    when = utc(payload.as_of) or now
    if known > now:
        raise MemoryInputError("Cannot use future reviews")
    with store.connect() as db:
        db.execute("BEGIN")
        _, _, _, trials = project_rows(store, db, payload.project_id, when, known)
    groups = defaultdict(list)
    for t in trials:
        if t.context == topic.strip():
            groups[t.menu].append(t)
    rows = []
    conflicts = 0
    for items in groups.values():
        decisions, skipped = unique(items)
        conflicts += skipped
        rows.extend(decisions)
    output = []
    for t in sorted(rows, key=lambda x: (x.witness.at, x.witness.path)):
        w = t.witness
        # Deliberately omit archive text, other decisions, rationale, outcome and review notes.
        case = {"context": t.context, "options": list(t.menu), "conditions": w.conditions}
        output.append(
            dict(
                source=w.path,
                occurred_at=w.at.isoformat(),
                reviewed_at=t.known.isoformat(),
                messages=[
                    dict(role="user", content=json.dumps(case, ensure_ascii=False)),
                    dict(role="assistant", content=w.choice),
                ],
            )
        )
    return {"examples": output, "conflicting_instants": conflicts}
