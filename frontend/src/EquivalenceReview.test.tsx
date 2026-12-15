import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { messages } from "./i18n";
import { ReviewWorkbench } from "./ReviewWorkbench";

const t = messages.en.personalWorkspace.equivalence;
const response = (v: unknown, status = 200) => new Response(JSON.stringify(v), { status });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function server() {
  const state = { settings: { revision: 1, policy: { groups: [{ terms: ["move", "搬"] }] } }, stale: false, posts: [] as unknown[] };
  const fetcher = vi.fn(async (url: string, options: RequestInit) => {
    const path = url.replace(/^.*\/personal/, "");
    if (options.method === "GET" && path === "/retrieval/equivalents/suggestions") return response({ revision: 1, pending: [], configured: false, target_id: null, disclosure_revision: 1, permitted: false, max_terms: 12, max_pending: 50 });
    if (options.method === "GET") return response(path === "/retrieval/equivalents" ? state.settings : []);
    if (path === "/retrieval/equivalents") {
      const body = JSON.parse(options.body as string);
      state.posts.push(body);
      if (state.stale || body.expected_revision !== state.settings.revision) return response({ detail: "Term equivalents changed; review them again" }, 409);
      state.settings = { revision: state.settings.revision + 1, policy: body.policy };
      return response(state.settings);
    }
    throw new Error(`Unexpected equivalence fixture ${path}`);
  });
  vi.stubGlobal("fetch", fetcher); return { state, fetcher };
}
const mount = () => render(<ReviewWorkbench token="fictional-token" text={messages.en.personalWorkspace} maxQuestionChars={8000} onLock={vi.fn()} />);
async function idle() { await waitFor(() => expect(screen.getByRole("button", { name: "Refresh workbench" })).toBeEnabled()); }
async function open() {
  await screen.findByRole("button", { name: t.open }); await idle();
  fireEvent.click(screen.getByRole("button", { name: t.open }));
  const pane = await screen.findByRole("region", { name: t.title }); await idle(); return pane;
}

it("loads word pairs only on demand and saves the edited groups with the reviewed revision", async () => {
  const { state, fetcher } = server(); mount(); await idle();
  expect(fetcher.mock.calls.some(([url]) => String(url).endsWith("/retrieval/equivalents"))).toBe(false);
  const pane = await open();
  const box = within(pane).getByRole("textbox", { name: t.groups });
  expect(box).toHaveValue("move = 搬");
  fireEvent.change(box, { target: { value: "move = 搬\nlaunch = 上线" } });
  fireEvent.click(within(pane).getByRole("button", { name: t.save })); await idle();
  expect(state.posts).toEqual([{ policy: { groups: [{ terms: ["move", "搬"] }, { terms: ["launch", "上线"] }] }, expected_revision: 1 }]);
  expect(within(pane).getByRole("status")).toHaveTextContent(`${t.saved}: ${t.revision} 2`);
  expect(within(pane).getByText(`${t.revision}: 2`)).toBeInTheDocument();
});

it("refuses an invalid line before sending and reports a changed revision", async () => {
  const { state } = server(); mount();
  const pane = await open();
  const box = within(pane).getByRole("textbox", { name: t.groups });
  fireEvent.change(box, { target: { value: "C++ = Cpp" } });
  expect(within(pane).getByRole("alert")).toHaveTextContent(t.invalid);
  expect(within(pane).getByRole("button", { name: t.save })).toBeDisabled();
  fireEvent.change(box, { target: { value: "launch = 上线" } });
  state.stale = true;
  fireEvent.click(within(pane).getByRole("button", { name: t.save })); await idle();
  expect(state.settings.revision).toBe(1);
  expect(within(pane).queryByRole("status")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: t.close }));
  expect(screen.queryByRole("region", { name: t.title })).toBeNull();
});
