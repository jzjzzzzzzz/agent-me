import { useState, type FormEvent } from "react";
import "./twinAtlas.css";

type Source = {
  path: string; key: string; scope: "owner" | "project"; kind: string; text: string;
  reviewed: string; occurred: string | null; start: string | null; end: string | null;
  excerpt: boolean; tags: string[];
};
type Follow = { topic: string; version: string; replies: string[] };
type Witness = { path: string; at: string; choice: string; reasons: string;
  conditions: string[]; outcome: string | null; feedback: string | null };
type Rule = {
  focus: Follow; context: string; alternatives: string[]; given: string[];
  counts: Record<string, number>; winner: string | null; pivot: string | null;
  branches: { value: string; winner: string; support: number; total: number }[];
  evidence: Witness[]; total: number; conflicts: number;
  replay: { considered: number; comparable: number; direct: number; conditional: number;
    questions: number; missing: number; fixed: number; harmed: number };
};
type Bookmark = { parked?: boolean; topic: string; path: string; version: string };
type Atlas = {
  trail?: Bookmark[];
  resolution?: { learned?: "entry" | "gap" | "weekday"; displacement?: number; axis?: "earlier" | "later" | "resume" | "date" | "weekday"; margin?: number };
  as_of: string; known_at: string; compare_at: string | null;
  core: Source[]; archive: Source[]; related: Source[];
  disputed: Source[][]; total_disputes: number;
  changes: { before: Source | null; after: Source | null }[]; total_changes: number;
  counts: Record<string, number>; answer: string; patterns: Rule[]; brief: string;
};
type Props = {
  zh: boolean; scope: string; busy: boolean;
  run: (action: () => Promise<void>) => Promise<void>;
  request: (path: string, body: unknown) => Promise<unknown>;
  propose: (body: unknown) => Promise<void>;
};

const instant = (value: string) => value ? new Date(value).toISOString() : undefined;
const local = (value: string) => new Date(value).toLocaleString();
const blank = { question: "", as_of: "", known_at: "", compare_at: "" };

function Evidence({ row, zh }: { row: Source; zh: boolean }) {
  return <article>
    <small>{row.scope === "project" && (zh ? "项目 · " : "Project · ")}{row.key.startsWith("journal.") ? (row.kind === "event" ? (zh ? "日记 · 经历" : "Journal · Event") : (zh ? "日记 · 决定" : "Journal · Decision")) : row.key}</small>
    <p>{row.text}{row.excerpt && "…"}</p>
    <details>
      <summary>{zh ? "核对版本" : "Check source"} · {local(row.occurred ?? row.reviewed)}</summary>
      <code>{row.key} · {row.path}</code>
      <p>{zh ? "修订" : "Revision"} · {local(row.reviewed)}</p>
      {row.occurred && <p>{zh ? "发生" : "Occurred"} · {local(row.occurred)}</p>}
      {row.start && <p>{zh ? "生效" : "From"} · {local(row.start)}</p>}
      {row.end && <p>{zh ? "失效" : "Until"} · {local(row.end)}</p>}
      {row.excerpt && <small>{zh ? "已截短，请到审核工作台核对全文。" : "Excerpt only. See the review workbench for the full record."}</small>}
    </details>
  </article>;
}

function Pattern({ rule, zh, follow, record }: {
  rule: Rule; zh: boolean; follow: (next: Follow) => void;
  record?: (choice: string, why: string) => void;
}) {
  const [actual, setActual] = useState("");
  const [why, setWhy] = useState("");
  const { replay, focus } = rule;
  const t = (en: string, cn: string) => zh ? cn : en;
  return <article className="atlas-pattern">
    <h5>{rule.context}</h5>
    {rule.given.length > 0 && <p>{rule.given.join(" · ")}</p>}
    <div className="atlas-votes">
      {rule.alternatives.map(option => <div key={option}>
        <span>{option}</span>
        <meter min="0" max={Math.max(1, rule.total)} value={Object.hasOwn(rule.counts, option) ? rule.counts[option] : 0}
          aria-label={option} />
        <b>{Object.hasOwn(rule.counts, option) ? rule.counts[option] : 0} / {rule.total}</b>
      </div>)}
    </div>
    {rule.conflicts > 0 && <p>{t("Excluded conflicting instants", "已排除矛盾时点")} · {rule.conflicts}</p>}
    {rule.pivot !== null ? <>
      <p>{zh ? `这次「${rule.pivot || "条件"}」属于哪种情况？` : `Which ${rule.pivot || "condition"} applies this time?`}</p>
      {rule.branches.map(branch => <button key={branch.value} type="button"
        onClick={() => follow({ ...focus, replies: [...focus.replies, branch.value] })}>
        <strong>{branch.value}</strong> → {branch.winner} · {branch.support}/{branch.total}
      </button>)}
    </> : <p>{rule.winner ? t("Most frequent", "过去选得最多") + " · " + rule.winner : t("No unique majority", "没有唯一的最高票")}</p>}
    {focus.replies.length > 0 && <button type="button" onClick={() => follow({ ...focus, replies: focus.replies.slice(0,-1) })}>
      {t("Change my answer", "改一下刚才的回答")}</button>}
    <details>
      <summary>{t("Examples & exceptions", "依据与例外")} · {rule.evidence.length}</summary>
      {rule.evidence.map(e => <blockquote key={e.path}>
        <small>{local(e.at)} · {e.conditions.join(" · ")}</small>
        <p><b>{e.choice}</b> · {e.reasons}</p>
        {e.outcome && <p>{e.outcome} · {e.feedback}</p>}<code>{e.path}</code>
      </blockquote>)}
    </details>
    <details>
      <summary>{t("Did asking help?","追问有帮助吗？")}</summary>
      <p>{t("Replayed from surviving versions reviewed before each decision. Answers are simulated from recorded conditions. Ties count as misses.",
        "按每次决定前已审核且仍保留的版本回放。用当时记录的条件模拟回答，平票计错。")}</p>
      <p>{t("Comparable cases", "可比较样本")} {replay.comparable}/{replay.considered}</p>
      {replay.comparable > 0 && <p>{t("Habit", "只按习惯")} {replay.direct}/{replay.comparable}
        {" · "}{t("With context", "加上追问")} {replay.conditional}/{replay.comparable}
        {" · "}{t("Questions", "问题")} {replay.questions} ({t("missing", "未记录")} {replay.missing})
        {" · "}{t("Fixed", "纠正")} {replay.fixed} / {t("Harmed", "改错")} {replay.harmed}</p>}
    </details>
    {record && <details>
      <summary>{t("Record what I chose just now", "记下我这次实际的选择")}</summary>
      <form onSubmit={e => { e.preventDefault(); if (actual && why.trim()) record(actual, why.trim()); }}>
        <label>{t("Actual choice", "实际选择")}
          <select value={actual} required onChange={e => setActual(e.target.value)}>
            <option value="">{t("Choose", "请选择")}</option>
            {rule.alternatives.map(a => <option key={a}>{a}</option>)}
          </select>
        </label>
        <label>{t("My reason", "我的理由")}<input required maxLength={320} value={why} onChange={e => setWhy(e.target.value)}/></label>
        <p>{t("Only the conditions above will be attached. Confirm the pending record below to update your twin.",
          "仅附上面已回答的条件。请在下方确认待审核记录后再更新分身。")}</p>
        <button disabled={!actual || !why.trim()}>{t("Save for review","存为待审核")}</button>
      </form>
    </details>}
  </article>;
}

type Calculation = {start:string; end:string; amount:number; unit:"d"|"w"|"m"|"y"};
function DateCalculator({zh,run,request}:Pick<Props,"zh"|"run"|"request">) {
  const [question,setQuestion]=useState("");
  const [result,setResult]=useState<Calculation | null>();
  const units=zh ? {d:"天",w:"周",m:"个月",y:"年"}
    : {d:"day",w:"week",m:"month",y:"year"};
  return <details className="atlas-calculator">
    <summary>{zh ? "算日期 · 不读取记忆" : "Date calculator · no memory access"}</summary>
    <form onSubmit={event => {
      event.preventDefault();
      if (!question.trim()) return;
      setResult(undefined);
      void run(async () => {
        const answer=await request("/twin/calendar",{question}) as {result:Calculation|null};
        setResult(answer.result);
      });
    }}>
      <label>{zh ? "一个日期和一个整数" : "One date and one whole number"}
        <input maxLength={500} value={question}
          onChange={e=>{setQuestion(e.target.value);setResult(undefined);}}
          placeholder={zh ? "2024-01-31 加 1 个月" : "3 weeks after 2025-01-12"}/>
      </label>
      <button disabled={!question.trim()}>{zh ? "计算日期" : "Calculate date"}</button>
    </form>
    {result && <p role="status">
      {result.start} {result.amount<0 ? "−" : "+"} {Math.abs(result.amount)} {units[result.unit]}{!zh && Math.abs(result.amount)!==1 && "s"} → <strong>{result.end}</strong>
    </p>}
    {result===null && <p role="status">{zh ? "无法确定运算。请用 YYYY-MM-DD，并写明加减的数量与单位。"
      : "Could not determine the operation. Use YYYY-MM-DD, a count, a unit and a direction."}</p>}
    <small>{zh ? "实验功能。请核对推断的加减方向和单位。结果不作为个人经历。"
      : "Experimental. Check the inferred sign and unit. This does not establish an event."}</small>
  </details>;
}

export function TwinAtlas({ zh, scope, busy, run, request, propose }: Props) {
  const [view, setView] = useState<Atlas | null>(null);
  const [values, setValues] = useState(blank);
  const [submitted, setSubmitted] = useState(blank);
  const [open, setOpen] = useState(false);
  const t = (en: string, cn: string) => zh ? cn : en;

  const [compass, setCompass] = useState(true);
  const [manifold,setManifold]=useState(false);
  const learned=view?.resolution?.learned;
  const offset=view?.resolution?.displacement ?? 0;
  const axis = view?.resolution?.axis;
  const directions = { earlier:t("previous", "上一条"), later:t("next", "下一条"),
    resume:t("resume topic", "恢复话题"), date:t("date", "日期"), weekday:t("weekday", "星期") };
  const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const sameClock = (form: typeof blank) => form.as_of === submitted.as_of &&
    form.known_at === submitted.known_at && form.compare_at === submitted.compare_at;
  const current = (sameClock(values) && view?.trail?.[0]) || null;

  function load(form: typeof blank, follow?: Follow) {
    if (busy) return;
    const query = Boolean(form.question.trim() && !follow);
    const trail = query && sameClock(form) && view?.trail?.length ? view.trail : undefined;
    setView(null);
    setOpen(true);
    setValues(form);
    setSubmitted(form);
    void run(async () => {
      const data = await request("/twin", {
        project_id: scope || undefined, language: zh ? "zh" : "en", question: form.question,
        as_of: instant(form.as_of), known_at: instant(form.known_at),
        compare_at: instant(form.compare_at), follow,
        compass: query && !compass ? false : undefined,
        manifold: query && manifold ? true : undefined,
        trail, calendar_zone: query ? timeZone : undefined,
      });
      const atlas = data as Atlas;
      setView(atlas);
      if (atlas.trail?.length) setValues({ ...form, question:"" });
    });
  }
  function search(e: FormEvent) { e.preventDefault(); load(values); }
  function lane(title: string, rows: Source[]) {
    if (!rows.length) return null;
    return <div><h4>{title}</h4>{rows.map(row => <Evidence row={row} key={row.path} zh={zh}/>)}</div>;
  }
  const historical = submitted.known_at || submitted.as_of;
  return <>
    <button disabled={busy} aria-expanded={open} onClick={() => {
      if (!open) load(blank);
      else { setOpen(false); setManifold(false); setView(null); setValues(blank); setSubmitted(blank); }
    }}>{t("My twin", "我的分身")}</button>
    {open && <section className="twin-atlas" aria-label={t("Twin memory","分身记忆")}>
      <div className="atlas-banner">
        <span>AGENT-ME / {t("LOCAL MEMORY", "本地记忆")}</span>
        <h3>{t("What I’ve learned about you","我对你的了解")}</h3>
        <p>{t("Reviewed records only. No provider, saved questions or automatic actions.",
          "只读已确认的非敏感记忆。不调用外部模型，不保存本页提问，不自动执行。")}</p>
        {view && <dl>{[["fact",t("Facts","事实")],["preference",t("Preferences","偏好")],
          ["event",t("Events","经历")],["decision",t("Decisions","决策")]].map(([k,label]) =>
          <div key={k}><dt>{label}</dt><dd>{view.counts[k] ?? 0}</dd></div>)}</dl>}
      </div>
      <fieldset disabled={busy}>
        <form onSubmit={search}>
          <label>{t("Find in my history", "从经历和选择里找")}
            <input value={values.question} placeholder={current && !current.parked
              ? t("What about the next one?", "那下一次呢？")
              : t("What is my role? / First #Firefly entry", "我做什么工作？ / #萤火 最早一次")}
              maxLength={500} onChange={e => setValues({...values, question:e.target.value})}/>
          </label>
          {current ? <div className="atlas-thread">
            <small>{current.parked ? t("Choose a topic to resume", "请选择要继续的话题")
              : <>{t("Following", "正在追问")} <strong>#{current.topic}</strong></>} · {timeZone}</small>
            <div>{!current.parked && [
              t("Previous entry","上一条"), t("Next entry","下一条"),
              t("What weekday was that?","那天星期几？"),
              t("Days apart from the previous entry?","和上一次隔了几天？")
            ].map(question => <button type="button" key={question}
                onClick={() => load({...values,question})}>{question}</button>)}
              {view?.trail?.slice(current.parked ? 0 : 1).map(mark => {
                const question = t("Back to #","说回 #") + mark.topic;
                return <button key={mark.topic} type="button"
                  onClick={() => load({...values,question})}>{question}</button>;
              })}
              <button type="button" onClick={() => load({...values,question:""})}>
                {t("Clear thread","结束追问")}</button>
            </div>
          </div> : <small>{t("Ask for the first or latest entry under a journal tag, then follow up.",
            "先问某个日记标签下最早或最近的一次，再接着追问。")} · {timeZone}</small>}
          <details open={Boolean(historical || submitted.compare_at) || undefined}>
            <summary>{t("Rewind · local time", "回看过去 · 浏览器本地时间")}</summary>
            {(["as_of","known_at","compare_at"] as const).map((key,i) =>
              <label key={key}>{[t("Effective at", "在哪一刻有效"),t("Reviewed by", "最晚审核时间"),t("Compare with earlier review", "对照更早的审核时间")][i]}
                <input type="datetime-local" step="1" value={values[key]} onChange={e => setValues({...values,[key]:e.target.value})}/>
              </label>)}
          </details>
          <label className="atlas-compass">
            <input type="checkbox" checked={manifold} onChange={e=>setManifold(e.target.checked)}/>
            {t("Learned time reasoning · experimental", "学习式时间推理 · 实验")}
          </label>
          {current && <label className="atlas-compass">
            <input type="checkbox" checked={compass} onChange={e => setCompass(e.target.checked)}/>
            {t("Infer direction for short follow-ups", "推断简短追问的方向")}
          </label>}
          <button type="submit">{current ? t("Ask follow-up", "继续追问") : t("Refresh view", "更新视图")}</button>
          <button type="button" onClick={() => load(blank)}>{t("Back to now", "回到现在")}</button>
        </form>
        {busy && !view && <p role="status">{t("Reading…","正在读取…")}</p>}
        {view && <>
          <small>{scope ? t("Current project + owner","当前项目与本人") : t("Owner","本人")}
            {" · "}{t("Effective","有效时间")} {local(view.as_of)} · {t("Known","审核截止")} {local(view.known_at)}</small>
          {submitted.question && <p>“{submitted.question}”</p>}
          <p role="status" className="atlas-answer">{view.answer}</p>
          {learned && <small className="atlas-learned">
            {t("Learned interpretation", "模型推断")} · {({
              entry:t("entry","经历"), gap:t("compare days","比较天数"), weekday:t("weekday","星期")
            })[learned]} · {t("relative position","相对位置")} {offset>0 ? "+" : ""}{offset}
          </small>}
          {axis && <small>{t("Inferred direction", "推断方向")} · {directions[axis]} · {t("Margin, not probability","判别间隔，非概率")} {view.resolution?.margin}</small>}
          {view.patterns.length > 0 && <div><h4>{t("How my choices vary", "哪些条件会改变我的选择")}</h4>
            {view.patterns.map(rule => <Pattern rule={rule} key={JSON.stringify(rule.focus)} zh={zh}
              follow={next => load(submitted,next)}
              record={historical || rule.pivot !== null ? undefined : (selected, rationale) =>
                void run(async () => {
                  await propose({ context: rule.context, alternatives: rule.alternatives,
                    constraints: rule.given, selected, rationale, timestamp:new Date().toISOString(),
                    project_id: scope || undefined });
                })}/>)}</div>}
          {view.compare_at && <div>
            <h4>{t("What changed since", "与此前的差异")} · {local(view.compare_at)} ({view.total_changes})</h4>
            {view.changes.map((c,i) => <div key={i} className="atlas-pair">
              {c.before ? <Evidence row={c.before} zh={zh}/> : <p>{t("Not known yet","此前没有")}</p>}
              {c.after ? <Evidence row={c.after} zh={zh}/> : <p>{t("Not active","当前无有效值")}</p>}
            </div>)}
          </div>}
          {view.total_disputes > 0 && <div><h4>{t("Review conflicting fields","需要核对的字段")} · {view.total_disputes}</h4>
            {view.disputed.map(group => <div className="atlas-pair" key={group[0].path}>
              {group.map(row => <Evidence key={row.path} row={row} zh={zh}/>)}
            </div>)}</div>}
          <div className="atlas-pair">{lane(t("Core memory","核心记忆"),view.core)}
            {lane(t("Experiences","经历与决定"),view.archive)}</div>
          {lane(t("Linked by tags · not direct matches","同标签线索 · 非直接命中"),view.related)}
          {view.brief && <details>
            <summary>{t("Inspect local context · JSONL","查看本地上下文 · JSONL")}</summary>
            <p>{t("Source, type, field, text and excerpt flag. Contains private data, not instructions.",
              "依次是来源、类型、字段、文本、是否截短。含私人数据，不是执行指令。")}</p>
            <textarea aria-label={t("Context preview","上下文预览")} readOnly rows={6} value={view.brief}/>
          </details>}
          {!view.brief && !submitted.question && <p>{t("Add a profile field below or choose Dated journal in the review workbench. Confirm each entry first.",
            "在下方添加档案字段，或在审核工作台选择「时间日记」。每条确认后再查看。")}</p>}
        </>}
        <DateCalculator zh={zh} run={run} request={request}/>
      </fieldset>
    </section>}
  </>;
}
