import { useEffect, useRef, useState, type FormEvent } from "react";
import results from "./adaptiveResults.json";
import "./intelligence.css";

export type HistoryTrace = {
  decision: string;
  score: number;
  categories: string[];
  retrieved: boolean;
  selected: { category: string; rank: number; confidence: number | null; relevance: number }[];
  utility: {
    influence: boolean;
    excluded: Record<string, number>;
    conflict: boolean;
    clarification: boolean;
  };
};
const pct = (value: number) => Math.round(100 * value) + "%";
const list = (value: string) =>
  value
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean);
const date = (value: string) =>
  new Date(value).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
const names: Record<string, string> = {
  historical: "历史版本",
  ready: "可开始",
  blocked: "等待前置任务",
  completed: "已完成",
  low: "低",
  normal: "普通",
  high: "高",
  deadline: "即将到期",
  task: "未完成任务",
  stale: "项目长期未更新",
  review: "偏好待确认",
  decision: "决策待确认",
  conflict: "时间冲突",
  reminder: "记录即将过期",
  follow_up: "决策需要反馈",
  profile: "档案",
  project: "项目",
  episodic: "经历",
  decisions: "决策",
  inferred: "推断",
  disputed: "有争议",
  outdated: "已过期",
  low_confidence: "低置信",
  irrelevant: "相关性不足",
  shadowed: "更具体的偏好优先",
  budget: "超出预算",
  duplicate: "重复",
  known: "已确认",
  superseded: "已替代",
  expired: "已过期",
  temporary: "临时",
  future: "尚未生效",
  helpful: "有用",
  dismiss: "忽略",
  snooze: "明天再提醒",
  unhelpful: "无用",
  created: "已创建",
  confirmed: "已确认",
  edited: "已修改",
  NO_HISTORY: "不检索",
  SESSION_ONLY: "仅本次",
  ASK_CLARIFICATION: "需要澄清",
  RETRIEVE_PROFILE: "检索档案",
  RETRIEVE_PROJECT: "检索项目",
  RETRIEVE_MULTIPLE: "综合检索",
  RETRIEVE_EPISODIC: "检索经历",
  RETRIEVE_DECISIONS: "检索决策",
};
function suggestion(trigger: string, zh: boolean) {
  const messages: Record<string, [string, string]> = {
    deadline: ["Check a deadline and its prerequisites.", "查看截止时间及前置任务。"],
    task: ["Review an open task without a due date.", "核对未设截止日期的未完成任务。"],
    stale: ["Review a project with no recent recorded activity.", "核对近期没有记录更新的项目。"],
    decision: ["Review a pending decision.", "核对待确认的决策。"],
    review: ["Review a proposed preference in Profile & memories.", "在档案与记忆中核对偏好提议。"],
    conflict: ["Two or more tasks share a deadline. Review timing.", "多项任务截止时间相同，请核对日程。"],
    reminder: ["Check a memory before its validity ends.", "查看即将失效的记忆。"],
    follow_up: ["Add an outcome to a past choice.", "为之前的选择补充结果。"],
  };
  return messages[trigger]?.[zh ? 1 : 0] ?? trigger;
}
const label = (s: string, zh: boolean) => (zh && names[s] ? names[s] : s.replaceAll("_", " "));
export function HistoryPanel({ trace, zh, target }: { trace: HistoryTrace; zh: boolean; target: string }) {
  const u = trace.utility;
  return (
    <details className="history-panel">
      <summary>{zh ? "为何使用或跳过记忆？" : "Why use or skip history?"}</summary>
      <p>
        {label(trace.decision, zh)} · {zh ? "检索评分" : "Gate score"} {pct(trace.score)}
      </p>
      <p>
        {zh ? "已检索" : "Searched"}:{" "}
        {trace.retrieved ? trace.categories.map((c) => label(c, zh)).join(" · ") : "—"}
      </p>
      <p>{u.influence ? (zh ? "采用了以下证据" : "Evidence used") : zh ? "未使用记忆" : "No memory used"}</p>
      {trace.selected.map((item) => (
        <p key={item.rank}>
          #{item.rank} {label(item.category, zh)} · {zh ? "相关性" : "Relevance"} {pct(item.relevance)} ·{" "}
          {zh ? "声明置信度" : "Declared confidence"} {item.confidence === null ? "—" : pct(item.confidence)}
        </p>
      ))}
      <p>
        {zh ? "排除" : "Excluded"}:{" "}
        {Object.entries(u.excluded)
          .map(([k, v]) => label(k, zh) + " × " + v)
          .join(" · ") || "—"}
      </p>
      {u.conflict && <p>{zh ? "存在冲突，请核实记录。" : "Conflicting records need review."}</p>}
      <a href={"#" + target}>{zh ? "查看并更正记忆" : "Inspect or correct memories"}</a>
    </details>
  );
}

type Choice = {
  id: string;
  revision: number;
  decision: {
    selected: string;
    context: string;
    rationale: string;
    timestamp: string;
    feedback?: string;
    outcome?: string;
  };
  rejected: string[];
};
type Estimate = { status: string; ranking: string[]; confidence: number; evidence: string[]; reason: string };
type Moment = {
  id: string;
  revision: number;
  at: string;
  status: string;
  key: string;
  value: string;
  source: string;
  expiry?: string;
  superseded_by?: string;
};
type Policy = {
  enabled: boolean;
  daily_limit: number;
  quiet_start: number;
  quiet_end: number;
  cooldown_hours: number;
  zone_minutes: number;
  minimum_confidence: number;
  muted_projects: string[];
};
type Inbox = {
  owner_id: string;
  state: {
    revision: number;
    policy: Policy;
    receipts: { id: string; at: string; trigger: string; feedback?: string }[];
  };
  recommendations: { id: string; trigger: string; reference: string; confidence: number; priority: number }[];
};
type Tool = { name: string; capability: string; timeout_seconds: number; approval: string; attempts: number };
type Task = {
  project: string | null;
  waiting: number;
  conflict: boolean;
  id: string;
  title: string;
  priority?: string;
  status: string;
  due_at: string | null;
  revision: number;
  project_id: string | null;
};
type Tab = "timeline" | "decisions" | "suggestions" | "tools" | "evaluation";
type Props = {
  token: string;
  zh: boolean;
  onChanged: () => Promise<void>;
  onLock: () => void;
  openReview: () => void;
};
const tabs: [Tab, string, string][] = [
  ["timeline", "Timeline", "时间线"],
  ["decisions", "Decisions", "决策"],
  ["suggestions", "Suggestions", "主动建议"],
  ["tools", "Tools", "工具"],
  ["evaluation", "Evaluation", "评估"],
];
const base = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "") + "/api/v1/personal";

export function Intelligence({ token, zh, onChanged, onLock, openReview }: Props) {
  const t = (en: string, cn: string) => (zh ? cn : en);
  const [tab, setTab] = useState<Tab>("decisions");
  const [context, setContext] = useState("");
  const [alternatives, setAlternatives] = useState("");
  const [constraints, setConstraints] = useState("");
  const [exclude, setExclude] = useState("");
  const [recording, setRecording] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [choices, setChoices] = useState<Choice[]>([]);
  const [timeline, setTimeline] = useState<Moment[]>([]);
  const [inbox, setInbox] = useState<Inbox | null>(null);
  const [tools, setTools] = useState<Tool[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const [message, setMessage] = useState("");
  const flight = useRef<AbortController | null>(null);
  const callbacks = useRef({ onChanged, onLock });
  useEffect(() => {
    callbacks.current = { onChanged, onLock };
  });
  async function run(action: (request: <T>(path: string, body?: unknown) => Promise<T>) => Promise<void>) {
    flight.current?.abort();
    const controller = new AbortController();
    flight.current = controller;
    const { signal } = controller;
    setBusy(true);
    setError(false);
    setMessage("");
    try {
      await action(async <T,>(path: string, body?: unknown) => {
        const r = await fetch(base + path, {
          method: body === undefined ? "GET" : "POST",
          signal,
          headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        signal.throwIfAborted();
        if (r.status === 401 || r.status === 403) {
          callbacks.current.onLock();
          throw new Error();
        }
        if (!r.ok) throw new Error();
        const value = await r.json();
        signal.throwIfAborted();
        return value as T;
      });
    } catch {
      if (!signal.aborted) setError(true);
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }
  function refresh(next: Tab) {
    setEstimate(null);
    setFeedback("");
    return run(async (request) => {
      if (next === "decisions") setChoices(await request<Choice[]>("/decisions"));
      if (next === "timeline") setTimeline(await request<Moment[]>("/timeline"));
      if (next === "suggestions") setInbox(await request<Inbox>("/inbox"));
      if (next === "tools") {
        setTools(await request<Tool[]>("/tools/registry"));
        setTasks(await request<Task[]>("/agenda"));
      }
    });
  }
  useEffect(() => {
    const controller = new AbortController();
    flight.current = controller;
    const { signal } = controller;
    async function loadDecisions() {
      try {
        const response = await fetch(base + "/decisions", {
          signal,
          headers: { Authorization: "Bearer " + token },
        });
        signal.throwIfAborted();
        if (response.status === 401 || response.status === 403) callbacks.current.onLock();
        if (!response.ok) throw new Error();
        const rows = await response.json();
        if (!signal.aborted && Array.isArray(rows)) setChoices(rows);
      } catch {
        if (!signal.aborted) setError(true);
      } finally {
        if (!signal.aborted) setBusy(false);
      }
    }
    void loadDecisions();
    return () => flight.current?.abort();
  }, [token]); // A language change must not request private records again.
  function mutation(path: string, body: unknown) {
    void run(async (request) => {
      const result = await request<{ outcome?: string }>(path, body);
      setEstimate(null);
      setFeedback("");
      setRecording(false);
      const pending = t("Pending review in Profile & memories.", "待审核，请在档案与记忆中确认。");
      setMessage(
        result.outcome === "duplicate"
          ? t("Already recorded.", "已有相同记录。")
          : result.outcome === "forgotten"
            ? t("Previously forgotten.", "此前已遗忘。")
            : pending,
      );
      if (tab === "decisions") setChoices(await request<Choice[]>("/decisions"));
      await callbacks.current.onChanged();
    });
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const common = { context, alternatives: list(alternatives), constraints: list(constraints) };
    if (recording) {
      mutation("/decisions", {
        ...common,
        selected: form.get("chosen"),
        rationale: form.get("why"),
        timestamp: new Date(String(form.get("date"))).toISOString(),
      });
    } else
      void run(async (request) => {
        setEstimate(null);
        setEstimate(await request<Estimate>("/decisions/compare", { ...common, exclude: list(exclude) }));
      });
  }
  function updateInbox(route: string, change: object = {}) {
    if (!inbox) return;
    void run(async (request) =>
      setInbox(
        await request<Inbox>("/inbox/" + route, {
          owner_id: inbox.owner_id,
          revision: inbox.state.revision,
          ...change,
        }),
      ),
    );
  }
  const options = list(alternatives);
  const p = inbox?.state.policy;
  return (
    <section className="intelligence" aria-label={t("Personal intelligence", "个人智能")} aria-busy={busy}>
      <div className="intel-head">
        <h3>{t("Personal intelligence", "个人智能")}</h3>
        {tab !== "evaluation" && (
          <button disabled={busy} onClick={() => void refresh(tab)}>
            {t("Refresh", "刷新")}
          </button>
        )}
      </div>
      <nav aria-label={t("Workspace views", "视图")}>
        {tabs.map(([key, en, cn]) => (
          <button
            key={key}
            aria-pressed={tab === key}
            disabled={busy}
            onClick={() => {
              setTab(key);
              void refresh(key);
            }}
          >
            {t(en, cn)}
          </button>
        ))}
      </nav>
      {error && (
        <p role="alert">
          {t(
            "Request failed. Check the values or refresh and review the latest revision.",
            "请求失败，请检查输入或刷新核对最新版本。",
          )}
        </p>
      )}
      {message && <p role="status">{message}</p>}
      <fieldset disabled={busy}>
        {tab === "decisions" && (
          <>
            <h4>{recording ? t("Record a decision", "记录决策") : t("Compare alternatives", "比较选项")}</h4>
            <p>{t("Estimates use only reviewed decisions.", "仅使用已审核的决策进行估计。")}</p>
            <form onSubmit={submit} onChange={() => setEstimate(null)}>
              <label>
                {t("Context", "情境")}
                <input
                  maxLength={340}
                  value={context}
                  required
                  onChange={(e) => setContext(e.target.value)}
                  placeholder={t("e.g., Choose a storage engine for the project", "例如：为项目选择存储引擎")}
                />
              </label>
              <label>
                <span>
                  {t("Alternatives", "备选项")}
                  <small>{t("(comma separated)", "（逗号分隔）")}</small>
                </span>
                <input
                  value={alternatives}
                  required
                  onChange={(e) => setAlternatives(e.target.value)}
                  placeholder={t("e.g., SQLite, PostgreSQL, MySQL", "例如：SQLite，PostgreSQL，MySQL")}
                />
              </label>
              <label>
                {t("Constraints", "约束")}
                <input
                  value={constraints}
                  onChange={(e) => setConstraints(e.target.value)}
                  placeholder={t(
                    "e.g., local-first, low maintenance, open source",
                    "例如：本地优先，易维护，开源",
                  )}
                />
              </label>
              {recording ? (
                <>
                  <label>
                    {t("Chosen option", "已选")}
                    <select name="chosen" required>
                      {options.map((o, i) => (
                        <option key={i}>{o}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t("Reason", "理由")}
                    <input name="why" required maxLength={320} />
                  </label>
                  <label>
                    {t("Decision date", "决策日期")}
                    <input name="date" required type="datetime-local" />
                  </label>
                </>
              ) : (
                options.length >= 2 && (
                  <label>
                    {t("Exclude options", "排除选项")}
                    <input value={exclude} onChange={(e) => setExclude(e.target.value)} />
                  </label>
                )
              )}
              <div className="intel-actions">
                <button className="primary" disabled={options.length < 2 || options.length > 8}>
                  {recording ? t("Submit for review", "提交审核") : t("Compare", "比较")}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setRecording(!recording);
                    setEstimate(null);
                  }}
                >
                  {recording ? t("Cancel", "取消") : t("Record a decision", "记录决策")}
                </button>
              </div>
            </form>
            {estimate && (
              <div role="status">
                {estimate.status === "abstain" ? (
                  t("Not enough evidence to recommend a choice.", "依据不足，暂不推荐。")
                ) : (
                  <>
                    <strong>
                      {t("Estimate, not a fact: ", "推测，非事实：")}
                      {estimate.ranking.join(" › ")}
                    </strong>
                    <p>
                      {t("Heuristic confidence", "启发式置信度")} {pct(estimate.confidence)}
                    </p>
                    {estimate.evidence.map((x) => (
                      <code key={x}>{x} </code>
                    ))}
                  </>
                )}
              </div>
            )}
            <hr />
            <h4>{t("Decision history", "决策历史")}</h4>
            {!busy && !choices.length && (
              <p>
                {t(
                  "No reviewed choices yet. Record a decision, then confirm it below.",
                  "暂无已审核的决策。记录后请在下方确认。",
                )}
              </p>
            )}
            {choices.map((c) => (
              <div className="intel-row" key={c.id}>
                <div>
                  <strong>{c.decision.selected}</strong>
                  <p>{c.decision.context}</p>
                  <details>
                    <summary>{t("Details", "详情")}</summary>
                    {c.decision.rationale}
                    <p>
                      {t("Rejected", "未选")}: {c.rejected.join(", ")}
                    </p>
                    {c.decision.feedback && (
                      <p>
                        {c.decision.outcome}: {c.decision.feedback}
                      </p>
                    )}
                  </details>
                </div>
                <time>{date(c.decision.timestamp)}</time>
                <button onClick={() => setFeedback(feedback === c.id ? "" : c.id)}>
                  {t("Feedback", "反馈")}
                </button>
                {feedback === c.id && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const form = new FormData(e.currentTarget);
                      mutation("/decisions/" + c.id + "/feedback", {
                        expected_revision: c.revision,
                        outcome: form.get("outcome"),
                        note: form.get("note"),
                      });
                    }}
                  >
                    <label>
                      {t("Outcome", "结果")}
                      <select name="outcome">
                        <option value="positive">{t("Positive", "正面")}</option>
                        <option value="mixed">{t("Mixed", "好坏参半")}</option>
                        <option value="negative">{t("Negative", "负面")}</option>
                      </select>
                    </label>
                    <label>
                      {t("What happened?", "实际情况")}
                      <input name="note" maxLength={220} required />
                    </label>
                    <button>{t("Submit for review", "提交审核")}</button>
                  </form>
                )}
              </div>
            ))}
          </>
        )}
        {tab === "timeline" && (
          <>
            <h4>{t("Preference changes", "偏好变化")}</h4>
            <p>
              {t(
                "Reviewed revisions, newest first. New corrections always require confirmation.",
                "按时间倒序显示审核记录。更正必须重新确认。",
              )}
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const d = new FormData(e.currentTarget);
                const until = String(d.get("until"));
                mutation("/learning/signals", {
                  origin: "correction",
                  key: d.get("key"),
                  quote: d.get("value"),
                  until: until ? new Date(until).toISOString() : null,
                });
              }}
            >
              <label>
                {t("Preference key", "偏好字段")}
                <input name="key" required maxLength={100} placeholder="preferences.language" />
              </label>
              <label>
                {t("New value", "新值")}
                <input name="value" required maxLength={1000} />
              </label>
              <label>
                {t("Valid until", "有效期至")}
                <input type="datetime-local" name="until" />
              </label>
              <button className="primary">{t("Propose correction", "提出更正")}</button>
            </form>
            {!busy && !timeline.length && (
              <p>{t("No reviewed preference history.", "暂无已审核的偏好历史。")}</p>
            )}
            {timeline.map((m) => (
              <div key={m.id + m.revision} className="intel-row">
                <div>
                  <strong>
                    {m.key} · {label(m.status, zh)}
                  </strong>
                  <p>{m.value}</p>
                  <small>
                    {m.source} · r{m.revision} {m.expiry && " → " + date(m.expiry)}
                  </small>
                </div>
                <time>{date(m.at)}</time>
              </div>
            ))}
          </>
        )}
        {tab === "suggestions" && inbox && p && (
          <>
            <h4>{t("Local reminders", "本地提醒")}</h4>
            <p>
              {t(
                "Check on demand. No background messages or tool execution.",
                "仅手动检查，不会后台发送消息或执行工具。",
              )}
            </p>
            <form
              key={inbox.state.revision}
              onSubmit={(e) => {
                e.preventDefault();
                const d = new FormData(e.currentTarget);
                updateInbox("policy", {
                  policy: {
                    ...p,
                    enabled: d.has("enabled"),
                    daily_limit: Number(d.get("limit")),
                    cooldown_hours: Number(d.get("cooldown")),
                    minimum_confidence: Number(d.get("confidence")) / 100,
                    quiet_start: Number(d.get("start")),
                    quiet_end: Number(d.get("end")),
                    zone_minutes: -new Date().getTimezoneOffset(),
                    muted_projects: list(String(d.get("muted"))),
                  },
                });
              }}
            >
              <label>
                {t("Enable suggestions", "启用建议")}
                <input type="checkbox" name="enabled" defaultChecked={p.enabled} />
              </label>
              <label>
                {t("Daily limit", "每日上限")}
                <input type="number" required min={1} max={20} name="limit" defaultValue={p.daily_limit} />
              </label>
              <label>
                {t("Cooldown (hours)", "冷却时间（小时）")}
                <input
                  type="number"
                  required
                  min={1}
                  max={720}
                  name="cooldown"
                  defaultValue={p.cooldown_hours}
                />
              </label>
              <label>
                {t("Min. confidence (%)", "最低置信度（%）")}
                <input
                  type="number"
                  required
                  min={0}
                  max={100}
                  step="any"
                  name="confidence"
                  defaultValue={100 * p.minimum_confidence}
                />
              </label>
              <label>
                {t("Quiet from (hour)", "免打扰开始（时）")}
                <input type="number" required min={0} max={23} name="start" defaultValue={p.quiet_start} />
              </label>
              <label>
                {t("Quiet until (hour)", "免打扰结束（时）")}
                <input type="number" required min={0} max={23} name="end" defaultValue={p.quiet_end} />
              </label>
              <label>
                {t("Muted project IDs", "静音项目 ID")}
                <input name="muted" defaultValue={p.muted_projects.join(", ")} />
              </label>
              <div className="intel-actions">
                <button>{t("Save settings", "保存设置")}</button>
                <button
                  type="button"
                  className="primary"
                  disabled={!p.enabled}
                  onClick={() => updateInbox("check")}
                >
                  {t("Check now", "立即检查")}
                </button>
              </div>
            </form>
            {inbox.recommendations.map((item) => (
              <p key={item.id}>
                <strong>{suggestion(item.trigger, zh)}</strong>
                <small>
                  {item.reference} · {pct(item.confidence)}
                </small>
              </p>
            ))}
            <h4>{t("Notification history", "提醒历史")}</h4>
            {!inbox.state.receipts.length && <p>{t("No reminders delivered.", "尚未推送提醒。")}</p>}
            {[...inbox.state.receipts]
              .reverse()
              .slice(0, 30)
              .map((r) => (
                <div className="intel-row" key={r.id + r.at}>
                  {label(r.trigger, zh)} · {date(r.at)}
                  {r.feedback ? (
                    label(r.feedback, zh)
                  ) : [...inbox.state.receipts].reverse().find((item) => item.id === r.id) !== r ? null : (
                    <div className="intel-actions">
                      {["helpful", "unhelpful", "snooze", "dismiss"].map((k) => (
                        <button key={k} onClick={() => updateInbox("feedback", { id: r.id, feedback: k })}>
                          {label(k, zh)}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
          </>
        )}
        {tab === "tools" && (
          <>
            <h4>{t("Projects & tasks", "项目与任务")}</h4>
            <button onClick={openReview}>
              {t("Open permissions and action review", "打开权限与操作审核")}
            </button>
            {!busy && !tasks.length && (
              <p>
                {t(
                  "No local tasks. Create one in the action workbench.",
                  "暂无本地任务。请在操作工作台创建。",
                )}
              </p>
            )}
            {!!tasks.length && (
              <p>
                {t(
                  "Ready tasks first, then blocked and completed. Sorted by due time and priority.",
                  "可开始的任务排在最前，随后是受阻和已完成的任务。按截止时间和优先级排序。",
                )}
              </p>
            )}
            {tasks.map((task) => (
              <div className="intel-row" key={task.id}>
                <div>
                  <strong>{task.title}</strong>
                  <p>
                    {task.project && task.project + " · "}
                    {label(task.status, zh)} · {label(task.priority ?? "normal", zh)}{" "}
                    {task.due_at && new Date(task.due_at).toLocaleString()}
                    {task.waiting > 0 && " · " + t("Waiting for ", "等待任务数：") + task.waiting}
                    {task.conflict && " · " + label("conflict", zh)}
                  </p>
                </div>
                {task.status === "completed" && (
                  <button
                    onClick={() =>
                      mutation("/learning/signals", {
                        origin: "completed_task",
                        kind: "event",
                        key: "events.task",
                        quote: task.title,
                        task_id: task.id,
                        task_revision: task.revision,
                        project_id: task.project_id,
                      })
                    }
                  >
                    {t("Propose memory", "提议记忆")}
                  </button>
                )}
              </div>
            ))}
            {!!tasks.length && (
              <details>
                <summary>{t("Local agenda report", "本地日程报告")}</summary>
                <textarea
                  readOnly
                  rows={7}
                  aria-label={t("Agenda text", "日程文本")}
                  value={tasks
                    .map((task) =>
                      [
                        task.project,
                        task.due_at && new Date(task.due_at).toLocaleString(),
                        label(task.status, zh),
                        task.title,
                        task.conflict && label("conflict", zh),
                      ]
                        .filter(Boolean)
                        .join(" · "),
                    )
                    .join("\n")}
                />
              </details>
            )}
            <h4>{t("Local capabilities", "本地能力")}</h4>
            {tools.map((tool) => (
              <div className="intel-row" key={tool.name}>
                <strong>{tool.name}</strong>
                <small>
                  {tool.capability} · {tool.approval} · {tool.timeout_seconds}s · {tool.attempts}{" "}
                  {t("attempts", "次尝试")}
                </small>
              </div>
            ))}
          </>
        )}
        {tab === "evaluation" && (
          <>
            <h4>{t("Adaptive Memory Benchmark", "自适应记忆评估")}</h4>
            <p>
              {results.size}{" "}
              {t(
                "fictional questions, offline snapshot. Not your personal data.",
                "个虚构问题，离线评估快照。不使用个人数据。",
              )}
            </p>
            <div className="intel-table">
              <table>
                <thead>
                  <tr>
                    <th>{t("Policy", "策略")}</th>
                    <th>Gate F1</th>
                    <th>Recall@3</th>
                    <th>{t("Utility", "效用")}</th>
                  </tr>
                </thead>
                <tbody>
                  {results.rows.map((r) => (
                    <tr key={r.mode}>
                      <th>{r.mode}</th>
                      <td>{pct(r.gate_f1)}</td>
                      <td>{pct(r.recall_at_k)}</td>
                      <td>{pct(r.utility)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <h4>{t("Choice accuracy · 6 fictional decisions", "选择准确率 · 6 个虚构决策")}</h4>
            {Object.entries(results.choices).map(([name, value]) => (
              <div className="intel-row" key={name}>
                {name}
                <strong>{pct(value)}</strong>
              </div>
            ))}
          </>
        )}
      </fieldset>
    </section>
  );
}
