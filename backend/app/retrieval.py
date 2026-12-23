"""Bounded lexical/field/alias/relationship hybrid retrieval over owner-controlled context."""

from __future__ import annotations

import hashlib
import heapq
import json
import re
import unicodedata
from datetime import UTC, datetime, timedelta

from . import accountability
from .equivalence import Equivalents
from .identity import IdentityStore, canonical_alias
from .knowledge import RECORD_MATCHING, KnowledgeBase, RecordQuery, TermMatching, record_kind
from .memory import Store
from .memory_models import TemporalQuery
from .memory_time import overlaps, utc
from .retrieval_models import AskRequest, PersonalEvidence, RetrievalResult
from .text import HAN_FILLERS

MAX_UNLINKED = 20
MAX_EDGES = 64
# Words that name the kind of entity at the other end of a relationship.
_ENTITY_KIND_WORDS = {
    "person": "person people",
    "project": "project projects",
    "organization": "organization organizations organisation organisations company companies",
    "event": "event events",
    "idea": "idea ideas",
}
# Chinese kind words are met as whole words: each character alone is also part of other
# words, so 在 or 人 must not stand for a project or a person.
_HAN_KIND_WORDS = {
    "project": ("项目", "項目"),
    "organization": ("公司",),
    "event": ("活动", "活動"),
    "idea": ("想法",),
}

# Qualifiers that select a field's current value rather than name what to look for.
_FIELD_QUALIFIERS = "current preferred favorite today"
# Words that ask for dated records themselves. What is left of a timeline question names
# the episode: "When did I launch the beta?" asks about "launch beta".
_TIMELINE_WORDS = "timeline history happen happens happened 时间线 历史 何时 什么时候 发生 做"
# Words that ask to be shown the list. They count only when nothing else is asked, so
# "Give me my full timeline" lists every episode and "When did I give the talk?" names one.
_LISTING_WORDS = "show list display see view give all full whole entire complete everything"
_LISTING_HAN = frozenset("列出查看全部所有")
# Chinese words that ask for a preference, as "prefer" and "I like" do in English.
_HAN_PREFERENCE_WORDS = ("喜欢", "喜歡", "偏好", "偏爱", "偏愛", "最爱", "最愛")
# Questions about how long a fact has held. Their framing words are not asked of a record;
# the answer shows the record's declared validity.
_VALIDITY_QUESTION = re.compile(r"(?<!\w)(?:since when|until when|how long)(?!\w)")
_VALIDITY_WORDS = "since until long"
# Of those, the ones a record can answer only with the date it declares. "How long is my
# commute?" asks for a length, not for a validity.
_VALIDITY_DATE = re.compile(r"(?<!\w)(?:since when|until when|how long (?:have|has|had))(?!\w)")
# "When did I start at Harbor?" asks when a fact began to hold, which its validity declares.
_START_QUESTION = re.compile(r"(?<!\w)when did\b.*?\b(?:start|begin|join)(?!\w)")
_OWNER_START = re.compile(r"(?<!\w)when did i\b.*?\b(?:start|begin|join)(?!\w)")
_START_WORDS = "start begin join"
_YEAR = re.compile(r"\b(?:in|during|year)\s+((?:19|20)\d{2})\b|(?<!\d)((?:19|20)\d{2})年")


def conflicting_intervals(group):
    """Sweep overlapping intervals; each undisputed ID is drained once, not all-pairs."""
    active, pending, ends, disputed = {}, {}, [], set()
    ordered = sorted(
        group, key=lambda item: utc(item.valid_from) or datetime.min.replace(tzinfo=UTC)
    )
    for index, item in enumerate(ordered):
        start = utc(item.valid_from) or datetime.min.replace(tzinfo=UTC)
        while ends and ends[0][0] <= start:
            _, _, value, item_id = heapq.heappop(ends)
            active[value] -= 1
            if not active[value]:
                del active[value]
            if value in pending:
                pending[value].discard(item_id)
                if not pending[value]:
                    del pending[value]
        value = canonical_alias(item.value)
        if len(active) > 1 or active and value not in active:
            disputed.add(item.id)
            for other in list(pending):
                if other != value:
                    disputed.update(pending.pop(other))
        else:
            pending.setdefault(value, set()).add(item.id)
        active[value] = active.get(value, 0) + 1
        heapq.heappush(
            ends, (utc(item.valid_until) or datetime.max.replace(tzinfo=UTC), index, value, item.id)
        )
    return disputed


_FACETS = {
    "name": ("name", "名字", "姓名", "叫什么"),
    "skills": ("skills", "abilities", "技能", "擅长", "能力"),
    "role": ("role", "job", "profession", "for a living", "职业", "职位"),
    "style": ("style", "format", "respond", "语气", "风格", "回复方式", "回答方式"),
    "goals": ("goals", "objectives", "目标"),
    "project": ("project", "projects", "项目", "在做", "working on"),
    # Chinese words for a field whose key is English.
    "city": ("住在", "住哪", "居住", "城市"),
    # "Is Cedar still active?" asks for the recorded status, whatever it says.
    "status": (
        "状态",
        "狀態",
        "进展",
        "進展",
        "still active",
        "still running",
        "still ongoing",
        "still going",
        "still paused",
        "still on hold",
    ),
}
_KEYS = {
    "name": {"identity.name", "profile.name", "name", "display.name"},
    "skills": {"identity.skills", "profile.skills", "skills"},
    "role": {"identity.role", "profile.role", "role", "job.title", "project.role"},
    "style": {"response.style", "response.format", "style", "conversation.preference"},
}
# Keys a field word of the question points to without changing what kind of field the key
# is: `project.status` stays a project field.
_WORD_KEYS = {
    "city": {"identity.city", "profile.city", "city", "identity.location", "profile.location"},
    "status": {"project.status", "projects.status", "status"},
}
# Words that name a relationship without saying its predicate. Each stands for the words
# beside it, so 朋友 meets `friend_of` and "colleagues" asks who works with the subject.
_RELATION_WORDS = {
    "朋友": "friend",
    "导师": "mentor",
    "導師": "mentor",
    "同事": "work with",
    "colleague": "work with",
    "colleagues": "work with",
    "coworker": "work with",
    "coworkers": "work with",
}
_OWNER_PREFIXES = (
    "identity.",
    "profile.",
    "goals.",
    "projects.",
    "response.",
    "preferences.",
    "boundaries.",
    "decisions.",
    "events.",
)


# "Who am I?" asks for the owner's profile, but "Who am I mentoring?" asks about other
# people. Such a phrase routes a question only where no word follows it in its clause.
_CLAUSE_PHRASES = frozenset({"who am i"})


def _contains(text, phrase, *, ends_clause=False):
    if any("\u3400" <= char <= "\u9fff" for char in phrase):
        return phrase in text
    end = r"(?!\s*\w)" if ends_clause else r"(?!\w)"
    return bool(re.search(r"(?<!\w)" + re.escape(phrase) + end, text))


# Words that may stand between "my" and a field word and leave the field the asker's own:
# "my current role", "my full name". Any other word there names what the field belongs to.
_OWN_QUALIFIERS = (
    "current currently present preferred favorite favourite today now main primary full "
    "complete whole real actual exact own top key latest new old first last official "
    "professional legal day career personal overall general usual long short term"
)
_HAN_OWN_QUALIFIERS = (
    "什么",
    "什麼",
    "现在",
    "現在",
    "目前",
    "当前",
    "當前",
    "主要",
    "叫",
    "哪",
    "些",
)
_POSSESSOR = re.compile(r"(?<!\w)(?:my|our)(?!\w)")
_OF_ANOTHER = re.compile(r"\s+of\s+(?!(?:me|mine|us|ours)(?!\w))\w")


def _asker_owns(text, phrase):
    """Whether a field phrase in a question is the asker's own, wherever it is mentioned.

    "What is my dog's name?" and "What is the name of my bank?" mention a name that is
    not the asker's, so the owner's name field must not answer them.
    """
    han = any("\u3400" <= char <= "\u9fff" for char in phrase)
    pattern = re.escape(phrase) if han else r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
    mentions = list(re.finditer(pattern, text))
    for mention in mentions:
        if _OF_ANOTHER.match(text, mention.end()):
            continue
        before = text[: mention.start()]
        owners = [found.end() for found in _POSSESSOR.finditer(before)]
        if "我" in before:
            owners.append(before.rindex("我") + 1)
        if not owners:
            # "Sam's dog's name" is the dog's; "Sam's name" is settled by `_subject_owns`.
            if before.rstrip().endswith(("'s", "’s")):
                continue
            return True
        between = before[max(owners) :]
        for word in _HAN_OWN_QUALIFIERS:
            between = between.replace(word, " ")
        left = RECORD_MATCHING.terms(between) - RECORD_MATCHING.terms(_OWN_QUALIFIERS)
        if not left - HAN_FILLERS:
            return True
    return not mentions


def _subject_owns(text, phrase, names):
    """Whether a named subject possesses the field phrase itself: "Sam's job", "Sam 的状态".

    A subject named elsewhere in the question does not: "What is my dog's name? Sam asked."
    """
    qualifiers = "|".join(_OWN_QUALIFIERS.split())
    han = any("\u3400" <= char <= "\u9fff" for char in phrase)
    field = re.escape(phrase) + ("" if han else r"(?!\w)")
    # After "the role of Sam" only the end of the clause may follow, so "the role of Sam
    # Example's wife" and "the name of Sam and Maya's project" are not Sam's.
    end = r"\s*(?:$|[?.!,;:。？！，]|(?:have|has|had|now|today|currently)(?!\w))"
    # "What does Sam do for a living": a verb joins the subject to this one phrase only.
    verb = r"(?:\s+(?:do|does|did))?\s*" if phrase.startswith("for ") else ""
    for name in names:
        alias = re.escape(canonical_alias(name))
        subject = r"(?<!\w)" + alias
        patterns = (
            # "Sam's current job", "Sam 的状态"
            subject + r"(?:['’]s)?\s*的?\s*(?:(?:" + qualifiers + r")\s+)*" + verb + field,
            # "the role of Sam"
            r"(?<!\w)" + field + r"\s+of\s+" + alias + end,
            # "what role does Sam have"
            r"(?<!\w)" + field + r"\s+(?:do|does|did)\s+" + alias + end,
        )
        if any(re.search(pattern, text) for pattern in patterns):
            return True
    return False


def route_intent(request: AskRequest, *, accountable: bool = True):
    """``accountable=False`` routes the ordinary question inside an accountability question."""
    if request.intent != "auto":
        return request.intent
    if accountable and (found := accountability.route(request.question)) is not None:
        return found[0]
    text = canonical_alias(request.question)
    phrases = {
        "profile": ("what do you know about me", "who am i", "我的档案", "了解我", "知道我的什么"),
        "preferences": (
            "my preferences",
            "my preference",
            "我的偏好",
            "如何回复我",
            "how should you respond",
        ),
        "relationships": (
            "relationship",
            "relationships",
            "works with",
            "who works on",
            "who does",
            "knows",
            "关系",
            "谁参与",
            "谁负责",
            "认识",
        ),
        "timeline": (
            "timeline",
            "history",
            "when did",
            "when was",
            "when were",
            "what happened",
            "时间线",
            "历史",
            "何时",
            "什么时候",
            "发生了什么",
            "做了什么",
        ),
        "projects": ("my projects", "current project", "我的项目", "正在做", "working on"),
    }
    for intent, values in phrases.items():
        if any(
            _contains(text, phrase, ends_clause=phrase in _CLAUSE_PHRASES)
            # "My brother's current project" does not ask for the owner's projects.
            and (intent != "projects" or _asker_owns(text, phrase))
            for phrase in values
        ):
            return intent
    return "recall"


def field_facet(key):
    key = unicodedata.normalize("NFC", key).casefold()
    for facet, keys in _KEYS.items():
        if key in keys:
            return facet
    if key.startswith(("project.", "projects.")) or key == "project":
        return "project"
    if key.startswith("goals.") or key == "goals":
        return "goals"
    return key


def evidence(**data):
    stable = {
        key: data.get(key)
        for key in (
            "kind",
            "path",
            "revision",
            "entity_id",
            "field",
            "value",
            "belief",
            "sensitivity",
            "confidence",
        )
    }
    data["id"] = (
        "ev_"
        + hashlib.sha256(
            json.dumps(stable, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()[:32]
    )
    return PersonalEvidence(**data)


def context_record(item: PersonalEvidence):
    return (
        f"Evidence: {item.id}\nSource: {item.path}\nState: {item.belief}\n"
        f"{item.field}: {item.value}"
    )


class PersonalRetriever:
    def __init__(
        self,
        store: Store,
        *,
        documents: dict[str, KnowledgeBase] | None = None,
        matching: TermMatching = RECORD_MATCHING,
        unbound_is_owner: bool = False,
    ):
        """``matching`` compares questions with memory records, aliases and field words;
        document search keeps its own policy.

        ``unbound_is_owner`` reads every record that names no subject as the owner's, which
        is private chat's read scope. By default only conventional owner fields are.
        """
        self.store = store
        self.identity = IdentityStore(store)
        self.matching = matching
        self.unbound_is_owner = unbound_is_owner
        self.documents = documents or {}
        if any(name not in {"public", "private"} for name in self.documents):
            raise ValueError("Document namespaces must be public or private")

    def _scope(self, request, intent):
        allowed = {
            item["id"]: item
            for item in self.identity.entities()
            if item["status"] == "confirmed"
            and (request.allow_sensitive or item["sensitivity"] != "sensitive")
        }
        if request.entity_id:
            return [request.entity_id] if request.entity_id in allowed else [], [], allowed, True
        if request.entity_alias:
            result = self.identity.resolve(
                request.entity_alias, allow_sensitive=request.allow_sensitive
            )
            return (
                [item["id"] for item in result["matches"]]
                if result["status"] == "resolved"
                else [],
                [item["id"] for item in result["matches"]]
                if result["status"] == "ambiguous"
                else [],
                allowed,
                True,
            )
        text = canonical_alias(request.question)
        pairs = {}
        for item in allowed.values():
            for name in [item["name"], *item["aliases"]]:
                alias = canonical_alias(name)
                if len(alias) >= 2 and _contains(text, alias):
                    pairs.setdefault(alias, set()).add(item["id"])
        # A fully spelled name is stronger than a shorter contained alias.
        selected = [
            alias
            for alias in pairs
            if not any(alias != other and alias in other for other in pairs)
        ]
        ambiguous = sorted(
            {item_id for alias in selected if len(pairs[alias]) > 1 for item_id in pairs[alias]}
        )
        if ambiguous:
            return [], ambiguous, allowed, True
        subjects = sorted({item_id for alias in selected for item_id in pairs[alias]})
        self_question = (
            intent in {"profile", "preferences", "projects"}
            or bool(re.search(r"\b(i|me|my|mine)\b", text))
            or "我" in text
        )
        if not subjects and self_question:
            owner = self.identity.owner()["entity_id"]
            if owner and owner not in allowed:
                return [], [], allowed, True
            subjects = [owner] if owner else []
        return subjects, [], allowed, self_question or bool(subjects)

    def retrieve(self, request: AskRequest):
        from .audit import AuditLog

        try:
            if request.history is not None:
                from .adaptive import adaptive_retrieve

                result = adaptive_retrieve(self, request)
            else:
                result = self._retrieve(request)
        except Exception:
            AuditLog(self.store).record("retrieval.retrieve", "failed")
            raise
        AuditLog(self.store).record(
            "retrieval.retrieve",
            counts={"evidence": len(result.evidence), "context_chars": result.context_chars},
        )
        return result

    def _retrieve(self, request: AskRequest, *, accountable: bool = True):
        intent = route_intent(request, accountable=accountable)
        if intent in accountability.ACCOUNTABILITY:
            return accountability.retrieve(
                self, request, intent, lambda inner: self._retrieve(inner, accountable=False)
            )
        temporal_blocked = False
        # The words that named a period select the window; a record need not repeat them.
        period = ""
        if not any((request.as_of, request.known_at, request.since, request.until)):
            text = canonical_alias(request.question)
            named = list(_YEAR.finditer(text))
            years = [match[1] or match[2] for match in named]
            relative = next(
                (word for word in ("last year", "去年", "yesterday", "昨天") if word in text), None
            )
            now = datetime.now(UTC)
            if len(set(years)) > 1:
                temporal_blocked = True
            elif years or relative in {"last year", "去年"}:
                year = int(years[0]) if years else now.year - 1
                period = " ".join(match[0] for match in named) if years else relative
                request = request.model_copy(
                    update={
                        "since": datetime(year, 1, 1, tzinfo=UTC),
                        "until": datetime(year + 1, 1, 1, tzinfo=UTC),
                    }
                )
            elif relative:
                period = relative
                start = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                request = request.model_copy(
                    update={"since": start, "until": start + timedelta(days=1)}
                )
        subjects, ambiguity, entities, scoped = self._scope(request, intent)
        trace = [
            dict(stage="route", outcome="completed", count=1),
            dict(
                stage="scope", outcome="blocked" if ambiguity else "completed", count=len(subjects)
            ),
        ]
        owner = self.identity.owner()["entity_id"]
        # "When did I start at Harbor?" asks about the owner; Harbor is a word of the owner's
        # record, not whose record it is.
        if (
            request.entity_id is None
            and request.entity_alias is None
            and not ambiguity
            and owner in entities
            and _OWNER_START.search(canonical_alias(request.question))
        ):
            subjects = [owner]
        blocked_owner = scoped and not subjects and owner is not None and owner not in entities
        if (
            temporal_blocked
            or ambiguity
            or blocked_owner
            or ((request.entity_id or request.entity_alias) and not subjects)
        ):
            return RetrievalResult(
                intent=intent,
                status="ambiguous" if ambiguity else "unknown",
                evidence=[],
                entities=[],
                ambiguity=ambiguity,
                context_chars=0,
                trace=trace,
                blocker="ambiguous_identity"
                if ambiguity
                else "ambiguous_time"
                if temporal_blocked
                else "unavailable_identity",
            )
        text = canonical_alias(request.question)
        named_subjects = [
            alias
            for item_id in subjects
            for alias in [entities[item_id]["name"], *entities[item_id]["aliases"]]
        ]
        facets = {
            facet
            for facet, words in _FACETS.items()
            if any(
                _contains(text, word)
                # "What is my friend Sam's job?" names whose field it is.
                and (_asker_owns(text, word) or _subject_owns(text, word, named_subjects))
                for word in words
            )
        }
        # Aliases, field words and records pass through the same terms as the question,
        # so a folded "plan" meets a folded "Plans", and "projects" removes "project".
        terms = self.matching.terms
        query = RecordQuery.of(request.question, self.matching)
        for item_id in subjects:
            for alias in [entities[item_id]["name"], *entities[item_id]["aliases"]]:
                query = query.without(alias, self.matching)
        if _VALIDITY_QUESTION.search(text):
            # "Since when do I live in Berlin?" asks for the validity of "live in Berlin".
            query = query.without(_VALIDITY_WORDS, self.matching)
        asks_start = bool(_START_QUESTION.search(text))
        asks_validity = _VALIDITY_DATE.search(text)
        if period:
            # "在" is the "in" of "在 2025年"; English "in" is already a framing word.
            query = query.without(period + " 在", self.matching)
        tokens = query.folded
        # A phrase that names a field is not also looked for in other records: "living" in
        # "What do I do for a living?" does not ask about "Lives in Berlin".
        phrased = " ".join(
            word
            for facet in facets
            for word in _FACETS.get(facet, ())
            if " " in word and _contains(text, word)
        )
        field_only = bool(tokens) and not query.without(phrased, self.matching).folded
        if (
            request.intent == "auto"
            and intent == "recall"
            and not tokens
            and (request.since or request.until)
        ):
            # Only a period is asked about: "What did I do in 2025?" lists its episodes.
            intent = "timeline"
        if intent == "timeline":
            query = query.without(_TIMELINE_WORDS, self.matching).minus(HAN_FILLERS)
        # "What is my timeline?" lists every episode; "When did I launch the beta?" names one.
        listing = intent == "timeline" and not (
            query.without(_LISTING_WORDS, self.matching).minus(_LISTING_HAN).folded
        )
        residual = set(tokens)
        for facet in facets:
            for word in _FACETS[facet]:
                residual -= terms(word)
        residual -= terms(_FIELD_QUALIFIERS)
        selected = self.store.select(
            TemporalQuery(
                as_of=request.as_of,
                known_at=request.known_at,
                allow_sensitive=request.allow_sensitive,
                include_uncertain=True,
            )
        )
        # "When did I start at Harbor?" is also read without "start", but only against a
        # fact that declares when it began; an episode must still say "start" itself.
        start_query = query.without(_START_WORDS, self.matching) if asks_start else None
        if start_query is not None and not start_query.folded:
            start_query = None
        if start_query is not None:
            # "When did I start my job at Harbor?": the field word selects the field and
            # is not asked of the record's text.
            for facet in facets:
                for word in _FACETS[facet]:
                    start_query = start_query.without(word, self.matching)
            if facets:
                # "my current job" still means the job; "my old job" and "my first job"
                # ask for another one, so those words stay and nothing current answers.
                start_query = start_query.without(
                    "current currently present now today"
                    + (
                        " his her their"
                        if any(item_id != owner for item_id in subjects)
                        and not re.search(r"\bmy\b", text)
                        else ""
                    ),
                    self.matching,
                )
        started = []
        asks_when = intent == "timeline" and (
            bool(re.search(r"\bwhen\b", text)) or "何时" in text or "什么时候" in text
        )
        # "What editor do I prefer?" and 我喜欢喝什么茶 ask for a preference itself.
        asks_preference = query.names("preference", self.matching) or any(
            word in text for word in _HAN_PREFERENCE_WORDS
        )
        asks_style = any(_contains(text, word) for word in _FACETS.get("style", ()))
        # The owner's equivalents let "move" meet 搬 in a record; see equivalence.py.
        equivalents = Equivalents.of(self.store)
        candidates, unlinked = [], set()
        for selected_item in selected:
            item = selected_item["record"]
            if request.since or request.until:
                if item["category"] == "episodic":
                    occurrence = utc(item["occurred_at"])
                    if (
                        occurrence is None
                        or (request.since and occurrence < utc(request.since))
                        or (request.until and occurrence >= utc(request.until))
                    ):
                        continue
                elif not overlaps(
                    item,
                    {
                        "kind": item["kind"],
                        "valid_from": request.since,
                        "valid_until": request.until,
                        "occurred_at": None,
                    },
                ):
                    continue
                selected_item = {**selected_item, "effective_belief": item["belief"]}
            record_text = equivalents.expand(item["key"] + " " + item["content"], self.matching)
            kind = record_kind(item["kind"], item["key"])
            # A word that only names the record's kind ("decide") is met by that kind.
            coverage = (
                1.0
                if query.asks_only_for(kind, self.matching)
                else query.for_kind(kind, self.matching).overlap(record_text, self.matching)[0]
            )
            if field_only:
                coverage = 0.0
            owner_unbound = item["entity_id"] is None and (
                self.unbound_is_owner
                or item["key"].casefold().startswith(_OWNER_PREFIXES)
                or field_facet(item["key"])
                in {"name", "skills", "role", "style", "goals", "project"}
            )
            if scoped and item["entity_id"] not in subjects:
                if not owner_unbound or item["entity_id"] is not None:
                    # A matching record that names no subject is not assumed to be about
                    # the owner; it is reported instead, so the abstention explains itself.
                    if (
                        item["entity_id"] is None
                        and subjects in ([], [owner])
                        and (intent == "profile" or coverage >= 0.75)
                    ):
                        unlinked.add(item["key"])
                    continue
                # Global owner facts must not answer a question about somebody else.
                if subjects and subjects != [owner] and item["kind"] != "preference":
                    continue
            facet = field_facet(item["key"])
            field_match = (
                facet in facets
                or any(
                    item["key"].casefold() in keys
                    for word_facet, keys in _WORD_KEYS.items()
                    if word_facet in facets
                )
            ) and (scoped or not residual)
            starts = (
                start_query is not None
                and item["category"] != "episodic"
                and bool(item["valid_from"])
                and (
                    start_query.for_kind(kind, self.matching).overlap(record_text, self.matching)[0]
                    >= 0.75
                    if start_query.folded
                    else field_match
                )
                and (field_match or not facets)
            )
            intentional = (
                (intent == "profile" and (owner_unbound or item["entity_id"] in subjects))
                or (intent == "preferences" and item["kind"] == "preference")
                or (
                    intent == "projects"
                    and (
                        facet == "project"
                        or (
                            item["entity_id"] in entities
                            and entities[item["entity_id"]]["kind"] == "project"
                        )
                    )
                )
                or (
                    intent == "timeline"
                    and item["category"] == "episodic"
                    and (listing or coverage >= 0.75)
                )
                or (item["entity_id"] in subjects and not tokens and intent != "timeline")
                # A fact that declares when it began answers "When did I start ...?".
                or starts
            )
            purpose = (
                "answer"
                if intentional or field_match or coverage >= 0.75
                else "presentation"
                if item["kind"] == "preference" and selected_item["effective_belief"] == "known"
                else None
            )
            if (
                purpose == "answer"
                and item["category"] != "episodic"
                and (
                    (asks_start and not starts)
                    or (
                        asks_validity
                        and not field_match
                        and not item["valid_until" if "until" in asks_validity[0] else "valid_from"]
                    )
                )
            ):
                # Without the declared date the record cannot say when it began or ended.
                purpose = None
            if purpose is None:
                continue
            if item["kind"] == "preference" and intent != "preferences":
                # A preference shapes presentation and is never evidence about the world.
                # It is the answer only to a question that asks for it: one that names a
                # preference and whose other words it covers, or one that asks for the
                # response style. The owner's preference is not anyone else's.
                asked = (
                    # A question that names nobody asks for the owner's preference; another
                    # person's would be shown without saying whose it is.
                    (subjects in ([], [owner]) and item["entity_id"] in (None, owner))
                    # "Do I like Sam?" asks for the asker's preference, not for Sam's.
                    or (item["entity_id"] in subjects and not query.liking)
                ) and (
                    (asks_preference and coverage >= 0.75)
                    or (
                        facet == "style"
                        and asks_style
                        and (("style" in facets and not residual) or coverage >= 0.75)
                    )
                )
                if not asked:
                    purpose = (
                        "presentation"
                        if selected_item["effective_belief"] == "known"
                        else "context"
                    )
            if asks_when and item["category"] == "episodic":
                purpose = "context"
            if request.minimum_confidence is not None and (
                item["confidence"] is None or item["confidence"] < request.minimum_confidence
            ):
                continue
            reasons = (
                (["intent"] if intentional else [])
                + (["field"] if field_match else [])
                + (["lexical"] if coverage else [])
                + (["alias"] if item["entity_id"] in subjects else [])
                + (["preference"] if purpose == "presentation" else [])
            )
            score = min(1.0, max(coverage, 0.9 if field_match else 0.85 if intentional else 0.1))
            if starts and purpose == "answer":
                started.append(
                    (
                        f"memory/{item['id']}@{item['revision']}",
                        selected_item["effective_belief"] == "known",
                    )
                )
            candidates.append(
                evidence(
                    kind="memory_value",
                    path=f"memory/{item['id']}@{item['revision']}",
                    revision=item["revision"],
                    entity_id=item["entity_id"],
                    field=item["key"],
                    value=item["content"],
                    source=item["source"],
                    belief=selected_item["effective_belief"],
                    sensitivity=selected_item["effective_sensitivity"],
                    confidence=item["confidence"],
                    observed_at=item["updated_at"],
                    occurred_at=item["occurred_at"],
                    valid_from=item["valid_from"],
                    valid_until=item["valid_until"],
                    score=score,
                    reasons=reasons,
                    purpose=purpose,
                )
            )
            if asks_when and item["category"] == "episodic" and item["occurred_at"] is not None:
                candidates.append(
                    evidence(
                        kind="episode_time",
                        path=f"memory/{item['id']}@{item['revision']}",
                        revision=item["revision"],
                        entity_id=item["entity_id"],
                        field=item["key"] + ".occurred_at",
                        value=item["occurred_at"],
                        source=item["source"],
                        belief=selected_item["effective_belief"],
                        sensitivity=selected_item["effective_sensitivity"],
                        confidence=item["confidence"],
                        occurred_at=item["occurred_at"],
                        observed_at=item["updated_at"],
                        score=0.95,
                        reasons=["intent"],
                    )
                )
        if len(started) > 1:
            # Several dated facts fit, such as a role before and after a promotion, so none
            # of their start dates is known to be the one asked for.
            # "When did I start my role?" names only the field, so its current value is
            # meant; with the employer named, the earliest role there may be the answer.
            current = [path for path, known in started if known]
            kept = set(current) if len(current) == 1 and not start_query.folded else set()
            dropped = {path for path, _ in started} - kept
            candidates = [item for item in candidates if item.path not in dropped]
        if asks_when and any(item.kind == "episode_time" for item in candidates):
            # A dated episode answers "when"; an undated record on the same words is context.
            candidates = [
                item.model_copy(update={"purpose": "context"})
                if item.kind == "memory_value" and item.purpose == "answer"
                else item
                for item in candidates
            ]
        # Resolve relationship backing in O(1), rather than scanning every memory per edge.
        timed = any((request.as_of, request.known_at, request.since, request.until))
        related = subjects and not timed and intent in {"relationships", "projects", "recall"}
        selected_by_id = {row["record"]["id"]: row["record"] for row in selected} if related else {}
        graph_entities, graph_edges = (
            self.identity.graph(allow_sensitive=request.allow_sensitive) if related else ({}, [])
        )
        shared = bool(re.search(r"(?<!\w)with(?!\w)", text))
        for word, stands in _RELATION_WORDS.items() if related else ():
            if _contains(text, word) and terms(word) <= tokens:
                tokens = (tokens - terms(word)) | terms(stands.removesuffix(" with"))
                shared = shared or stands.endswith(" with")
        han_kinds = {
            kind: {char for word in words if word in text for char in word}
            for kind, words in _HAN_KIND_WORDS.items()
        }
        edges = {}
        for item_id in subjects if related else ():
            incident = [
                edge
                for edge in graph_edges
                if item_id in (edge["from_entity_id"], edge["to_entity_id"])
            ][:MAX_EDGES]
            for edge in incident:
                outgoing = edge["from_entity_id"] == item_id
                other = graph_entities[edge["to_entity_id" if outgoing else "from_entity_id"]]
                predicate = terms(edge["predicate"].replace("_", " "))
                ends = {
                    graph_entities[edge[end]]["kind"] for end in ("from_entity_id", "to_entity_id")
                }
                # A relationship is its predicate, the other end's names and the other end's
                # kind: "Who mentors me?", "What projects do I have?".
                described = predicate | terms(_ENTITY_KIND_WORDS.get(other["kind"], ""))
                for name in [other["name"], *other["aliases"]]:
                    described |= terms(name)
                # The line states the direction; which end a question asks for is not
                # guessed, because "Who did I meet?" is true of an edge stored either way.
                named = bool(tokens) and tokens - han_kinds.get(other["kind"], set()) <= described
                if not (
                    intent == "relationships"
                    or named
                    or (intent == "projects" and "project" in ends)
                    # 我在做什么 names projects by a field word and nothing else.
                    or ("project" in facets and not residual and "project" in ends)
                ):
                    continue
                edges[edge["id"]] = edge
                if shared and outgoing and tokens & predicate:
                    # "Who do I work with?" also asks who else has this relationship.
                    edges.update(
                        (peer["id"], peer)
                        for peer in graph_edges
                        if peer["predicate"] == edge["predicate"]
                        and peer["to_entity_id"] == edge["to_entity_id"]
                    )
        if re.search(r"(?<!\w)where(?!\w)", text) and intent == "recall":
            # "Where do I work?" asks for a place: an organization answers before a project.
            places = {
                edge_id: edge
                for edge_id, edge in edges.items()
                if "organization"
                in {graph_entities[edge[end]]["kind"] for end in ("from_entity_id", "to_entity_id")}
            }
            edges = places or edges
        for edge in list(edges.values())[:MAX_EDGES]:
            backing = selected_by_id.get(edge["evidence_id"])
            if backing is None:
                continue
            value = (
                f"{graph_entities[edge['from_entity_id']]['name']} — {edge['predicate']} → "
                f"{graph_entities[edge['to_entity_id']]['name']}"
            )
            candidates.append(
                evidence(
                    kind="relationship",
                    path=f"relationship/{edge['id']}@{edge['revision']}",
                    revision=edge["revision"],
                    entity_id=edge["from_entity_id"],
                    field="relation." + edge["predicate"],
                    value=value,
                    source=f"memory:{edge['evidence_id']}@{edge['evidence_revision']}",
                    belief="known",
                    sensitivity=edge["sensitivity"],
                    confidence=backing["confidence"],
                    observed_at=edge["updated_at"],
                    score=0.95,
                    reasons=["relationship", "alias"],
                )
            )
        for item_id in subjects:
            item = entities[item_id]
            if ("name" in facets or intent == "profile") and not any(
                (request.as_of, request.known_at, request.since, request.until)
            ):
                has_name_value = any(
                    candidate.kind == "memory_value"
                    and candidate.purpose == "answer"
                    and field_facet(candidate.field) == "name"
                    and candidate.entity_id in {item_id, None}
                    for candidate in candidates
                )
                candidates.append(
                    evidence(
                        kind="entity_label",
                        path=f"identity/{item_id}@{item['revision']}",
                        revision=item["revision"],
                        entity_id=item_id,
                        field="entity.label",
                        value=item["name"],
                        source="manual",
                        belief="known",
                        sensitivity=item["sensitivity"],
                        observed_at=item["updated_at"],
                        score=0.8,
                        reasons=["alias"],
                        purpose="context" if has_name_value else "answer",
                    )
                )
        # Untimed/unbound documents cannot establish historical or owner-specific facts.
        if (
            request.include_documents
            and not scoped
            and not any((request.as_of, request.known_at, request.since, request.until))
        ):
            for namespace, knowledge in self.documents.items():
                for match in knowledge.search(request.question, limit=request.limit):
                    candidates.append(
                        evidence(
                            kind="document_excerpt",
                            path=f"{namespace}/knowledge/{match.document.path}",
                            field="source.excerpt",
                            value=match.excerpt,
                            source=namespace + "/knowledge",
                            belief="known",
                            sensitivity="public" if namespace == "public" else "private",
                            score=match.score,
                            reasons=["lexical"],
                        )
                    )
        candidates = list({item.id: item for item in candidates}.values())
        if request.minimum_confidence is not None:
            candidates = [
                item
                for item in candidates
                if item.confidence is not None and item.confidence >= request.minimum_confidence
            ]
        trace.append(dict(stage="retrieve", outcome="completed", count=len(candidates)))
        groups = {}
        owner_entity = owner
        for item in candidates:
            if item.kind == "memory_value" and item.purpose == "answer" and item.belief == "known":
                groups.setdefault(
                    (
                        owner_entity
                        if item.entity_id is None and scoped and subjects == [owner_entity]
                        else item.entity_id,
                        field_facet(item.field) or canonical_alias(item.field),
                        item.occurred_at,
                    ),
                    [],
                ).append(item)
        disputed = set().union(
            *(
                conflicting_intervals(group)
                for key, group in groups.items()
                if key[1] not in {"project", "goals"}
            )
        )
        if disputed:
            candidates = [
                evidence(**{**item.model_dump(exclude={"id"}), "belief": "disputed"})
                if item.id in disputed
                else item
                for item in candidates
            ]
        # A historical/expired version of the same field is context, not an
        # unresolved current fact, when an eligible known value already answers it.
        known_fields = {
            (item.entity_id, canonical_alias(item.field))
            for item in candidates
            if item.purpose == "answer" and item.belief == "known"
        }
        candidates = [
            item.model_copy(update={"purpose": "context"})
            if item.belief in {"outdated", "unknown"}
            and (item.entity_id, canonical_alias(item.field)) in known_fields
            else item
            for item in candidates
        ]
        trace.append(dict(stage="conflicts", outcome="completed", count=len(disputed)))
        # Among equally relevant episodes the most recent comes first and is kept first.
        candidates.sort(
            key=lambda item: (
                item.purpose != "answer",
                item.belief != "known",
                -item.score,
                -(utc(item.occurred_at).timestamp() if item.occurred_at else float("-inf")),
                item.path,
            )
        )
        # Reserve two eligible presentation preferences, but never call them factual support.
        style = [item for item in candidates if item.purpose == "presentation"][:2]
        primary = [item for item in candidates if item.purpose == "answer"]
        context = [item for item in candidates if item.purpose == "context"]
        chosen, used = [], 0
        for item in primary[:1] + style[: max(0, request.limit - 1)] + primary[1:] + context:
            record = context_record(item)
            cost = len(record) + (2 if chosen else 0)
            if len(chosen) >= request.limit or used + cost > request.max_context_chars:
                continue
            chosen.append(item)
            used += cost
        trace.append(dict(stage="budget", outcome="completed", count=len(chosen)))
        answered = [item for item in chosen if item.purpose == "answer"]
        known = any(item.belief == "known" for item in answered)
        unsure = any(item.belief != "known" for item in answered)
        status = (
            "partial"
            if known and unsure
            else "known"
            if known
            else "disputed"
            if any(item.belief == "disputed" for item in answered)
            else "outdated"
            if any(item.belief == "outdated" for item in answered)
            else "inferred"
            if any(item.belief == "inferred" for item in answered)
            else "unknown"
        )
        return RetrievalResult(
            intent=intent,
            status=status,
            evidence=chosen,
            entities=subjects,
            context_chars=used,
            trace=trace,
            unlinked=sorted(unlinked)[:MAX_UNLINKED],
        )
