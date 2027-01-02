# Exact, owner-reviewed independent-copy erasure

Use the authenticated owner CLI/API to erase independently retained copies. Preview the
exact scope, check the current owner, affected revisions and digests, and apply only after
explicit confirmation. On conflict discard the preview and review the live state. MCP cannot
erase or approve anything.
## Native scope proof

`ReviewedErasure` runs independently of HTTP, settings and providers. It uses the **same actual
deletion helper** as legacy owner operations, not a separate approximate cascade implementation:

1. Enter `BEGIN IMMEDIATE`; require the reviewed owner UUID/target revision. Snapshot registered
   erasure tables using their actual SQLite primary keys, including composite revision keys.
2. Resolve a requested current action-output revision and return it as reviewed request metadata.
3. Run real deletion inside a savepoint; compute removed/changed/added rows and retained explicit
   lineage copies; roll back/release the savepoint. Preview changes no committed state or audit.
4. Hash exact parameters and full affected/retained **pre-mutation** snapshots locally. Only
   references/hash leave the core. Generated forgetting timestamps are not authority; deterministic
   hash keys/pre-existing refreshed hashes have stable scope, even with a frozen equal timestamp.
5. Apply recomputes scope under the same write lock. Changed arguments, revisions, new linked
   plans/events/restores/origins/receipts or retained copies reject the digest without partial effects.
   Unrelated rows and permission revocation do not block owner cleanup.
6. Run real deletion and its content-free owner audit event once, then commit atomically.

Preview can briefly serialize writers; no network work occurs under the lock. It persists no preview
authority. Content-free operational audit is excluded from the digest so reads cannot invalidate
their own preview; related **action events** are included. No schema/export/version migration occurs.
Legacy revision-only deletion remains compatible and does not gain a digest guarantee automatically.

## API and CLI

All routes require the owner token and `Cache-Control: no-store`:

| Method | `/api/v1/personal` route | Contract |
| --- | --- | --- |
| GET | `/owner/erasure/catalogue` | Owner UUID and metadata-only choices |
| POST | `/owner/erasure/preview` | `ErasureRequest` → `ErasurePreview` |
| POST | `/owner/erasure/apply` | `{request: returned_request, digest}` → deletion/count receipt |

Example explicit private request file:

```json
{"kind":"source","id":"REVIEWED_SOURCE_ID","expected_owner_id":"REVIEWED_OWNER_UUID","expected_revision":2,"purge_output":false,"expected_output_revision":null,"forget_memories":true}
```

```bash
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /tmp/agent-me-demo owner preview-erasure /tmp/erasure-request.json
# Inspect the full scope. For action-output purge, copy the returned normalized request
# with its resolved expected_output_revision into the private request file before apply.
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /tmp/agent-me-demo owner apply-erasure /tmp/erasure-request.json \
  --digest REVIEWED_SCOPE_SHA256 --yes
```

CLI reads only the named request file (65,536-byte limit), outputs JSON and requires `--yes` plus
the reviewed digest to apply. Invalid/stale/unconsented input exits `2`; success exits `0`. No owner
environment/provider credentials are loaded. Global `owner purge` and portable import/export are
separate existing controls, not hidden selective-erasure buttons.
