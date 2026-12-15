import { useState } from "react";
import { parseGroups, type EquivalenceSettings } from "./equivalenceApi";
import type { createPersonalClient } from "./personalApi";
import type { PersonalWorkspaceMessages } from "./personalMessages";
import { isLanguage, parseWords, type PendingPair, type SuggestionResult, type SuggestionState } from "./suggestionApi";

type Action = (client: ReturnType<typeof createPersonalClient>, signal: AbortSignal) => Promise<void>;
// A model proposes word pairs from words the owner chose to send. Nothing here changes
// retrieval until the owner accepts a pair.
export function SuggestionReview({ suggestions, equivalents, text, busy, perform }: {
  suggestions: SuggestionState; equivalents: EquivalenceSettings; text: PersonalWorkspaceMessages; busy: boolean;
  perform: (action: Action, mutation?: boolean) => Promise<void>;
}) {
  const t = text.suggestion;
  const [question, setQuestion] = useState("");
  const [raw, setRaw] = useState("");
  const [language, setLanguage] = useState("");
  const [consent, setConsent] = useState(false);
  const [result, setResult] = useState<SuggestionResult | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const words = parseWords(raw, suggestions.max_terms);
  const ready = suggestions.permitted && consent && !!words && isLanguage(language);
  const edited = (item: PendingPair) => {
    const groups = parseGroups(edits[item.id] ?? item.terms.join(" = "));
    return groups?.length === 1 ? groups[0].terms : null;
  };
  async function show() {
    await perform(async (client, signal) => {
      const terms = await client.suggestionTerms(question);
      if (!signal.aborted) { setRaw(terms.join(", ")); setConsent(false); setResult(null); }
    });
  }
  async function send() {
    if (!ready || !words) return;
    await perform(async (client, signal) => {
      const value = await client.suggestPairs(suggestions, words, language, consent);
      if (!signal.aborted) { setResult(value); setConsent(false); }
    }, true);
  }
  async function review(accept: PendingPair[], discard: string[]) {
    await perform(async client => { await client.reviewSuggestions(suggestions, equivalents, accept, discard); }, true);
  }
  return <section aria-label={t.title} className="suggestion-review">
    <h4>{t.title}</h4><p className="review-hint">{t.boundary}</p>
    {!suggestions.permitted && <p>{t.off}</p>}
    <form className="review-form" onSubmit={event => { event.preventDefault(); void show(); }}>
      <label>{t.question}<input maxLength={500} disabled={busy} value={question} onChange={event => setQuestion(event.target.value)} /></label>
      <button disabled={busy || !question.trim()}>{t.show}</button>
    </form>
    <form className="review-form" onSubmit={event => { event.preventDefault(); void send(); }}>
      <label>{t.words}<input maxLength={1000} disabled={busy} value={raw} onChange={event => { setRaw(event.target.value); setConsent(false); }} /></label>
      <p className="review-hint">{t.wordsHint}</p>
      {!!raw.trim() && !words && <p role="alert">{t.invalid}</p>}
      <label>{t.language}<input maxLength={35} disabled={busy} value={language} onChange={event => setLanguage(event.target.value.trim())} /></label>
      <label className="review-checkbox"><input type="checkbox" disabled={busy || !suggestions.permitted} checked={consent} onChange={event => setConsent(event.target.checked)} />{t.consent}</label>
      <button disabled={busy || !ready}>{t.send}</button>
    </form>
    {result && <p role="status">{t.suggested}: {result.suggested} · {t.known}: {result.known} · {t.dropped}: {result.dropped}</p>}
    <h5>{t.pending}</h5>
    {!suggestions.pending.length && <p>{t.none}</p>}
    <ul className="review-list">{suggestions.pending.map(item => {
      const terms = edited(item);
      return <li key={item.id}>
        <label>{t.pair}<input maxLength={600} disabled={busy} value={edits[item.id] ?? item.terms.join(" = ")} onChange={event => setEdits({ ...edits, [item.id]: event.target.value })} /></label>
        <button disabled={busy || !terms} onClick={() => terms && void review([{ id: item.id, terms }], [])}>{t.accept}</button>
        <button disabled={busy} onClick={() => void review([], [item.id])}>{t.discard}</button>
      </li>;
    })}</ul>
  </section>;
}
