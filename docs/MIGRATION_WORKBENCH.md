# Owner-reviewed migration and audit

Only the [owner API or CLI](OWNER_CONTROL.md) can export, preview or apply a workspace
migration. MCP projection is not an export format. Protect the source file as private.

1. Back up the destination, check which owner is active and read the current import policy.
2. Preview the exact bytes to be imported. Inspect the source and destination, conflicts,
   limits and independent copies. Do not interpret imported activity as execution authority.
3. Apply only the reviewed request. Bind it to the expected destination owner and the
   exact preview. Recheck on conflict instead of silently changing the destination.
4. Revisit permissions, pending evidence, audit records and scoped grants after migration.
   A grant bound to the previous owner cannot authorize the new owner's records.

[Portability implementation](../backend/app/portability.py) · [Erasure](ERASURE_REVIEW.md)
