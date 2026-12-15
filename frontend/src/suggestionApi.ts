// Word pairs a model suggested. They are pending until the owner accepts them.
import { validTerm } from "./equivalenceApi";

export type PendingPair = { id: string; terms: string[] };
export type SuggestionState = {
  revision: number; pending: PendingPair[]; configured: boolean; target_id: string | null;
  disclosure_revision: number; permitted: boolean; max_terms: number; max_pending: number;
};
export type SuggestionResult = { revision: number; pending: PendingPair[]; suggested: number; known: number; dropped: number };

const plainObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object" && !Array.isArray(value);
const count = (value: unknown, least = 0): value is number => Number.isSafeInteger(value) && (value as number) >= least;
const keys = (value: Record<string, unknown>, names: string[]) => Object.keys(value).length === names.length && names.every(name => name in value);
const pair = (value: unknown): value is PendingPair => plainObject(value) && keys(value, ["id", "terms"]) &&
  typeof value.id === "string" && /^[0-9a-f]{32}$/.test(value.id) &&
  Array.isArray(value.terms) && value.terms.length >= 2 && value.terms.length <= 8 && value.terms.every(validTerm);
const pending = (value: unknown): value is PendingPair[] => Array.isArray(value) && value.length <= 50 && value.every(pair);

export const isSuggestionState = (value: unknown): value is SuggestionState => plainObject(value) &&
  keys(value, ["revision", "pending", "configured", "target_id", "disclosure_revision", "permitted", "max_terms", "max_pending"]) &&
  count(value.revision, 1) && pending(value.pending) && typeof value.configured === "boolean" &&
  (value.target_id === null || (typeof value.target_id === "string" && /^[0-9a-f]{64}$/.test(value.target_id))) &&
  count(value.disclosure_revision, 1) && typeof value.permitted === "boolean" && count(value.max_terms, 1) && count(value.max_pending, 1) &&
  // Permission to send always names a target.
  (!value.permitted || value.target_id !== null);
export const isSuggestionResult = (value: unknown): value is SuggestionResult => plainObject(value) &&
  keys(value, ["revision", "pending", "suggested", "known", "dropped"]) && count(value.revision, 1) && pending(value.pending) &&
  count(value.suggested) && count(value.known) && count(value.dropped);
export const isQuestionTerms = (value: unknown): value is { terms: string[] } => plainObject(value) && keys(value, ["terms"]) &&
  Array.isArray(value.terms) && value.terms.every(validTerm);

export const isLanguage = (value: string) => /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$/.test(value);

// Words separated by commas or line breaks. Anything the server would refuse makes the
// whole list invalid, so the owner sees exactly what would be sent.
export function parseWords(raw: string, most: number): string[] | null {
  const words = raw.split(/[,，\n]/).map(item => item.normalize("NFKC").trim()).filter(Boolean);
  if (!words.length || words.length > most || !words.every(validTerm)) return null;
  return new Set(words.map(item => item.toLocaleLowerCase())).size === words.length ? words : null;
}
