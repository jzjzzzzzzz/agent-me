// Owner-defined words that mean the same for retrieval, such as "move" and 搬.
export type EquivalenceGroup = { terms: string[] };
export type EquivalenceSettings = { revision: number; policy: { groups: EquivalenceGroup[] } };

const MAX_GROUPS = 200;
const MAX_TERMS = 8;
const MAX_TERM = 60;
const WORDS = /^[\p{L}\p{M}\p{N} \-'’]+$/u;
const plainObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object" && !Array.isArray(value);
const term = (value: unknown): value is string => typeof value === "string" && value.length > 0 && [...value].length <= MAX_TERM;
// A term the server accepts as typed: it refuses "C++", which would be matched as "C".
export const validTerm = (value: unknown): value is string => term(value) && WORDS.test(value);
const group = (value: unknown): value is EquivalenceGroup => plainObject(value) && Object.keys(value).length === 1 &&
  Array.isArray(value.terms) && value.terms.length >= 2 && value.terms.length <= MAX_TERMS && value.terms.every(term);

export const isEquivalenceSettings = (value: unknown): value is EquivalenceSettings => plainObject(value) &&
  Number.isSafeInteger(value.revision) && (value.revision as number) >= 1 && plainObject(value.policy) &&
  Array.isArray(value.policy.groups) && value.policy.groups.length <= MAX_GROUPS && value.policy.groups.every(group);

// The server compares with casefold; upper then lower is the closest locale-independent match
// ("Straße" and "STRASSE" are the same term).
export const fold = (value: string) => value.toUpperCase().toLowerCase();

// One group per line; terms on a line are separated by "=".
export const formatGroups = (groups: EquivalenceGroup[]) => groups.map(item => item.terms.join(" = ")).join("\n");

// Lines that are blank are skipped. A line with fewer than two terms, or more than the server
// accepts, makes the whole text invalid rather than being dropped silently.
export function parseGroups(raw: string): EquivalenceGroup[] | null {
  const groups: EquivalenceGroup[] = [];
  for (const line of raw.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const terms = line.split("=").map(item => item.normalize("NFKC").trim());
    // The server matches whole words, so it refuses "C++" (which would match "C").
    if (terms.length < 2 || terms.length > MAX_TERMS || !terms.every(item => term(item) && WORDS.test(item))) return null;
    if (new Set(terms.map(fold)).size !== terms.length) return null;
    groups.push({ terms });
  }
  return groups.length <= MAX_GROUPS ? groups : null;
}
