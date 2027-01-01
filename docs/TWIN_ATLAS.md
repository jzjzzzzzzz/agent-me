# Twin Atlas · 分身记忆

**My twin / 我的分身** turns a reviewed local archive into a working profile, dated evidence and conditional choice patterns. These are three different things. A pattern never becomes a confirmed preference, a decision you actually made, or permission to use a tool.

## Try it with fictional data

From the repository root, after [setup](../README.md#quick-start):

```bash
.venv/bin/python scripts/twin_demo.py --lang en
.venv/bin/python scripts/twin_demo.py --lang zh
(cd frontend && npm run build)
.venv/bin/python scripts/twin_demo.py --lang zh --web
```

Open the printed loopback URL, unlock with the temporary token, then choose **My twin**. For Chinese, switch the interface language as well as using `--lang zh`. The script uses a new temporary directory, approves only the bundled example, and disables the model provider. Ctrl+C discards that workspace. Don't use the demo for real records.

1. Ask **Design review** or **设计评审**. Both options have three votes. Answer **Remote / 异地**: two video reviews out of two. Change the answer to **Local / 同城**: three studio visits and one video review because of snow.
2. Try **Design review, if team is remote?** or **设计评审，那如果团队是异地呢？**. An explicit supported condition saves the question. A negation or multiple possible values don't choose a branch. Exact topic labels, short affirmative phrases and the offered buttons work; this is not a general dialogue model.
3. Choose the local branch. Record another video decision with your own reason. The suggested option is never preselected. Confirm the new candidate below. Reopen the view. With 3 studio and 2 video visits the local winner no longer survives removing a supporting vote. The question disappears.
4. Search **glazes** or **试烧**. A matching event may lead to a different memory with an explicit shared hashtag. These links are leads, not proof that two records describe one event.
5. Set an effective date between the second and third reviews. Compare that view to setting the *review cutoff* to the same date. In the second view nothing had been imported yet. Likewise, none of the backfilled examples establishes prospective accuracy.

## Follow a timeline

In **My twin / 我的分身** with the example journal, ask these in order:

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
Clear thread, rewind or lock to start over. No conversation transcript is
sent to a model. This runs inside the private Twin view, not public chat.

For API callers, submit the previous response's `trail` unchanged on the
next `POST /api/v1/personal/twin` request, with the same project and
clocks. It is an untrusted position selector, **not** authorization. The
server resolves every source against the current filtered snapshot,
checks ordered revision membership and rejects stale pointers. Positions
carry no entry text. A tie at the same instant, contradictory constraints
or an unresolved day do not produce a guessed temporal result.
Use `calendar_zone` (IANA; API default UTC, browser sends its zone).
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
proposal; margin is not probability. Set `compass: false` or uncheck
**Infer direction for short follow-ups** to disable it. This is sparse
phrase geometry, not a learned representation of the owner.

Design influences: [SemAxis, ACL 2018](https://aclanthology.org/P18-1228/)
for signed axes, [Dataflow Synthesis, TACL 2020](https://aclanthology.org/2020.tacl-1.36/)
for references and revision, and [TSQA, ACL 2022](https://aclanthology.org/2022.acl-long.552/)
for respecting temporal order. Our lexical features, guardrails and
bookmark execution are specific to this implementation.
[Blind runs, limitations and reproduction](../scripts/episode_turns/README.md).


## Learned time reasoning

In **My twin**, turn on **Learned time reasoning · experimental**. With the
sample journal, ask “Latest #Firefly entry” (2025-02-02), then “What weekday
was the one immediately before?” (2025-01-08, Wednesday, in Asia/Shanghai).
Check the source, not just the weekday. The model can supply a missing action
or signed step. It does not invent a date, approve records or learn from you.

在**我的分身**勾选**学习式时间推理 · 实验**。使用中文示例，先问「#萤火 最近一次」，
再问「那个更旧的记录是星期几」。它会在同一主题下往前找一条，显示「2025-01-08 · 星期三」。
此功能默认关闭：新盲测中，移动和读星期组合起来的追问还没有超过平面分类器。

- For `POST /api/v1/personal/twin`, send `"manifold": true` and carry
  the returned `trail` into each follow-up. When the model contributes,
  check `resolution.learned` and `resolution.displacement`. A margin is a
  separation score, not the probability of a correct answer.
- **Date calculator / 算日期** is separate. The authenticated
  `POST /api/v1/personal/twin/calendar` with
  `{"question":"2024-01-31 加 1 个月"}` returns `result.end` of
  `2024-02-29`. Verify the inferred sign and unit; `result` can be null.
  This path neither reads nor writes personal memories or your cursor.
- [Training, matched ablation, bilingual scores and replay instructions](../scripts/time_manifold/README.md)

## Use your own journal

Follow [private setup](PERSONAL.md). Register a source in the review workbench, approve it, select **Dated journal · 时间日记**, then load or paste Markdown. Extraction proposes candidates. Review each entry and any conflicts separately. The journal parser does not call a model. You can also use ordinary confirmed profile fields or the existing decision form without importing a journal.

**中文：** 在私有工作区打开审核工作台，登记并授权一个来源，选择「时间日记」。导入[中文样例](examples/atlas.zh.md)或按以下格式写自己的日记。每条记忆需单独核对和确认。关闭工作台后，保持私有聊天的记忆开关开启，点击「我的分身」。可查看依据与反例，切换条件或记录实际选择。查看的是当前项目范围；需要换项目时，在私有聊天切换后重新打开。不要将自己的日记放在仓库或公开的 `knowledge/` 目录里。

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

These are design references, not imported implementations. The release uses Agent-Me's own SQLite, Python and React code. No upstream service, weights, upstream training pipeline, screen capture or microphone access is required. See [implementation](../backend/app/twin_atlas.py), [choice model](../backend/app/twin_patterns.py), [journal reader](../backend/app/twin_journal.py) and [tests](../backend/tests/test_twin_atlas.py).
