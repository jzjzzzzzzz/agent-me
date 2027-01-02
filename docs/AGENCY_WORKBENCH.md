# Owner action review

This is an **owner-only** [API and CLI workflow](AGENCY.md). Neither MCP read scope can
create plans, change permissions, execute actions or undo a task.

1. Inspect local permissions, source revisions, sensitivity and the current workspace owner.
   An explicit permission change is distinct from approving one concrete plan.
2. Request a recommendation or prepare a plan. Inspect the operation key, canonical arguments,
   evidence, applied labels, tool permission, revision and exact digest before approval.
3. Approval does not execute the action. The separate execution request revalidates live
   authority. On a conflict re-read the state; do not replay stale consent.
4. Inspect the resulting local task or note, cancellation or undo status. Clearing action history
   and erasing independent copies use the [erasure API](ERASURE_REVIEW.md).

[Contract tests](../backend/tests/test_agency_workbench_contract.py) · [CLI](../backend/app/agent_cli.py)
