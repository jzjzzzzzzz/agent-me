# Reviewed learning governance

Only the owner API and CLI can change learning, retention or consolidation policies. MCP
never exposes a policy editor or executes a retention plan.

## Policies

Inspect the current owner and policy revision before replacing a typed policy. A conflict
requires reading the current state and deciding again. See [learning controls](LEARNING_CONTROL.md).

## Retention

A preview is not permission to delete. Inspect both the plan and its current dependent scope.
Use the reviewed apply endpoint with both digests and the same owner. Changes to the plan,
live records or dependent scope require a new review. See [identity and retention](IDENTITY_TIME.md).

## Exact consolidation

Only consolidate reviewed exact candidates. Recheck the policy, owner and member revisions
before applying a plan. This does not perform semantic merging or erase independent copies.
See [independent-copy erasure](ERASURE_REVIEW.md).

## CLI and HTTP

Ordinary native CLI governance commands use only the explicitly selected local
workspace; they do not load provider credentials or owner `.env` configuration:

```sh
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /path/to/workspace governance state
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /path/to/workspace governance retention-review PLAN_ID
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /path/to/workspace governance retention-apply PLAN_ID \
  --digest PLAN_SHA256 --scope-digest SCOPE_SHA256 --yes
```

Learning/retention `configure` accept `--expected-owner-id` alongside the required
policy revision. Existing direct native retention application remains available
for compatibility; prefer the stricter reviewed endpoint.

Authenticated, no-store HTTP additions:

- `GET /api/v1/personal/learning/governance`
- `GET /api/v1/personal/retention/plans/{id}/review`
- `POST /api/v1/personal/retention/plans/{id}/apply-reviewed`

Policy and retention/consolidation preview requests optionally accept
`expected_owner_id`; include it for owner binding. No schema/export migration or
persisted plan-format change is required.

## Verification

Native tests cover atomic rollback, target/policy tampering, same-revision cascade
races, replay, independent copies, owner reset, earliest/future times, CLI and HTTP.
See [governance tests](../backend/tests/) for policy, retention and consolidation coverage.
