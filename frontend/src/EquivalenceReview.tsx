import { useState } from "react";
import { formatGroups, parseGroups, type EquivalenceSettings } from "./equivalenceApi";
import type { createPersonalClient } from "./personalApi";
import type { PersonalWorkspaceMessages } from "./personalMessages";
import type { SuggestionState } from "./suggestionApi";
import { SuggestionReview } from "./SuggestionReview";

type Action = (client: ReturnType<typeof createPersonalClient>, signal: AbortSignal) => Promise<void>;
export function EquivalenceReview({ settings, suggestions, text, busy, perform }: {
  settings: EquivalenceSettings; suggestions: SuggestionState; text: PersonalWorkspaceMessages; busy: boolean;
  perform: (action: Action, mutation?: boolean) => Promise<void>;
}) {
  const t = text.equivalence;
  const [raw, setRaw] = useState(formatGroups(settings.policy.groups));
  const [shown, setShown] = useState(settings.revision);
  const [saved, setSaved] = useState<number | null>(null);
  // An accepted suggestion changes the groups; show them, so a later save cannot drop it.
  // Accepting is blocked while this box has unsaved text, so that text is not lost here.
  if (shown !== settings.revision) { setShown(settings.revision); if (saved !== settings.revision) setSaved(null); setRaw(formatGroups(settings.policy.groups)); }
  const unsaved = raw !== formatGroups(settings.policy.groups);
  const groups = parseGroups(raw);
  async function save() {
    if (!groups) return;
    await perform(async (client, signal) => {
      const value = await client.saveEquivalents(settings, groups);
      if (!signal.aborted) setSaved(value.revision);
    }, true);
  }
  return <section aria-label={t.title} className="equivalence-review">
    <h4>{t.title}</h4><p className="review-hint">{t.boundary}</p>
    <p>{t.revision}: {settings.revision}</p>
    {!settings.policy.groups.length && <p>{t.none}</p>}
    <form className="review-form" onSubmit={event => { event.preventDefault(); void save(); }}>
      <label>{t.groups}<textarea rows={8} maxLength={16384} disabled={busy} value={raw} onChange={event => { setSaved(null); setRaw(event.target.value); }} /></label>
      <p className="review-hint">{t.hint}</p>
      {!groups && <p role="alert">{t.invalid}</p>}
      <button disabled={busy || !groups}>{t.save}</button>
    </form>
    {saved !== null && <p role="status">{t.saved}: {t.revision} {saved}</p>}
    <SuggestionReview suggestions={suggestions} equivalents={settings} unsaved={unsaved} text={text} busy={busy} perform={perform} />
  </section>;
}
