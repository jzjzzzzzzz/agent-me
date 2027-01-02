"""Local operator grants for stdio. No workspace bearer token, provider or HTTP listener."""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field

from .history import Contract
from .memory import _SCHEMA_VERSION, Store

Scope = Literal["memory", "decisions"]
GRANTS = "mcp-grants"


class Grant(Contract):
    client: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    instance: str = Field(pattern=r"^[a-f0-9]{32}$")
    owner: str = Field(min_length=1)
    project: str | None = Field(default=None, min_length=1, max_length=100)
    scopes: frozenset[Scope] = Field(min_length=1)
    expires: AwareDatetime


class ReadStore(Store):
    """Never invoke Store.__init__: it creates, migrates and chmods workspaces."""

    def __init__(self, root: Path, project: str | None, scope: Scope):
        self.path = root / "twin.sqlite3"
        self.project = project
        self.scope = scope

    @contextmanager
    def connect(self):
        if self.path.is_symlink() or not self.path.is_file():
            raise PermissionError
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if db.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA_VERSION:
                raise PermissionError
            yield db

    def select(self, query, *, chat_scope, adaptive_kinds, snapshot):
        # Filter before ranking, grouping or computing totals. Atlas normally allows
        # owner fallbacks in projects; an MCP project grant must never inherit them.
        if not chat_scope or query.entity_id != self.project or query.allow_sensitive:
            raise PermissionError
        kinds = ("decision",) if self.scope == "decisions" else ("fact", "preference", "event")
        rows = super().select(query, chat_scope=True, adaptive_kinds=kinds, snapshot=snapshot)
        return [
            row
            for row in rows
            if row["effective_sensitivity"] != "sensitive"
            and (not self.project or row["record"]["entity_id"] == self.project)
        ]


def owner_id(db):
    return db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]


def check_local(path: Path, *, directory=False):
    # Real grants require POSIX permission checks. The synthetic demo is portable.
    if os.name != "posix" or not path.is_absolute() or path.resolve(strict=True) != path:
        raise PermissionError
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError


def issue(root: Path, client: str, scopes: list[Scope], project: str | None, hours: int) -> Path:
    """Operator CLI only. Never exposed as a tool. Never replace an existing grant."""
    root = root.resolve(strict=True)
    check_local(root, directory=True)
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}", client) or not 1 <= hours <= 168:
        raise ValueError
    store = ReadStore(root, project, scopes[0])
    check_local(store.path)
    with store.connect() as db:
        owner, _ = store._chat_subjects(db, project, False)
        grant = Grant(
            client=client,
            instance=secrets.token_hex(16),
            owner=owner,
            project=project,
            scopes=frozenset(scopes),
            expires=datetime.now(UTC) + timedelta(hours=hours),
        )
    directory = root / GRANTS
    directory.mkdir(mode=0o700, exist_ok=True)
    check_local(directory, directory=True)
    path = directory / f"{client}.json"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(grant.model_dump_json(indent=2) + "\n")
    return path


def load_grant(path: Path) -> Grant:
    if path.parent.name != GRANTS:
        raise PermissionError
    root = path.parent.parent
    check_local(root, directory=True)
    check_local(root / "twin.sqlite3")
    check_local(path.parent, directory=True)
    check_local(path)
    grant = Grant.model_validate_json(path.read_bytes())
    if path.name != f"{grant.client}.json" or grant.expires <= datetime.now(UTC):
        raise PermissionError
    return grant
