# 第 02 课：构建并测试检索流水线

[上一课：Grounding](../01-grounded-qa/README.md) · [课程首页](../README.md) · [English](../../../02-retrieval/README.md) · [下一课：角色设计](../03-role-design/README.md)

**时间：**60–75 分钟 · **难度：**入门–中级 · **产物：**检索回归测试

## 为什么重要

多数 grounded 系统的失败在 writer 执行前就已决定：加载器丢掉标题，分块拆开限定条件，分词器无法处理某种语言，或者排序把通用段落放到第一位。下游角色只能基于收到的证据工作。

检索器必须是有明确输入、输出、限制和质量指标的可测试子系统，而不是黑盒数据库调用。

## 学习目标

- 追踪加载 → 分块 → 分词 → 评分 → 排序；
- 手算当前 overlap 分数；
- 解释稳定 tie-break；
- 区分检索准确率和召回率；
- 用量化结果解释为何词形折叠需要精度护栏；
- 添加多文档/多语言回归测试；
- 找出生产检索器仍需增强的位置。

## 原理：当前算法

Agent-Me 使用一个刻意简单的词法检索器：

1. 在 `KNOWLEDGE_DIR` 递归寻找 Markdown；
2. 拒绝 symlink、越界路径、非法 UTF-8、过大文件或过大的语料库；
3. 把每个非空 Markdown block 变成候选 chunk；
4. 保留 ATX 标题文字但移除 `#`，并记录包含每个 chunk 的各级章节标题；
5. 先做 Unicode NFKC 规范化与大小写折叠，再将 Unicode 单词和每个汉字分词；
6. 去掉 `how`、`does`、`can`、`tell` 和所有格 `s` 等提问框架词（`QUESTION_STOP_WORDS`，私人对话回忆与个人检索也用这份列表）；
7. 折叠规则的英文屈折变化，让 `plans`、`planned`、`planning` 都变成 `plan`；
8. 计算其余问题词项与 chunk 及其章节标题词项的交集；
9. 分数为 `|Q ∩ P| / max(|Q|, 1)`（P 为 chunk 及其章节标题的词项），默认拒绝低于 `0.75` 的结果；
10. 部分匹配必须与问题共享至少两个*区分性*词项才保留（见下文）；
11. 按分数降序，再按路径和片段稳定排序；
12. 默认最多返回四个 match。

该分数类似 query coverage。除第 10 步的护栏外，它不考虑词项罕见度，也从不理解词频、语义、顺序、否定或段落是否真的回答问题。阈值只是保守拒答规则，不能证明语义蕴含。

`LITERAL_MATCHING` 保留原算法（精确 token、较短的停用词列表、没有护栏、不读章节标题），供评估对照：`search(question, matching=LITERAL_MATCHING)`。

简单基线的价值在于分数可解释、无外部服务、测试快速稳定，后续改进也有对照；它不是先进检索质量声明。

## 词形折叠与区分性护栏

最初的基线只比较完全相同的 token，所以访客问 “How does the example agent plan projects?” 时得不到回答：资料里写的是 “project planning”。第 7 步用 [Snowball 英文词干算法](https://snowballstem.org/algorithms/english/stemmer.html)中的屈折步骤解决这个问题：复数与第三人称 `-s`、`-ed`、`-ing`、词尾 `-y` 与词尾 `-e`。`fold_inflection` 用纯 Python 实现这些规则，并在两百多万个单词上与官方 Snowball 代码逐词核对一致。派生步骤被刻意省略，因为 `-ity`、`-able` 这类后缀更常改变词义：`accessible` 与 `accessibility` 仍是不同词项。

只做折叠并不安全。在描述 “the example agent” 的资料里，`example` 和 `agent` 几乎出现在每个段落。于是 “Does the example agent write poetry?” 会在任何写着 agent *writes* 某物的段落上得到 3/4 分，尽管没有段落提到诗歌。原匹配器能拒绝这个问题，只是因为 `write` 与 `writes` 不同，而折叠消除了这种侥幸。

第 10 步直接处理这种情况，而不是依赖侥幸。词项若出现在超过一半的段落中（且至少两个段落），就算“常见”。超过一半时，BM25 使用的 Robertson–Spärck Jones 权重会变成负数：这样的词项反而是不相关的证据。完整匹配总会保留；部分匹配只有在共享词项中至少两个不常见时才保留，所以单个共享动词永远不够。

### 章节标题作为上下文

后接空行的标题自成一个 block。这个 block 没有正文，所以不会成为 chunk，它的词以前也就读不到：“What is the example agent's morning routine?” 找不到任何结果，因为 `routine` 只出现在标题 `# Weekly routine` 中。

现在每个 chunk 都会记录包含它的各级章节标题：它上方每一级最近的标题，直到同级或更高级的标题开始新的章节。默认策略评分时把这些标题的词项并入 chunk 的词项，于是日常安排段落覆盖了问题的全部四个词项。返回的片段仍然只是段落本身，所以来源回访仍能在拼接的段落文本中找到之前的片段。fenced 代码里的注释行永远不算标题。

只有默认策略读取标题，因为一个标题会把同样的词借给其章节中的每个段落。在 [`knowledge/example-profile.md`](../../../../knowledge/example-profile.md) 中，标题 `# Example profile` 覆盖全部三个段落。于是 “Is poetry in the example agent profile?” 在两个介绍 agent 的段落上都覆盖了四个词项中的三个。护栏会拒绝它，因为 `example`、`agent` 和 `profile` 都是常见词项。`LITERAL_MATCHING` 没有护栏，它保持为不变的基线。

### 量化对比

[`scripts/evaluate_public_retrieval.py`](../../../../scripts/evaluate_public_retrieval.py) 在虚构语料 [`course/fixtures/public_retrieval_corpus`](../../../fixtures/public_retrieval_corpus/) 上提出 39 个人工标注的问题。[`public_retrieval_cases.json`](../../../fixtures/public_retrieval_cases.json) 的标签写于测量任何匹配器之前，每条都记录了支持它的原句。可回答的问题要求排名第一的来源相关，因为 extractive writer 用它作答；不受支持的问题要求不返回任何结果。

| 策略 | literal | inflection | paraphrase | multilingual | 已回答 | 不受支持却被 grounded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 精确匹配（之前） | 6/6 | 3/14 | 0/5 | 1/1 | 10/26 | 1/13 |
| 仅折叠，无护栏 | 6/6 | 14/14 | 2/5 | 1/1 | 23/26 | 8/13 |
| 仅护栏，无折叠 | 6/6 | 3/14 | 0/5 | 1/1 | 10/26 | 0/13 |
| 折叠与护栏，无标题 | 6/6 | 12/14 | 0/5 | 1/1 | 19/26 | 0/13 |
| 默认（之后） | 6/6 | 13/14 | 0/5 | 1/1 | 20/26 | 0/13 |

每个部分单独使用都会失败：没有护栏的折叠让 13 个不受支持的问题中有 8 个被 grounded；没有折叠的护栏没有回答任何新问题。两者结合后回答 19 个问题（原来 10 个），没有丢失任何答案，也没有 ground 任何不受支持的问题，包括原匹配器答错的 “Has the example agent visited Mars?”：资料里写着 agent “has visited lighthouses”。再加入章节标题后，日常安排问题也得到回答：共 20 个问题，仍然没有丢失任何答案，也没有 ground 任何不受支持的问题。

私人对话回忆与个人检索对 owner 记忆记录复用第 5–7 步，但不使用护栏。在 [`private_matching_cases.json`](../../../fixtures/private_matching_cases.json) 的 11 条虚构记录中，只有 `profile` 是常见词，所以 “Do I plan two-week holidays?” 与 “Plans projects in two-week cycles” 仍会共享三个区分性词项。取而代之的规则是：只覆盖问题一部分的记录，只计算双方完全相同的词。[`scripts/evaluate_private_matching.py`](../../../../scripts/evaluate_private_matching.py) 测量这两条路径；详见 [私人记忆中的词形](../../../../docs/CHAT_MEMORY.md#word-forms-in-private-memory)。

### 已知限制

- **轻动词。** “Where does the example agent go hiking?” 失败，因为 `go` 不在任何段落或标题中，问题只共享一个区分性词项 `hike`。评估器把它列为已知遗漏，若它开始通过，评估就会失败，从而保证列表准确。
- **宽泛的标题。** 标题的词对其章节中的每个段落都计分，无论段落写了什么。“What is the example agent's weekly routine for poetry?” 会通过 `weekly` 和 `routine` 匹配两个日常安排段落，尽管没有任何内容提到诗歌。段落本身若写着 “weekly routine” 也会同样匹配；标题只是把这些词传播得更远。
- **Setext 标题。** 只有 ATX 标题（`# Title`）会标记章节。用 `===` 或 `---` 作下划线的标题仍是所在 block 的正文，不为下方段落提供上下文。
- **改写。** `like` 与 `enjoy`、`hobbies` 与 `hikes`、不规则形式（`wrote`、`written`）和派生词（`accessibility`）都不会匹配，需要同义词或语义检索。评估器报告这些用例，但不据此判定失败。
- **误合并。** 折叠会合并少数不同的词，例如 `locale` 与 `local`、`meaning` 与 `mean`、`settings` 与 `set`。
- **很少出现的名字。** 只有出现在超过一半段落中的词才算常见；只在少数段落出现的名字仍算区分性词项，护栏无法打折。
- **极小语料。** 只有一个段落时没有词能算常见，护栏只要求共享两个词项。

在接近 16 MB 上限、含 250 个文档的 15 MB 语料上，折叠把检索中位耗时从约 0.8 秒提高到约 1.0 秒。`fold_inflection` 最多缓存 2¹⁸ 个词（满时约 34 MiB）：检索每次都按相同顺序读取所有段落，小于语料词汇量的缓存几乎每次都会未命中。在同样大小、每隔几个段落就有一个标题的语料上，标题上下文让耗时再增加约 0.04 秒；每次检索对每个章节的标题只折叠一次。没有新增依赖，文本也不会离开进程。

## 运行时 I/O 与缓存边界

只有文件系统签名不变时，API 才会复用不可变的 `Document` 解析结果。每次访问仍会扫描元数据，
并重新执行根目录、symlink、文件类型、单文件大小、文档数量和语料库总字节数检查；新增、修改或
删除 Markdown 都会让缓存失效。API route 会在线程池运行同步扫描与检索，避免阻塞 FastAPI 的
async event loop。

这是进程内性能缓存，不是存储或事实来源。进程重启后缓存为空，配置的文件系统始终是权威来源。

## 阅读实现

先打开 [`backend/app/text.py`](../../../../backend/app/text.py) 阅读 `normalized_tokens`、`QUESTION_STOP_WORDS` 与 `fold_inflection`，再打开
[`backend/app/knowledge.py`](../../../../backend/app/knowledge.py)，依次读 `TermMatching`、`LITERAL_MATCHING`、`INFLECTION_MATCHING`、`_has_distinctive_support`、
`_content_chunks`、`_chunk_terms`、`documents`、`search` 和数据类；再阅读
[`test_knowledge.py`](../../../../backend/tests/test_knowledge.py) 与 [`test_text.py`](../../../../backend/tests/test_text.py)，把每个安全或行为分支对应到测试。

## 动手实验

运行聚焦测试：

```bash
.venv/bin/pytest -q backend/tests/test_knowledge.py
```

对比原策略与当前策略的词项和得分：

```bash
.venv/bin/python - <<'PY'
from app.knowledge import INFLECTION_MATCHING, LITERAL_MATCHING
q = "How does the agent plan a project?"
p = "For project planning, the example agent starts with user goals."
for name, matching in (("literal", LITERAL_MATCHING), ("inflection", INFLECTION_MATCHING)):
    query, chunk = matching.terms(q), matching.terms(p)
    print(name, "query:", sorted(query), "overlap:", sorted(query & chunk))
    print(name, "score:", len(query & chunk) / len(query))
PY
```

精确策略得 2/3，因为 `plan` 与 `planning` 不同；默认策略把两者都折叠成 `plan`，得 1.0。
折叠后的词项是比较用的键，不是展示用的词：`studies` 会变成 `studi`。协作指标使用 `text.py`
中的 `match_terms`，折叠方式相同但保留停用词。两者都先做 NFKC 加大小写折叠，
所以组合形式 `résumé` 与分解形式 `re\u0301sume\u0301` 会得到相同词项。

打印排序结果：

```bash
.venv/bin/python - <<'PY'
from app.knowledge import KnowledgeBase
for rank, m in enumerate(KnowledgeBase("knowledge").search(
    "How does the example agent plan a project?"
), 1):
    print(rank, m.score, m.document.path)
    print(m.excerpt, "\n")
PY
```

每次只换一个名词，观察结果何时消失、何时一个通用词带来意外匹配。

### 编写回归测试

使用 pytest `tmp_path` 创建两个 Markdown 文档，验证：

- 覆盖更好的文档排名第一；
- 返回路径是相对 POSIX 路径；
- 同分排序稳定；
- `limit=1` 只返回一个；
- 无关问题无结果。

再次运行 `test_knowledge.py`。

### 运行带标签的评估

```bash
make evaluate-public-retrieval
.venv/bin/python scripts/evaluate_public_retrieval.py --markdown
```

第一条命令逐条打印每个用例在精确策略与当前策略下的结果；第二条打印上文的对比表，包括两个消融。然后在临时分支上做一次变异：让 `_has_distinctive_support` 始终返回 `True`，重新运行，记下哪些不受支持的问题被 grounded，最后撤销修改。

## 准确率与召回率

若有三个真正相关的 chunk：

- **Recall@4：**前三个相关 chunk 有多少进入前四；
- **Precision@4：**前四结果有多少真正相关。

召回高但准确率低会让 critic 面对噪声；准确率高但召回低可能漏掉关键限定条件。权衡取决于语料大小、问题类型、时延和上下文限制。

公开检索 fixture 还记录每个标签的依据：回答问题的原句，或说明哪些内容没有任何文档提到。审阅者无需运行代码即可核对标签。

### 文件安全边界

`MAX_DOCUMENT_BYTES` 限制每个文件；`MAX_KNOWLEDGE_DOCUMENTS` 限制一个快照中的 Markdown
文档数；`MAX_KNOWLEDGE_BYTES` 限制这些文档的总字节数。加载器先从元数据检查数量和总大小，
超过边界时不会继续读取文档正文，也不会静默跳过文件。readiness、chat、collaboration 与缓存
刷新共用这些规则。

加载器还拒绝 symlink、越出根目录的解析路径、非法 UTF-8 和非目录配置。这些控制保护文件系统
与资源边界，但不保证 Markdown 事实可信。内容审核和授权是另一层责任。

## 练习

### 必做：多语言检索

在临时测试目录建立英文/CJK 小语料，验证两种语言都有确定性结果，并说明“每个 CJK 字符一个 token”的重要限制。

### 中级：调整最小分数

用 `search(..., min_score=...)` 测试 0、恰好等于边界和高于所有结果，并新增一个与语料共享词汇的 hard-negative fixture。解释阈值如何改变准确率、召回率和拒答，同时不能证明 entailment。默认策略下，即使 `min_score=0`，区分性护栏仍会去掉薄弱的部分匹配；传入 `matching=LITERAL_MATCHING` 可查看原始覆盖率分数。

### 高级：比较排序方法

实验 BM25 或 semantic ranking。除非有版本化相关性标签、量化对比、依赖/隐私评审和延迟/失败说明，否则不要直接替换基线。词形折叠默认策略就走完了这四步，可把 [`scripts/evaluate_public_retrieval.py`](../../../../scripts/evaluate_public_retrieval.py) 当作对比模板。

### 高级：修复一个已知遗漏

让 “Where does the example agent go hiking?” 找到 `outdoors.md`。这里的 `go` 是轻动词：意义由 `hiking` 承担，而没有任何段落写着 `go`。把 `go` 加进停用词是最快的修法，但这样 “Does the example agent write Go?” 会丢掉 `go`，并完全匹配所有提到 agent 写东西的段落。更好的是更窄的规则，例如只在 `-ing` 词之前忽略 `go`；`normalized_tokens` 返回集合，涉及词序的规则需要用 `token_spans`。把 `inflection-hiking` 从 `KNOWN_MISSES` 中删除，重新运行评估，并证明没有不受支持的问题被 grounded，也没有丢失任何答案。

## 理解检查

1. 稳定 tie-break 对测试和事故分析有什么价值？
2. 使用 token set 会丢失什么信息？
3. 高 overlap 能证明 entailment 吗？
4. 哪些控制保护文件系统，哪些保护回答质量？
5. 召回提高但 grounded 误报增加时，下一步检查什么？
6. 为什么在加入护栏之前，词形折叠会让更多不受支持的问题被 grounded？
7. 为什么章节标题只在评分时计入，而且只用于默认策略？

## 完成清单

- [ ] 能手算 overlap 分数。
- [ ] 追踪了加载、分块、分词、排序、限制。
- [ ] 运行了检索测试。
- [ ] 新增多文档或多语言回归用例。
- [ ] 能解释本系统的 precision/recall。
- [ ] 能说出至少三个词法基线限制。
- [ ] 运行了带标签的公开检索评估，并能解释每个已知遗漏。

## 延伸阅读

- [Python pathlib](https://docs.python.org/zh-cn/3/library/pathlib.html)
- [scikit-learn 文本特征](https://scikit-learn.org/stable/modules/feature_extraction.html#text-feature-extraction)
- [Ranked retrieval evaluation](https://nlp.stanford.edu/IR-book/html/htmledition/evaluation-of-ranked-retrieval-results-1.html)
- [Snowball 英文（Porter2）词干算法](https://snowballstem.org/algorithms/english/stemmer.html)
- [Stemming and lemmatization](https://nlp.stanford.edu/IR-book/html/htmledition/stemming-and-lemmatization-1.html)
- [Okapi BM25 与词项加权](https://nlp.stanford.edu/IR-book/html/htmledition/okapi-bm25-a-non-binary-model-1.html)

---

**上一课：[第 01 课](../01-grounded-qa/README.md)** · **下一课：[第 03 课：设计协作角色](../03-role-design/README.md)**
