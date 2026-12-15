import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { messages } from "./i18n";
import { ReviewWorkbench } from "./ReviewWorkbench";
import { isSuggestionState, parseWords } from "./suggestionApi";

const e = messages.en.personalWorkspace.equivalence;
const t = messages.en.personalWorkspace.suggestion;
const response = (v: unknown, status = 200) => new Response(JSON.stringify(v), { status });
const TARGET = "a".repeat(64);
const id = (n: number) => String(n).repeat(32);
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function server(permitted = true) {
  const state = {
    equivalents: { revision: 1, policy: { groups: [] as { terms: string[] }[] } },
    suggestions: { revision: 1, pending: [] as { id: string; terms: string[] }[] },
    posts: [] as [string, Record<string, unknown>][],
  };
  const describe = () => ({ ...state.suggestions, configured: permitted, target_id: permitted ? TARGET : null, disclosure_revision: 2, permitted, max_terms: 12, max_pending: 50 });
  const fetcher = vi.fn(async (url: string, options: RequestInit) => {
    const path = url.replace(/^.*\/personal/, "");
    if (options.method === "GET") return response(path === "/retrieval/equivalents" ? state.equivalents : path === "/retrieval/equivalents/suggestions" ? describe() : []);
    const body = JSON.parse(options.body as string);
    state.posts.push([path, body]);
    if (path === "/retrieval/equivalents/suggestions/terms") return response({ terms: ["move", "Berlin"] });
    if (path === "/retrieval/equivalents/suggestions") {
      state.suggestions = { revision: 2, pending: [{ id: id(1), terms: ["move", "搬"] }, { id: id(2), terms: ["Berlin", "York"] }] };
      return response({ ...state.suggestions, suggested: 2, known: 0, dropped: 1 });
    }
    if (path === "/retrieval/equivalents/suggestions/review") {
      if (body.expected_revision !== state.suggestions.revision) return response({ detail: "Suggestions changed; review them again" }, 409);
      const decided = [...body.accept.map((item: { id: string }) => item.id), ...body.discard];
      state.equivalents = { revision: state.equivalents.revision + body.accept.length, policy: { groups: [...state.equivalents.policy.groups, ...body.accept.map((item: { terms: string[] }) => ({ terms: item.terms }))] } };
      state.suggestions = { revision: state.suggestions.revision + 1, pending: state.suggestions.pending.filter(item => !decided.includes(item.id)) };
      return response({ suggestions: state.suggestions, equivalents: state.equivalents });
    }
    throw new Error(`Unexpected suggestion fixture ${path}`);
  });
  vi.stubGlobal("fetch", fetcher); return { state, fetcher };
}
const mount = () => render(<ReviewWorkbench token="fictional-token" text={messages.en.personalWorkspace} maxQuestionChars={8000} onLock={vi.fn()} />);
async function idle() { await waitFor(() => expect(screen.getByRole("button", { name: "Refresh workbench" })).toBeEnabled()); }
async function open() {
  await screen.findByRole("button", { name: e.open }); await idle();
  fireEvent.click(screen.getByRole("button", { name: e.open }));
  const pane = await screen.findByRole("region", { name: t.title }); await idle(); return pane;
}

it("sends only the reviewed words after consent, and a pair counts only once accepted", async () => {
  const { state } = server(); mount();
  let pane = await open();
  expect(within(pane).getByText(t.none)).toBeInTheDocument();
  const send = () => within(pane).getByRole("button", { name: t.send });
  fireEvent.change(within(pane).getByRole("textbox", { name: t.question }), { target: { value: "When did I move to Berlin?" } });
  fireEvent.click(within(pane).getByRole("button", { name: t.show })); await idle();
  // Showing the words is local, and the question itself is never part of the send.
  expect(state.posts).toEqual([["/retrieval/equivalents/suggestions/terms", { question: "When did I move to Berlin?" }]]);
  const words = within(pane).getByRole("textbox", { name: t.words });
  expect(words).toHaveValue("move, Berlin");
  fireEvent.change(within(pane).getByRole("textbox", { name: t.language }), { target: { value: "zh" } });
  expect(send()).toBeDisabled();
  fireEvent.click(within(pane).getByRole("checkbox", { name: t.consent }));
  expect(send()).toBeEnabled();
  // Editing the words withdraws the consent given for the earlier list.
  fireEvent.change(words, { target: { value: "move" } });
  expect(send()).toBeDisabled();
  fireEvent.change(words, { target: { value: "C++" } });
  expect(within(pane).getByRole("alert")).toHaveTextContent(t.invalid);
  fireEvent.change(words, { target: { value: "move" } });
  fireEvent.click(within(pane).getByRole("checkbox", { name: t.consent }));
  fireEvent.click(send()); await idle();
  expect(state.posts[1]).toEqual(["/retrieval/equivalents/suggestions", {
    terms: ["move"], language: "zh", expected_revision: 1, expected_disclosure_revision: 2, reviewed_target_id: TARGET, allow_provider: true,
  }]);
  pane = screen.getByRole("region", { name: t.title });
  expect(within(pane).getByRole("status")).toHaveTextContent(`${t.suggested}: 2 · ${t.known}: 0 · ${t.dropped}: 1`);
  expect(within(pane).getByRole("checkbox", { name: t.consent })).not.toBeChecked();
  expect(state.equivalents.policy.groups).toEqual([]);

  // Correct one suggestion and accept it; discard the over-broad one.
  const pairs = within(pane).getAllByRole("textbox", { name: t.pair });
  expect(pairs.map(item => (item as HTMLInputElement).value)).toEqual(["move = 搬", "Berlin = York"]);
  fireEvent.change(pairs[0], { target: { value: "move = 搬家" } });
  // Unsaved text in the word pair box blocks accepting, so accepting cannot discard it.
  const box = screen.getByRole("textbox", { name: e.groups });
  fireEvent.change(box, { target: { value: "cat = 猫" } });
  expect(within(pane).getByRole("button", { name: `${t.accept}: move = 搬` })).toBeDisabled();
  expect(within(pane).getByText(t.unsaved)).toBeInTheDocument();
  fireEvent.change(box, { target: { value: "" } });
  fireEvent.click(within(pane).getByRole("button", { name: `${t.accept}: move = 搬` })); await idle();
  expect(state.posts[2]).toEqual(["/retrieval/equivalents/suggestions/review", {
    expected_revision: 2, expected_equivalents_revision: 1, accept: [{ id: id(1), terms: ["move", "搬家"] }], discard: [],
  }]);
  // The accepted pair appears among the saved groups, so a later save keeps it.
  expect(screen.getByRole("textbox", { name: e.groups })).toHaveValue("move = 搬家");
  fireEvent.click(screen.getByRole("button", { name: `${t.discard}: Berlin = York` })); await idle();
  expect(state.posts[3][1]).toMatchObject({ expected_revision: 3, expected_equivalents_revision: 2, accept: [], discard: [id(2)] });
  expect(state.equivalents.policy.groups).toEqual([{ terms: ["move", "搬家"] }]);
  expect(screen.getByText(t.none)).toBeInTheDocument();
});

it("asks for consent again after a failed send, a new language, or a new provider target", async () => {
  const { state, fetcher } = server(); mount();
  const pane = await open();
  const box = () => within(pane).getByRole("checkbox", { name: t.consent });
  const send = () => within(pane).getByRole("button", { name: t.send });
  fireEvent.change(within(pane).getByRole("textbox", { name: t.words }), { target: { value: "move" } });
  fireEvent.change(within(pane).getByRole("textbox", { name: t.language }), { target: { value: "zh" } });
  fireEvent.click(box()); expect(send()).toBeEnabled();
  // The language code is part of what is sent.
  fireEvent.change(within(pane).getByRole("textbox", { name: t.language }), { target: { value: "ja" } });
  expect(box()).not.toBeChecked(); expect(send()).toBeDisabled();
  fireEvent.click(box());
  const real = fetcher.getMockImplementation()!;
  fetcher.mockImplementation(async (url: string, options: RequestInit) =>
    options.method === "POST" && url.endsWith("/suggestions") ? response({ detail: "Disclosure policy changed; review it again" }, 409) : real(url, options));
  fireEvent.click(send()); await idle();
  expect(state.posts).toHaveLength(0);
  expect(box()).not.toBeChecked(); expect(send()).toBeDisabled();
  // A tick given for one target does not carry over to another.
  fetcher.mockImplementation(real);
  fireEvent.click(box()); expect(send()).toBeEnabled();
  fetcher.mockImplementation(async (url: string, options: RequestInit) => {
    const reply = await real(url, options);
    return options.method === "GET" && url.endsWith("/suggestions") ? response({ ...await reply.json(), target_id: "b".repeat(64), disclosure_revision: 3 }) : reply;
  });
  fireEvent.click(screen.getByRole("button", { name: "Refresh workbench" })); await idle();
  expect(box()).not.toBeChecked(); expect(send()).toBeDisabled();
});

it("keeps the owner's words when a question has none, and forgets an edit once its pair is decided", async () => {
  const { state, fetcher } = server(); mount();
  const pane = await open();
  const real = fetcher.getMockImplementation()!;
  fetcher.mockImplementation(async (url: string, options: RequestInit) => url.endsWith("/suggestions/terms") ? response({ terms: [] }) : real(url, options));
  const words = within(pane).getByRole("textbox", { name: t.words });
  fireEvent.change(words, { target: { value: "keep, these" } });
  fireEvent.change(within(pane).getByRole("textbox", { name: t.question }), { target: { value: "When did I?" } });
  fireEvent.click(within(pane).getByRole("button", { name: t.show })); await idle();
  expect(words).toHaveValue("keep, these");
  expect(within(pane).getByText(t.noWords)).toBeInTheDocument();
  fetcher.mockImplementation(real);
  const ask = async () => {
    fireEvent.change(within(pane).getByRole("textbox", { name: t.language }), { target: { value: "zh" } });
    fireEvent.click(within(pane).getByRole("checkbox", { name: t.consent }));
    fireEvent.click(within(pane).getByRole("button", { name: t.send })); await idle();
  };
  await ask();
  fireEvent.change(within(pane).getAllByRole("textbox", { name: t.pair })[0], { target: { value: "move = 搬家" } });
  fireEvent.click(within(pane).getByRole("button", { name: `${t.accept}: move = 搬` })); await idle();
  // The provider suggests the same pair again, under the same id.
  state.suggestions = { ...state.suggestions, revision: 1 };
  await ask();
  expect(within(pane).getAllByRole("textbox", { name: t.pair })[0]).toHaveValue("move = 搬");
});

it("cannot send while suggestions are not permitted", async () => {
  const { state } = server(false); mount();
  const pane = await open();
  expect(within(pane).getByText(t.off)).toBeInTheDocument();
  fireEvent.change(within(pane).getByRole("textbox", { name: t.words }), { target: { value: "move" } });
  fireEvent.change(within(pane).getByRole("textbox", { name: t.language }), { target: { value: "zh" } });
  expect(within(pane).getByRole("checkbox", { name: t.consent })).toBeDisabled();
  expect(within(pane).getByRole("button", { name: t.send })).toBeDisabled();
  expect(state.posts).toEqual([]);
});

it("validates the words and the server's description of consent", () => {
  expect(parseWords("move, Berlin，搬\n", 12)).toEqual(["move", "Berlin", "搬"]);
  for (const raw of ["", " , ", "C++", "move, MOVE", "Straße, STRASSE", "ΟΔΟΣ, οδοσ", "x".repeat(61), Array.from({ length: 13 }, (_, i) => `w${i}`).join(",")]) expect(parseWords(raw, 12)).toBeNull();
  const valid = { revision: 1, pending: [{ id: id(1), terms: ["move", "搬"] }], configured: true, target_id: TARGET, disclosure_revision: 1, permitted: true, max_terms: 12, max_pending: 50 };
  expect(isSuggestionState(valid)).toBe(true);
  for (const change of [{ target_id: null }, { pending: [{ id: "x", terms: ["a", "b"] }] }, { pending: [{ id: id(1), terms: ["C++", "b"] }] }, { permitted: "yes" }, { extra: 1 }, { revision: 0 }]) {
    expect(isSuggestionState({ ...valid, ...change })).toBe(false);
  }
});
