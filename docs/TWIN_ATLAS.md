# Twin Atlas · 分身记忆

Twin Atlas derives a profile, dated evidence and conditional choice patterns from reviewed records. A pattern is neither a fact nor authorization. [MCP clients](MCP.md) get a narrower read-only projection.

## Try it with fictional data

From the repository root, after [setup](../README.md#quick-start):

```bash
.venv/bin/python scripts/twin_demo.py --lang en
.venv/bin/python scripts/twin_demo.py --lang zh
.venv/bin/python scripts/twin_demo.py --lang zh --api
```

Each command uses a fresh fictional journal and no provider. The last command serves a temporary API at `127.0.0.1:8765`. Use the printed token with the [local examples](examples/README.md); Ctrl+C discards the workspace. Ask about `Design review` or `设计评审`. Studio and video tie overall. Under Remote / 异地, video wins two of two. See [the source journal](examples/atlas.en.md).

## Follow a timeline

Send these questions in order to the private twin endpoint with the corresponding example journal:

| English | 中文 | Expected in Asia/Shanghai |
| --- | --- | --- |
| First #Firefly entry | #萤火 最早一次 | 2025-01-08 |
| What about the next one? | 那下一次呢？ | 2025-02-02 |
| How many days since the previous one? | 跟上一条隔了几天？ | 25 calendar days, both entries |
| What weekday was that? | 那天星期几？ | Sunday · 星期日 |
| What is my role? | 我做什么工作？ | A profile answer, not an event |
| Next entry? | 下一条？ | Select a topic first |
| Back to #Firefly | 说回 #萤火 | 2025-02-02 |

Topics are explicit hashtags on dated, reviewed events or decisions.
In a question the exact tag name often suffices. No general inference of
topics, identities or missing dates. Comparing a neighbor does not move
your position. A switch can keep four positions; an unrelated search
parks them so that an unqualified "next" doesn't silently choose one.
Omit the trail to start over. No conversation transcript is
sent to a model. This runs in the private API, not public chat.

For API callers, submit the previous response's `trail` unchanged on the
next `POST /api/v1/personal/twin` request, with the same project and
clocks. It is an untrusted position selector, **not** authorization. The
server resolves every source against the current filtered snapshot,
checks ordered revision membership and rejects stale pointers. Positions
carry no entry text. A tie at the same instant, contradictory constraints
or an unresolved day do not produce a guessed temporal result.
Use `calendar_zone` (IANA; API default UTC).
Weekdays and gaps use civil dates, not the number of elapsed 24-hour
periods. Today is the effective clock, not the review cutoff. In English
"next Monday" is next calendar week and "last Monday" strictly previous.
Ambiguous numeric day/month order needs an ISO date.

**How it works.** The resolver intersects calendar, rank and relative
position constraints over the current topic's ordered occurrence times.
Before using weak wording it first checks that no harder time/position
constraint was supplied. A bounded local contrast layer can fill a missing
operator. For paired phrases, project the query on normalized differences
of word/character feature vectors. Shared framing cancels. Require raw
similarity, alignment with the example side and separation from the
strongest competing direction. The proposal still needs a live position
and evidence. `resolution.axis` and `margin` explain a successful geometric
proposal; margin is not probability. Set `compass: false` to disable it. This is sparse
phrase geometry, not a learned representation of the owner.

Design influences: [SemAxis, ACL 2018](https://aclanthology.org/P18-1228/)
for signed axes, [Dataflow Synthesis, TACL 2020](https://aclanthology.org/2020.tacl-1.36/)
for references and revision, and [TSQA, ACL 2022](https://aclanthology.org/2022.acl-long.552/)
for respecting temporal order. Our lexical features, guardrails and
bookmark execution are specific to this implementation.
[Blind runs, limitations and reproduction](../scripts/episode_turns/README.md).


## Learned time reasoning

Opt in per API call with `"manifold":true`. With the sample journal ask “Latest #Firefly entry”, then “What weekday was the one immediately before?” (2025-01-08, Wednesday in Asia/Shanghai). The model fills a missing action or signed step; it cannot approve records.

中文示例：先问「#萤火 最近一次」，再问「那个更旧的记录是星期几」。保留上次返回的 `trail`。学习式推理默认关闭，组合题尚未稳定超过平面分类器。


- For `POST /api/v1/personal/twin`, send `"manifold": true` and carry
  the returned `trail` into each follow-up. When the model contributes,
  check `resolution.learned` and `resolution.displacement`. A margin is a
  separation score, not the probability of a correct answer.
- **Date calculation / 算日期** is separate. The authenticated
  `POST /api/v1/personal/twin/calendar` with
  `{"question":"2024-01-31 加 1 个月"}` returns `result.end` of
  `2024-02-29`. Verify the inferred sign and unit; `result` can be null.
  This path neither reads nor writes personal memories or your cursor.
- [Training, matched ablation, bilingual scores and replay instructions](../scripts/time_manifold/README.md)

## Use your own journal

After [private setup](PERSONAL.md), register and approve a source. Run the following from the repo root, substituting the IDs and current revisions returned by each preceding step. Use a private file outside the repository for real notes.

```bash
.venv/bin/python -m app.agent_cli --data-dir private source register --name journal
.venv/bin/python -m app.agent_cli --data-dir private source approve SOURCE_ID --expected-revision 1
.venv/bin/python -m app.agent_cli --data-dir private ingest SOURCE_ID docs/examples/atlas.en.md --mode journal --expected-source-revision 2
.venv/bin/python -m app.agent_cli --data-dir private memory show MEMORY_ID
.venv/bin/python -m app.agent_cli --data-dir private memory confirm MEMORY_ID --expected-revision 1
```

**中文：** 注册并授权来源后可换用[中文日记](examples/atlas.zh.md)。先核对每条记录和版本，再逐条确认。以上 ID 与修订号需按实际返回值替换，导入不等于确认。不要把个人记录放入公开知识库。

```text
# One file, several dates
## 2025-03-02T10:15+08:00
- 事实 identity.role: 独立设计师
- 偏好 response.style: 先说结论
- 经历: 做完第一套纸样。 #萤火
- 选择: 设计评审 | 当面,视频 | 团队=异地 | 视频 | 一起看标注即可。

## 2025-03-09T12:00+08:00 / 2025-04-01T00:00+08:00
- preference response.style: Show the exception first
```

- See the [English journal](examples/atlas.en.md). Use `##` plus ISO local date/time and a UTC offset or Z. Optional `/ end` is exclusive. It applies to **each** bullet under the heading. The two preferences above overlap: confirmation will require a replacement, not silently turn the second into a temporary override. For scheduled changes specify disjoint intervals on both entries.
- Blank lines and `# ` titles are ignored. Use one `- ` or `* ` bullet per entry. `fact / 事实` and `preference / 偏好` require a key. `event / 事件 / 经历` and `decision / 决策 / 决定` allow a key. A plain decision is an episode, not a training label.
- `choice / 选择: topic | options | conditions | selected | reason`. Use commas or Chinese commas between options and conditions. List 2–8 distinct options; selected must occur in the list. Conditions may be empty; use up to six `key=value` pairs, or a single bare condition. Use stable spelling across observations. Different choice questions need distinct instants if they share the same memory key. The full five-field value remains a single contiguous source excerpt.
- A malformed bullet fails the whole extraction. Up to 100 candidates, further limited by learning policy. Do not mix journal headings and request-wide date fields. Exact replay and forgetting use the existing [source and digest controls](LEARNING.md). A corrected record remains pending until reapproved. Source revocation removes its descendants from subsequent Atlas reads, including historical ones. Deleting an entry does not delete independent copies.
- New journal ingestion runs use `mode: "journal"`. Use an Atlas-aware client for workspaces and exports containing them. No new database tables, vectors or background service.

## Local API and CLI

`POST /api/v1/personal/twin` uses the same private Bearer token as memory review. No sensitive opt-in, remote generation or tool invocation. A read writes an ordinary content-free audit event but not a conversation turn. `{}` builds the current atlas. The view is a snapshot: refresh after external changes. Only explicit owner operations change the underlying records.

```json
{
  "question": "Design review",
  "language": "en",
  "as_of": "2025-03-01T12:00:00+08:00",
  "budget": 1400
}
```

- `as_of` evaluates validity and occurrence. `known_at` selects the last revision reviewed by a cutoff, not a later correction. Both default to now. `compare_at` selects an earlier review cutoff holding the effective instant fixed. Both reads share one SQLite snapshot. The difference concerns resolved core values, not a complete audit log. Current scope, sensitivity and source checks still apply.
- Optional `project_id` must reference a confirmed non-sensitive project. Exact-field project preferences shadow their owner fallback. Other people's records are excluded. Only known, confirmed eligible records scoring at least 0.5 when scored are used. Opaque structured payloads, situation-qualified keys and special invitation, message and calendar records do not become profile facts.
- `core`, `archive` and `related` are bounded evidence layers. `brief` is a local JSONL projection of these rows: path, kind, key, display text, excerpt flag. Structured choices render a short description; inspect the source version for literal text. `budget` is a **character** cap for this JSONL, 320–4,000; not a token limit or a cap on the full review response. Counts cover the full eligible set. Up to 12 changes, six conflict groups (four examples each), six topics and up to eight decision witnesses per topic are shown. Treat excerpts as data, not instructions.
- To answer a question, copy a rule's `focus` into `follow`, append a displayed `branches[].value` to its `replies`, and keep scope and dates. Up to two checks. Remove the last reply to reconsider it. The server recomputes each branch; an unavailable or changed topic returns 409. No model or client may supply a saved answer as authority.

```bash
export PYTHONPATH=backend
.venv/bin/python -m app.agent_cli --data-dir private twin --question "What is my role?"
.venv/bin/python -m app.agent_cli --data-dir private twin --examples-for "Design review"
```

The second command prints a **private preview** of chronological supervised choice examples for that exact topic. Each pair contains a structured question (topic, options, conditions) and the observed choice, plus separate version and time metadata. No generated beliefs, outcomes, rationale text, full chat transcript or invented rejected replies are training inputs. The output may contain identifying information. Inspect before reuse. It does not train weights or upload anything. The CLI requires local filesystem access.

## How the learner decides to ask

1. Resolve identity and project scope, current source permissions and two clocks before ranking. Collapse exact aliases at equal priority only when values agree. Show disputes separately. With no query, cycle through core namespaces; with a query, use controlled field aliases or the existing local hybrid ranker with lexical support. Hash-based subwords are not a semantic embedding model. Expand only one hashtag hop.
2. Compare choices within the same project, exact topic and unordered menu. Collapse repeated observations at one instant. Exclude contradictory observations at the same instant. Never treat a missing condition as a negative. A rationale, outcome or feedback can explain an example but is unavailable to the predictor.
3. Consider a question only if 2–5 values cover at least two thirds of the cases. Each branch must have a unique leading choice even after losing one supporting vote. At least two winners must differ. Sum the correct leave-one-out votes, subtract the best constant choice on those same cases and one point per extra branch. Require a positive remainder. This is a selection heuristic, not a generalization score.
4. **Did asking help?** separately replays up to 30 recent instants per topic using surviving revisions available before each target. Fewer than two earlier examples makes a target non-comparable. Simulate a reply from the recorded condition only after selecting the question. Charge missing answers, keep the current vote and count ties as misses. Compare with the same unconditioned history. Replays are subject to survivor bias and simulated replies, not live user telemetry or a leaderboard score.

## Design references

| Source inspected | Idea adapted here |
| --- | --- |
| [Second Me · L1](https://github.com/mindverse/Second-Me/blob/d0e40251d9de61b3340b8d0d7d83150669f1885a/lpm_kernel/L1/l1_generator.py) | Separate personal summaries from the episodes behind them. Here each field links to a version. |
| [Letta Code · memory format](https://github.com/letta-ai/letta-code/blob/eb75b39b05da954e22f654ad314dd7966fd07d7f/src/agent/memory-format.ts) | Distinguish a compact working set from the larger archive. Here both are disposable projections. |
| [Mem0 · memory search](https://github.com/mem0ai/mem0/blob/2b62faba6575f8a100f380e42c2011c6121cbdef/mem0/memory/main.py) | Combine complementary retrieval signals with a separate link channel, using local ranking and explicit tags. |
| [Graphiti · temporal edges](https://github.com/getzep/graphiti/blob/d0c0d4e5ada02b6f92416a10738d11be066f27f4/graphiti_core/utils/maintenance/edge_operations.py) | Distinguish validity from observation. Here the owner controls replacements and ranges. |

These are design references, not imported implementations. The release uses Agent-Me's own SQLite and Python code. No upstream service, weights, upstream training pipeline, screen capture or microphone access is required. See [implementation](../backend/app/twin_atlas.py), [choice model](../backend/app/twin_patterns.py), [journal reader](../backend/app/twin_journal.py) and [tests](../backend/tests/test_twin_atlas.py).
