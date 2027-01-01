"""Local memory lifecycle and retrieval, usable without an HTTP server or model provider."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unicodedata
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from .agency_schema import extend_agency
from .chat_memory import ChatCapture, Proposal, propose
from .chat_recall import rank_chat
from .control_schema import extend_control
from .identity_schema import extend_identity, extend_records, records
from .knowledge import RECORD_MATCHING, Document, Match, TermMatching
from .memory_models import Confirm, DeleteMemory, EditEntry, Entry, RestoreMemory, TemporalQuery
from .memory_time import active_at, iso, overlaps, utc
from .text import normalized_tokens

# 9: version 8 databases made before `source_lineage` existed run the idempotent migration
# again, which creates it.
# 10: no table changed. A disclosure policy can now list the "question" namespace, which
# an older application cannot read, so it must refuse the database instead of failing on it.
_SCHEMA_VERSION = 10
_MAX_MATCHES = 20
_MAX_PREFERENCE_MATCHES = 5
_RECORD_COLUMNS = (
    "id,kind,key,content,source,status,created_at,updated_at,revision,superseded_by,sensitivity,"
    "entity_id,confidence,belief,valid_from,valid_until,occurred_at,owner_id,category"
)


def memory_digest(
    kind: str,
    key: str,
    content: str,
    *,
    entity_id=None,
    occurred_at=None,
    valid_from=None,
    valid_until=None,
) -> str:
    """Exact normalized identity, not a semantic-equivalence or truth judgement."""
    values = [
        unicodedata.normalize("NFC", value.strip().replace("\r\n", "\n"))
        for value in (kind, key, content)
    ]
    qualifiers = [entity_id, iso(occurred_at), iso(valid_from), iso(valid_until)]
    if any(value is not None for value in qualifiers):
        values.append(qualifiers)
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()


def turn_quote_digest(source: str, content: str) -> str:
    return memory_digest("owner-turn-quote", source, content)


def record_digest(item):
    return memory_digest(
        item["kind"],
        item["key"],
        item["content"],
        **{
            field: item.get(field)
            for field in ("entity_id", "occurred_at", "valid_from", "valid_until")
        },
    )


class MemoryError(Exception):
    """Domain failure; transports decide how to expose it to their callers."""


class MemoryNotFound(MemoryError):
    pass


class MemoryPermissionDenied(MemoryError):
    pass


class MemoryInputError(MemoryError):
    pass


class MemoryConflict(MemoryError):
    def __init__(self, message: str, *, conflicts: dict[str, int] | None = None):
        super().__init__(message)
        self.conflicts = conflicts


class Store:
    def __init__(self, directory: str):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / "twin.sqlite3"
        if self.path.is_symlink():
            raise ValueError("Database must not be a symbolic link")
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > _SCHEMA_VERSION:
                raise ValueError("Memory database schema is newer than this application")
            if version < _SCHEMA_VERSION:
                # Recheck after taking the lock: another worker may have migrated it.
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version > _SCHEMA_VERSION:
                    raise ValueError("Memory database schema is newer than this application")
                if version < _SCHEMA_VERSION:
                    self._migrate(db)
                    db.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")
        self.path.chmod(0o600)

    @staticmethod
    def _migrate(db):
        # Keep only the known legacy state; never fabricate pre-migration history.
        db.execute("""
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL,
                content TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 1, superseded_by TEXT,
                sensitivity TEXT NOT NULL DEFAULT 'private'
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS turns (
                id TEXT PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(entries)")}
        if "revision" not in columns:
            db.execute("ALTER TABLE entries ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
        if "superseded_by" not in columns:
            db.execute("ALTER TABLE entries ADD COLUMN superseded_by TEXT")
        if "sensitivity" not in columns:
            db.execute("ALTER TABLE entries ADD COLUMN sensitivity TEXT NOT NULL DEFAULT 'private'")
        db.execute("""
            CREATE TABLE IF NOT EXISTS revisions (
                id TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
                content TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                revision INTEGER NOT NULL, superseded_by TEXT, change TEXT NOT NULL,
                sensitivity TEXT NOT NULL DEFAULT 'private',
                PRIMARY KEY (id, revision)
            )
        """)
        if "sensitivity" not in {row["name"] for row in db.execute("PRAGMA table_info(revisions)")}:
            db.execute(
                "ALTER TABLE revisions ADD COLUMN sensitivity TEXT NOT NULL DEFAULT 'private'"
            )
        extend_records(db)
        columns = ",".join(f"e.{column}" for column in _RECORD_COLUMNS.split(","))
        db.execute(f"""
            INSERT INTO revisions ({_RECORD_COLUMNS},change)
            SELECT {columns}, 'baseline' FROM entries e
            WHERE NOT EXISTS (SELECT 1 FROM revisions r WHERE r.id=e.id)
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS memory_digests (
                memory_id TEXT PRIMARY KEY, digest TEXT NOT NULL
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS memory_digest_lookup ON memory_digests(digest)")
        db.executemany(
            "INSERT OR REPLACE INTO memory_digests VALUES (?,?)",
            [(row["id"], record_digest(dict(row))) for row in db.execute("SELECT * FROM entries")],
        )
        db.execute("""
            CREATE TABLE IF NOT EXISTS forgotten (
                digest TEXT PRIMARY KEY, forgotten_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS sources (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
                sensitivity TEXT NOT NULL, approved INTEGER NOT NULL,
                revision INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS ingestion_runs (
                id TEXT PRIMARY KEY, replay_key TEXT UNIQUE NOT NULL, run_json TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS origins (
                id TEXT PRIMARY KEY, memory_id TEXT NOT NULL, memory_revision INTEGER NOT NULL,
                source_id TEXT NOT NULL, source_revision INTEGER NOT NULL,
                document_hash TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
                excerpt TEXT NOT NULL, run_id TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (memory_id,source_id,document_hash,start,end)
            )
        """)
        extend_identity(db)
        extend_agency(db)
        extend_control(db)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row

        def compare_keys(left, right):
            left, right = (unicodedata.normalize("NFC", value) for value in (left, right))
            return (left > right) - (left < right)

        db.create_collation("NFC", compare_keys)
        db.execute("PRAGMA secure_delete=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def entries(self, include_superseded: bool = False):
        with self.connect() as db:
            query = "SELECT * FROM entries"
            if not include_superseded:
                query += " WHERE status!='superseded'"
            return [dict(r) for r in db.execute(query + " ORDER BY rowid")]

    @property
    def owner_id(self):
        with self.connect() as db:
            return db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]

    @staticmethod
    def _entity(db, entity_id):
        if entity_id is None:
            return None
        row = db.execute("SELECT data_json FROM entities WHERE id=?", (entity_id,)).fetchone()
        if not row:
            raise MemoryNotFound("Entity not found")
        entity = json.loads(row[0])
        if entity["status"] != "confirmed":
            raise MemoryConflict("Entity must be confirmed before linking memory")
        owner = db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]
        if entity["owner_id"] != owner:
            raise MemoryPermissionDenied("Entity belongs to another workspace owner")
        return entity

    @staticmethod
    def _conflicts(db, item):
        return {
            row["id"]: row["revision"]
            for row in db.execute(
                "SELECT * FROM entries WHERE kind=? AND key=? COLLATE NFC "
                "AND entity_id IS ? AND status='confirmed' AND id!=?",
                (item["kind"], item["key"], item.get("entity_id"), item["id"]),
            )
            if overlaps(dict(row), item)
        }

    def export(self):
        # An explicit read transaction pins all tables to the same SQLite snapshot.
        with self.connect() as db:
            db.execute("BEGIN")
            entries = [
                dict(r) for r in db.execute(f"SELECT {_RECORD_COLUMNS} FROM entries ORDER BY rowid")
            ]
            turns = [dict(r) for r in db.execute("SELECT * FROM turns ORDER BY rowid")]
            revisions = [dict(r) for r in db.execute("SELECT * FROM revisions ORDER BY rowid")]
            sources = [
                {**dict(r), "approved": bool(r["approved"])}
                for r in db.execute("SELECT * FROM sources ORDER BY rowid")
            ]
            runs = [
                json.loads(r[0])
                for r in db.execute("SELECT run_json FROM ingestion_runs ORDER BY rowid")
            ]
            origins = [dict(r) for r in db.execute("SELECT * FROM origins ORDER BY rowid")]
            forgotten = [dict(r) for r in db.execute("SELECT * FROM forgotten ORDER BY rowid")]
            owner_id = db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]
            owner_entity = db.execute(
                "SELECT value FROM workspace WHERE key='owner_entity_id'"
            ).fetchone()
            entities = records(db, "entities")
            entity_revisions = records(db, "entities_revisions")
            relationships = records(db, "relationships")
            relationship_revisions = records(db, "relationships_revisions")
            retention_policy = {
                "revision": int(
                    db.execute(
                        "SELECT value FROM workspace WHERE key='retention_revision'"
                    ).fetchone()[0]
                ),
                "policy": json.loads(
                    db.execute(
                        "SELECT value FROM workspace WHERE key='retention_policy'"
                    ).fetchone()[0]
                ),
            }
            retention_plans = records(db, "retention_plans")
            permissions = [
                json.loads(row[0])
                for row in db.execute("SELECT data_json FROM tool_permissions ORDER BY name")
            ]
            plans = records(db, "action_plans")
            tasks = records(db, "tasks")
            notes = records(db, "notes")
            events = records(db, "action_events")
            from .learning_policy import settings as learning_settings

            learning_policy = learning_settings(db)
            consolidation_plans = records(db, "consolidation_plans")
            audit_events = records(db, "audit_events")
            import_archives = records(db, "import_archives")
            replay_keys = [
                dict(run_id=row[0], key=row[1])
                for row in db.execute("SELECT id,replay_key FROM ingestion_runs ORDER BY rowid")
            ]
            from .disclosure import settings as disclosure_settings

            disclosure_policy = disclosure_settings(db)
            from .equivalence import settings as equivalence_settings

            term_equivalents = equivalence_settings(db)
        return {
            "version": 10,
            "owner_id": owner_id,
            "owner_entity_id": owner_entity[0] if owner_entity else None,
            "entries": entries,
            "history": turns,
            "revisions": revisions,
            "sources": sources,
            "ingestion_runs": runs,
            "origins": origins,
            "forgotten": forgotten,
            "entities": entities,
            "entity_revisions": entity_revisions,
            "relationships": relationships,
            "relationship_revisions": relationship_revisions,
            "retention_policy": retention_policy,
            "retention_plans": retention_plans,
            "tool_permissions": permissions,
            "action_plans": plans,
            "tasks": tasks,
            "notes": notes,
            "action_events": events,
            "learning_policy": learning_policy,
            "consolidation_plans": consolidation_plans,
            "audit_events": audit_events,
            "import_archives": import_archives,
            "ingestion_replay_keys": replay_keys,
            "disclosure_policy": disclosure_policy,
            "term_equivalents": term_equivalents,
        }

    @staticmethod
    def _snapshot(db, entry_id: str, change: str):
        db.execute(
            f"INSERT INTO revisions ({_RECORD_COLUMNS},change) "
            f"SELECT {_RECORD_COLUMNS},? FROM entries WHERE id=?",
            (change, entry_id),
        )

    @staticmethod
    def _reviewable(db, entry_id: str, expected_revision: int | None):
        item = db.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
        if not item:
            raise MemoryNotFound("Memory not found")
        if item["status"] == "superseded":
            raise MemoryConflict("Superseded memories are read-only; create a new candidate")
        if expected_revision is not None and item["revision"] != expected_revision:
            raise MemoryConflict("Memory changed; refresh before reviewing")
        return item

    def revisions(self, entry_id: str):
        with self.connect() as db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM entries WHERE id=?", (entry_id,)).fetchone():
                raise MemoryNotFound("Memory not found")
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM revisions WHERE id=? ORDER BY revision", (entry_id,)
                )
            ]

    def _insert(self, db, entry: Entry, source: str):
        now = datetime.now(UTC).isoformat()
        entity = self._entity(db, entry.entity_id)
        sensitivity = max(
            (entry.sensitivity, entity["sensitivity"] if entity else "public"),
            key={"public": 0, "private": 1, "sensitive": 2}.__getitem__,
        )
        item = dict(
            id=uuid4().hex,
            kind=entry.kind,
            key=entry.key,
            content=entry.content,
            source=source,
            status="pending",
            created_at=now,
            updated_at=now,
            revision=1,
            superseded_by=None,
            sensitivity=sensitivity,
            entity_id=entry.entity_id,
            confidence=entry.confidence,
            belief=entry.belief,
            valid_from=iso(entry.valid_from),
            valid_until=iso(entry.valid_until),
            occurred_at=iso(entry.occurred_at),
            owner_id=db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0],
            category="episodic"
            if entry.kind in {"event", "decision"}
            else "preference"
            if entry.kind == "preference"
            else "semantic",
        )
        db.execute(
            f"INSERT INTO entries ({_RECORD_COLUMNS}) VALUES "
            "(:id,:kind,:key,:content,:source,:status,"
            ":created_at,:updated_at,:revision,:superseded_by,:sensitivity,"
            ":entity_id,:confidence,:belief,:valid_from,:valid_until,:occurred_at,:owner_id,:category)",
            item,
        )
        self._snapshot(db, item["id"], "created")
        db.execute(
            "INSERT INTO memory_digests VALUES (?,?)",
            (item["id"], record_digest(item)),
        )
        return item

    def add(self, entry: Entry, source: str = "manual"):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._insert(db, entry, source)

    def restore(self, entry_id: str, revision: int, expected_revision: int | None = None):
        RestoreMemory(revision=revision, expected_revision=expected_revision)
        # Restoring is a new proposal, never an implicit reactivation of old evidence.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
            if not current:
                raise MemoryNotFound("Memory not found")
            if expected_revision is not None and current["revision"] != expected_revision:
                raise MemoryConflict("Memory changed; refresh before restoring")
            item = db.execute(
                "SELECT * FROM revisions WHERE id=? AND revision=?", (entry_id, revision)
            ).fetchone()
            if not item:
                raise MemoryNotFound("Memory revision not found")
            entry = Entry(
                kind=item["kind"],
                key=item["key"],
                content=item["content"],
                sensitivity=max(
                    (current["sensitivity"], item["sensitivity"]),
                    key={"public": 0, "private": 1, "sensitive": 2}.__getitem__,
                ),
                **{
                    field: item[field]
                    for field in (
                        "entity_id",
                        "confidence",
                        "belief",
                        "valid_from",
                        "valid_until",
                        "occurred_at",
                    )
                },
            )
            return self._insert(db, entry, source=f"memory:{entry_id}@{revision}")

    def edit(self, entry_id: str, entry: Entry, expected_revision: int | None = None):
        EditEntry(
            kind=entry.kind,
            key=entry.key,
            content=entry.content,
            expected_revision=expected_revision,
        )
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            item = self._reviewable(db, entry_id, expected_revision)
            data = {field: item[field] for field in Entry.model_fields}
            data.update(
                {
                    field: getattr(entry, field)
                    for field in Entry.model_fields
                    if field in entry.model_fields_set
                }
            )
            # Core callers may deliberately change kind/content; defaults aren't a request
            # to erase metadata that an older client does not understand.
            data.update(kind=entry.kind, key=entry.key, content=entry.content)
            try:
                checked = Entry.model_validate(data)
            except ValidationError:
                raise MemoryInputError(
                    "Edited metadata is incompatible; explicitly clear conflicting time fields"
                ) from None
            entity = self._entity(db, checked.entity_id)
            data = checked.model_dump(mode="json")
            data["sensitivity"] = max(
                (checked.sensitivity, entity["sensitivity"] if entity else "public"),
                key={"public": 0, "private": 1, "sensitive": 2}.__getitem__,
            )
            for field in ("valid_from", "valid_until", "occurred_at"):
                data[field] = iso(getattr(checked, field))
            data.update(
                id=entry_id,
                updated_at=datetime.now(UTC).isoformat(),
                category="episodic"
                if checked.kind in {"event", "decision"}
                else "preference"
                if checked.kind == "preference"
                else "semantic",
            )
            db.execute(
                "UPDATE entries SET kind=:kind,key=:key,content=:content,source='manual',"
                "status='pending',"
                "updated_at=:updated_at,revision=revision+1,sensitivity=:sensitivity,entity_id=:entity_id,"
                "confidence=:confidence,belief=:belief,valid_from=:valid_from,valid_until=:valid_until,"
                "occurred_at=:occurred_at,category=:category WHERE id=:id",
                data,
            )
            self._snapshot(db, entry_id, "edited")
            db.execute(
                "UPDATE memory_digests SET digest=? WHERE memory_id=?",
                (record_digest(data), entry_id),
            )
        return {"status": "pending", "revision": item["revision"] + 1}

    def confirm(
        self,
        entry_id: str,
        replace_ids: list[str],
        expected_revision: int | None = None,
        replace_revisions: dict[str, int] | None = None,
    ):
        Confirm(
            replace_ids=replace_ids,
            expected_revision=expected_revision,
            replace_revisions=replace_revisions,
        )
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            item = self._reviewable(db, entry_id, expected_revision)
            entity = self._entity(db, item["entity_id"])
            from .learning_policy import matches_prefix
            from .learning_policy import settings as learning_settings

            policy = learning_settings(db)["policy"]
            labels = {item["sensitivity"], entity["sensitivity"] if entity else "public"}
            strict = set(policy["require_revision_labels"])
            strict_review = bool(labels & strict) or matches_prefix(
                item["key"], policy["require_revision_key_prefixes"]
            )
            conflict_revisions = self._conflicts(db, dict(item))
            conflicts = list(conflict_revisions)
            # What this confirmation replaces is reviewed as strictly as what it confirms:
            # the conflicting memories, and this record's own last confirmed value, which an
            # edit may have relabelled.
            replaced = {
                row[0]
                for row in db.execute(
                    "SELECT sensitivity FROM entries WHERE id IN "
                    f"({','.join('?' for _ in conflicts)})",
                    conflicts,
                )
            } | {
                row[0]
                for row in db.execute(
                    "SELECT sensitivity FROM revisions WHERE id=? AND status='confirmed' "
                    "ORDER BY revision DESC LIMIT 1",
                    (entry_id,),
                )
            }
            strict_replacement = not strict_review and bool(replaced & strict)
            if strict_review and expected_revision is None:
                raise MemoryPermissionDenied("Learning policy requires revision-bound owner review")
            if strict_review and conflicts and replace_revisions is None:
                raise MemoryPermissionDenied(
                    "Learning policy requires revision-bound replacement review"
                )
            if strict_replacement and set(conflicts) == set(replace_ids):
                # A client that has not seen the conflicts yet still gets them, below.
                if expected_revision is None:
                    raise MemoryPermissionDenied(
                        "Learning policy requires revision-bound owner review"
                    )
                if conflicts and replace_revisions is None:
                    raise MemoryPermissionDenied(
                        "Learning policy requires revision-bound replacement review"
                    )
            if set(conflicts) != set(replace_ids):
                raise MemoryConflict(
                    "Confirm replacement of conflicting memories", conflicts=conflict_revisions
                )
            if replace_revisions is not None and replace_revisions != conflict_revisions:
                raise MemoryConflict("Conflicting memories changed; refresh before replacing")
            # Repeating a successful confirmation does not fabricate another revision.
            if item["status"] == "confirmed":
                return {"status": "confirmed", "revision": item["revision"]}
            now = datetime.now(UTC).isoformat()
            for old_id in conflicts:
                db.execute(
                    "UPDATE entries SET status='superseded',superseded_by=?,updated_at=?,"
                    "revision=revision+1 WHERE id=?",
                    (entry_id, now, old_id),
                )
                self._snapshot(db, old_id, "superseded")
            db.execute(
                "UPDATE entries SET status='confirmed',updated_at=?,revision=revision+1 WHERE id=?",
                (now, entry_id),
            )
            self._snapshot(db, entry_id, "confirmed")
        return {"status": "confirmed", "revision": item["revision"] + 1}

    def delete(self, entry_id: str, expected_revision: int | None = None):
        DeleteMemory(expected_revision=expected_revision)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if expected_revision is not None:
                item = db.execute("SELECT revision FROM entries WHERE id=?", (entry_id,)).fetchone()
                if not item:
                    raise MemoryNotFound("Memory not found")
                if item["revision"] != expected_revision:
                    raise MemoryConflict("Memory changed; refresh before deleting")
            self._delete(db, entry_id, forget_text=True)
        return {"deleted": True}

    @staticmethod
    def _delete(db, entry_id, *, forget_text=False):
        """Remove a memory. `forget_text` is the owner forgetting what it says.

        Retention and entity deletion remove a record without the owner having forgotten
        its text, so they keep only the exact digest.
        """
        now = datetime.now(UTC).isoformat()
        for row in db.execute("SELECT * FROM revisions WHERE id=?", (entry_id,)).fetchall():
            digests = [record_digest(dict(row))]
            if forget_text:
                # Without its dates, so the same text about the same subject is not learned
                # again for another period.
                digests.append(
                    memory_digest(
                        row["kind"], row["key"], row["content"], entity_id=row["entity_id"]
                    )
                )
            for digest in digests:
                db.execute("INSERT OR REPLACE INTO forgotten VALUES (?,?)", (digest, now))
            if row["source"].startswith("turn:"):
                db.execute(
                    "INSERT OR REPLACE INTO forgotten VALUES (?,?)",
                    (turn_quote_digest(row["source"], row["content"]), now),
                )
        # A copy restored from this memory keeps which sources it came from, by id only, so
        # erasing a source with its memories still finds the copy once this memory is gone.
        parents = {}
        for row in db.execute("SELECT id,source FROM revisions"):
            if row["source"].startswith("memory:"):
                parent, _, revision = row["source"][7:].rpartition("@")
                if revision.isdecimal() and parent != row["id"]:
                    parents.setdefault(row["id"], set()).add(parent)
        children = [item for item, above in parents.items() if entry_id in above]
        if children:
            sources, seen, queue = set(), set(), [entry_id]
            while queue:
                item = queue.pop()
                if item in seen:
                    continue
                seen.add(item)
                queue.extend(parents.get(item, ()))
                for table in ("origins", "source_lineage"):
                    sources.update(
                        row[0]
                        for row in db.execute(
                            f"SELECT source_id FROM {table} WHERE memory_id=?", (item,)
                        )
                    )
                sources.update(
                    row[0][7:]
                    for row in db.execute(
                        "SELECT source FROM revisions WHERE id=? AND substr(source,1,7)='source:'",
                        (item,),
                    )
                )
            db.executemany(
                "INSERT OR IGNORE INTO source_lineage VALUES (?,?)",
                [(child, source) for child in children for source in sources],
            )
        db.execute("DELETE FROM source_lineage WHERE memory_id=?", (entry_id,))
        db.execute("DELETE FROM origins WHERE memory_id=?", (entry_id,))
        db.execute("DELETE FROM memory_digests WHERE memory_id=?", (entry_id,))
        db.execute("DELETE FROM revisions WHERE id=?", (entry_id,))
        db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
        for relation in records(db, "relationships"):
            if relation["evidence_id"] == entry_id:
                db.execute("DELETE FROM relationships_revisions WHERE id=?", (relation["id"],))
                db.execute("DELETE FROM relationships WHERE id=?", (relation["id"],))

    def history(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM turns ORDER BY rowid DESC LIMIT 100").fetchall()
            return [dict(r) for r in reversed(rows)]

    def clear_history(self):
        with self.connect() as db:
            db.execute("DELETE FROM turns")
        return {"deleted": True}

    def _chat_subjects(self, db, project_id, allow_sensitive):
        owner = db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]
        binding = db.execute("SELECT value FROM workspace WHERE key='owner_entity_id'").fetchone()
        project = self._entity(db, project_id)
        if project and project["kind"] != "project":
            raise MemoryInputError("Chat scope must be a confirmed project")
        if project and project["sensitivity"] == "sensitive" and not allow_sensitive:
            raise MemoryPermissionDenied("Sensitive project requires explicit opt-in")
        return owner, binding[0] if binding else None

    def _capture_turn(self, db, turn_id, candidate):
        from .learning_policy import matches_prefix, settings

        policy = settings(db)["policy"]
        if "conversation" not in policy["source_kinds"] or matches_prefix(
            candidate.key, policy["blocked_key_prefixes"]
        ):
            raise MemoryPermissionDenied("Conversation learning is disabled for this field")
        entry_data = candidate.model_dump()
        entity = self._entity(db, candidate.entity_id)
        label = {"public": 0, "private": 1, "sensitive": 2}
        minimum_label = max(
            label[candidate.sensitivity], label[entity["sensitivity"]] if entity else 0, 1
        )
        candidate = candidate.model_copy(
            update={"sensitivity": "sensitive" if minimum_label == 2 else "private"}
        )
        if candidate.sensitivity not in policy["labels"]:
            raise MemoryPermissionDenied("Learning label is disabled")
        digest = record_digest(entry_data)
        if db.execute(
            "SELECT 1 FROM forgotten WHERE digest IN (?, ?)",
            (digest, turn_quote_digest(f"turn:{turn_id}", candidate.content)),
        ).fetchone():
            return ChatCapture(turn_id=turn_id, outcome="forgotten")
        rows = db.execute(
            "SELECT e.id,e.status,e.sensitivity FROM memory_digests d "
            "JOIN entries e ON d.memory_id=e.id WHERE d.digest=? ORDER BY e.rowid",
            (digest,),
        ).fetchall()
        for row in rows:
            if row["status"] != "superseded" and label[row["sensitivity"]] >= minimum_label:
                return ChatCapture(turn_id=turn_id, memory_id=row["id"], outcome="existing")
        if any(row["status"] == "superseded" for row in rows):
            return ChatCapture(turn_id=turn_id, outcome="superseded")
        item = self._insert(db, candidate, source=f"turn:{turn_id}")
        return ChatCapture(turn_id=turn_id, memory_id=item["id"], outcome="created")

    def capture_turn(self, turn_id: str, candidate: Entry):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            turn = db.execute(
                "SELECT content FROM turns WHERE id=? AND role='user'", (turn_id,)
            ).fetchone()
            if not turn:
                raise MemoryNotFound("Owner chat turn not found")
            if candidate.content not in turn["content"]:
                raise MemoryInputError("Candidate must quote the owner turn exactly")
            self._chat_subjects(db, candidate.entity_id, candidate.sensitivity == "sensitive")
            return self._capture_turn(db, turn_id, candidate)

    def save_chat(
        self,
        question: str,
        answer: str,
        *,
        expected_owner_id: str | None = None,
        project_id: str | None = None,
        allow_sensitive: bool = False,
        proposal: Proposal | None = None,
    ):
        proposal = proposal or propose(question, suggest=False, project_id=project_id)
        turn_id = uuid4().hex
        # The source turn, candidate and initial snapshot succeed together.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            owner, _ = self._chat_subjects(db, project_id, allow_sensitive)
            if expected_owner_id is not None and owner != expected_owner_id:
                raise MemoryConflict("Workspace changed during chat; discarded stale result")
            candidate = proposal.entry
            if candidate is not None and (
                candidate.entity_id != project_id or candidate.content not in question
            ):
                raise MemoryInputError("Chat proposal must quote its exact scoped owner turn")
            now = datetime.now(UTC).isoformat()
            assistant_id = uuid4().hex
            db.executemany(
                "INSERT INTO turns VALUES (?,?,?,?)",
                [(turn_id, "user", question, now), (assistant_id, "assistant", answer, now)],
            )
            capture = None
            if candidate is not None:
                capture = self._capture_turn(db, turn_id, candidate)
            elif proposal.explicit:
                capture = ChatCapture(turn_id=turn_id, outcome="ignored")
            if proposal.explicit:
                answer = {
                    "created": "Memory candidate saved for your review.",
                    "existing": "This memory is already recorded.",
                    "superseded": "This value was superseded; review its history to restore it.",
                    "forgotten": "This forgotten value was not restored.",
                    "ignored": (
                        "Use Remember: <kind> <key> = <value> or Correct: <kind> <key> = <value>."
                    ),
                }[capture.outcome]
                db.execute("UPDATE turns SET content=? WHERE id=?", (answer, assistant_id))
            return answer, capture

    @staticmethod
    def blocked_sources(db) -> set[str]:
        """Include copied/restored evidence descended from revoked sources."""
        return {
            row[0]
            for row in db.execute("""
            WITH RECURSIVE blocked(id) AS (
                SELECT memory_id FROM (
                    SELECT memory_id,source_id FROM origins
                    UNION SELECT memory_id,source_id FROM source_lineage
                ) l LEFT JOIN sources s ON l.source_id=s.id
                WHERE s.id IS NULL OR s.approved=0
                UNION SELECT r.id FROM revisions r LEFT JOIN sources s
                  ON s.id=substr(r.source,8)
                  WHERE r.source LIKE 'source:%' AND (s.id IS NULL OR s.approved=0)
                UNION SELECT r.id FROM revisions r WHERE r.source LIKE 'task:%'
                  AND NOT EXISTS (SELECT 1 FROM tasks t WHERE
                    r.source='task:'||t.id||'@'||json_extract(t.data_json,'$.revision')
                    AND json_extract(t.data_json,'$.status')='completed')
                UNION SELECT r.id FROM revisions r JOIN blocked b
                  ON substr(r.source,1,length(b.id)+8)='memory:'||b.id||'@'
            ) SELECT id FROM blocked
        """)
        }

    def select(
        self,
        query: TemporalQuery,
        *,
        chat_scope: bool = False,
        adaptive_kinds: tuple[str, ...] | None = None,
        snapshot: sqlite3.Connection | None = None,
    ):
        now = datetime.now(UTC)
        as_of, known_at = utc(query.as_of) or now, utc(query.known_at) or now
        # Two views of one atlas must see the same owner, revocations and revisions.
        with self.connect() if snapshot is None else nullcontext(snapshot) as db:
            if snapshot is None:
                db.execute("BEGIN")
            sql = "SELECT * FROM entries"
            denied = set()
            if adaptive_kinds is not None:
                sql += " WHERE kind IN (" + ",".join("?" for _ in adaptive_kinds) + ")"
                # Adaptive recall additionally honors revoked learning sources across restores.
                denied = self.blocked_sources(db)
            current = {
                row["id"]: dict(row)
                for row in db.execute(sql + " ORDER BY rowid", adaptive_kinds or ())
                if row["id"] not in denied
            }
            if chat_scope:
                owner_id, owner_entity = self._chat_subjects(
                    db, query.entity_id, query.allow_sensitive
                )
            else:
                owner_id = db.execute(
                    "SELECT value FROM workspace WHERE key='owner_id'"
                ).fetchone()[0]
                owner_entity = None
            entities = {item["id"]: item for item in records(db, "entities")}
            if query.known_at is None:
                chosen = current
            else:
                chosen = {}
                for row in db.execute("SELECT * FROM revisions ORDER BY id,revision DESC"):
                    if (
                        row["id"] not in chosen
                        and row["id"] in current
                        and utc(row["updated_at"]) <= known_at
                    ):
                        chosen[row["id"]] = dict(row)
        selected = []
        for raw in chosen.values():
            item = {field: raw[field] for field in _RECORD_COLUMNS.split(",")}
            if adaptive_kinds is not None and (
                item["kind"] not in adaptive_kinds
                or current[item["id"]]["entity_id"] != item["entity_id"]
            ):
                continue
            if item["status"] != "confirmed" or item["owner_id"] != owner_id:
                continue
            if chat_scope:
                if item["entity_id"] not in {None, owner_entity, query.entity_id}:
                    continue
            elif query.entity_id is not None and item["entity_id"] != query.entity_id:
                if item["entity_id"] is not None or item["kind"] != "preference":
                    continue
            entity = entities.get(item["entity_id"]) if item["entity_id"] else None
            current_entity = entities.get(current[item["id"]]["entity_id"])
            if item["entity_id"] and (
                not entity or entity["status"] != "confirmed" or entity["owner_id"] != owner_id
            ):
                continue
            sensitivity = max(
                (
                    item["sensitivity"],
                    current[item["id"]]["sensitivity"],
                    entity["sensitivity"] if entity else "public",
                    current_entity["sensitivity"] if current_entity else "public",
                ),
                key={"public": 0, "private": 1, "sensitive": 2}.__getitem__,
            )
            if sensitivity == "sensitive" and not query.allow_sensitive:
                continue
            belief = item["belief"]
            if not active_at(item, as_of):
                belief = (
                    "outdated"
                    if utc(item["valid_until"]) is not None and utc(item["valid_until"]) <= as_of
                    else "unknown"
                )
            if belief != "known" and not query.include_uncertain:
                continue
            selected.append(
                dict(
                    record=item,
                    effective_belief=belief,
                    effective_sensitivity=sensitivity,
                    historical=query.known_at is not None,
                )
            )
        return selected

    def context(
        self,
        question: str,
        *,
        allow_sensitive: bool = False,
        as_of=None,
        known_at=None,
        entity_id=None,
    ):
        if type(allow_sensitive) is not bool:
            raise MemoryInputError("Sensitive disclosure requires an explicit boolean")
        items = self.select(
            TemporalQuery(
                allow_sensitive=allow_sensitive, as_of=as_of, known_at=known_at, entity_id=entity_id
            )
        )
        return self._rank_context(question, items)

    def chat_recall(
        self,
        question,
        *,
        project_id=None,
        allow_sensitive=False,
        use_memory=True,
        matching: TermMatching = RECORD_MATCHING,
        uncertain: bool = False,
    ):
        """Rank the confirmed records chat may use as fact for a question.

        ``uncertain=True`` ranks the records it leaves out instead: disputed, inferred,
        outdated or not yet valid. They explain an abstention and are never context.
        """
        items = self.select(
            TemporalQuery(
                entity_id=project_id, allow_sensitive=allow_sensitive, include_uncertain=uncertain
            ),
            chat_scope=True,
        )
        if uncertain:
            items = [item for item in items if item["effective_belief"] != "known"]
        # Active project preferences override same-key defaults without editing them.
        project_keys = {
            unicodedata.normalize("NFC", item["record"]["key"])
            for item in items
            if project_id is not None
            and item["record"]["entity_id"] == project_id
            and item["record"]["kind"] == "preference"
        }
        items = [
            item
            for item in items
            if item["record"]["entity_id"] == project_id
            or item["record"]["kind"] != "preference"
            or unicodedata.normalize("NFC", item["record"]["key"]) not in project_keys
        ]
        from .equivalence import Equivalents

        return rank_chat(
            question,
            items,
            project_id=project_id,
            limit=_MAX_MATCHES,
            preference_slots=_MAX_PREFERENCE_MATCHES,
            enabled=use_memory,
            matching=matching,
            equivalents=Equivalents.of(self),
        )

    def chat_context(self, question, *, project_id=None, allow_sensitive=False, use_memory=True):
        return list(
            self.chat_recall(
                question,
                project_id=project_id,
                allow_sensitive=allow_sensitive,
                use_memory=use_memory,
            ).matches
        )

    @staticmethod
    def _rank_context(question, items):
        tokens = normalized_tokens(question)
        preferences: list[Match] = []
        facts: list[Match] = []
        for selected in items:
            item = selected["record"]
            excerpt = f"{item['key']}: {item['content']}"
            overlap = len(tokens & normalized_tokens(excerpt)) / max(len(tokens), 1)
            if overlap or item["kind"] == "preference":
                doc = Document(title=item["key"], path=f"memory/{item['id']}", text=excerpt)
                match = Match(document=doc, excerpt=excerpt, score=overlap)
                (preferences if item["kind"] == "preference" else facts).append(match)
        # Preferences get a reserved floor of the budget so a flood of matching facts
        # cannot evict a confirmed preference; facts then fill the rest, and any budget
        # facts don't use goes back to preferences. Only once confirmed preferences and
        # relevant facts together exceed the total budget do the lowest-scoring
        # preferences beyond the reserved floor get dropped.
        preferences.sort(key=lambda m: m.score, reverse=True)
        facts.sort(key=lambda m: m.score, reverse=True)
        reserved = min(len(preferences), _MAX_PREFERENCE_MATCHES)
        kept_facts = facts[: _MAX_MATCHES - reserved]
        kept_preferences = preferences[: _MAX_MATCHES - len(kept_facts)]
        return sorted(kept_preferences + kept_facts, key=lambda m: m.score, reverse=True)
