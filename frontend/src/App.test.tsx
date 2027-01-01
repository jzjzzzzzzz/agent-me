import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { downloadCollaborationRun } from "./exportRun";
import type { CollaborationResponse } from "./api";
import baseline from "./__fixtures__/collaboration/baseline.json";
import verified from "./__fixtures__/collaboration/verified.json";
import { messages, supportedLocales } from "./i18n";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const profileResponse = {
  ok: true,
  json: async () => ({
    name: "My Answer Agent",
    description: "A grounded question-answering agent built from your documents.",
    max_question_chars: 8000,
    external_provider_enabled: false,
  }),
};

it("passes the configured question limit to the private workspace", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () => url.endsWith("/api/v1/profile")
      ? { name: "Synthetic twin", description: "Example", max_question_chars: 42, external_provider_enabled: false, personal_enabled: true }
      : [],
  })));
  render(<App />);
  fireEvent.change(await screen.findByLabelText(/Workspace token/), { target: { value: "synthetic-token" } });
  fireEvent.click(screen.getByRole("button", { name: /Unlock/ }));
  expect(await screen.findByLabelText(/Private question/)).toHaveAttribute("maxlength", "42");
});

it("relocalizes an unlocked private workspace without remounting or refetching it", async () => {
  const privateCalls: Array<[string, RequestInit | undefined]> = [];
  const entry = {
    id: "synthetic-entry",
    key: "profile.alias",
    kind: "preference",
    content: "River <b>Example</b>",
    status: "pending",
    source: "manual",
    updated_at: "2026-01-01",
  };
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/api/v1/profile")) {
      return new Response(JSON.stringify({
        name: "Synthetic twin",
        description: "Example",
        max_question_chars: 8000,
        external_provider_enabled: true,
        personal_enabled: true,
      }), { status: 200 });
    }
    privateCalls.push([url, init]);
    const payload = url.endsWith("/entries") ? [entry]
      : url.endsWith("/history")
        ? [{ id: "synthetic-turn", role: "assistant", content: "Untranslated <i>history</i>" }]
        : {};
    return new Response(JSON.stringify(payload), { status: 200 });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<App />);

  fireEvent.change(await screen.findByLabelText("Workspace token"), {
    target: { value: "synthetic-token" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Unlock" }));
  expect(await screen.findByText("River <b>Example</b>")).toBeInTheDocument();
  expect(screen.getByText("Untranslated <i>history</i>")).toBeInTheDocument();
  expect(screen.queryByText("Example", { selector: "b" })).not.toBeInTheDocument();
  expect(screen.getByRole("list")).toHaveTextContent("Preference");
  expect(screen.getByText("Assistant")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Edit: profile.alias, memory 1" }));
  const contentDraft = screen.getByLabelText("Content");
  const questionDraft = screen.getByLabelText("Private question");
  fireEvent.change(contentDraft, { target: { value: "Edited synthetic draft" } });
  fireEvent.change(questionDraft, { target: { value: "Unsent synthetic question" } });
  const callsBeforeLocaleChange = privateCalls.length;

  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "ja");

  expect(screen.getByRole("region", { name: "プライベートワークスペース" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "編集内容を候補として保存" })).toBeInTheDocument();
  expect(screen.getByLabelText("内容")).toHaveValue("Edited synthetic draft");
  expect(screen.getByLabelText("非公開の質問")).toHaveValue("Unsent synthetic question");
  expect(screen.getByText("River <b>Example</b>")).toBeInTheDocument();
  expect(screen.getByText("Untranslated <i>history</i>")).toBeInTheDocument();
  expect(screen.getByRole("list")).toHaveTextContent("設定・好み");
  expect(screen.getByText("アシスタント")).toBeInTheDocument();
  expect(privateCalls).toHaveLength(callsBeforeLocaleChange);
  expect(Object.keys(window.localStorage)).toEqual(["agent-me-locale"]);
  expect(window.localStorage.getItem("agent-me-locale")).toBe("ja");

  fireEvent.click(screen.getByRole("button", { name: "編集内容を候補として保存" }));
  await waitFor(() => expect(privateCalls.some(([url]) => url.endsWith("/synthetic-entry/edit"))).toBe(true));
  const [, editInit] = privateCalls.find(([url]) => url.endsWith("/synthetic-entry/edit"))!;
  expect(editInit?.headers).toMatchObject({ Authorization: "Bearer synthetic-token" });
  expect(editInit?.body).toBe(JSON.stringify({
    kind: "preference",
    key: "profile.alias",
    content: "Edited synthetic draft",
  }));
});

function routeFetch(chatResponse: object) {
  return vi.fn().mockImplementation((url: string) =>
    url.endsWith("/api/v1/profile")
      ? Promise.resolve(profileResponse)
      : Promise.resolve({ ok: true, json: async () => chatResponse }),
  );
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

const cancellableWorkflows = [
  {
    mode: "standard",
    endpoint: "/api/v1/chat",
    payload: { answer: "Retried chat answer", mode: "extractive", sources: [] },
  },
  { mode: "collaboration", endpoint: "/api/v1/collaborate", payload: baseline },
  { mode: "verified", endpoint: "/api/v1/collaborate", payload: verified },
] as const;

it.each(cancellableWorkflows)("cancels $mode once by keyboard and permits a successful retry", async ({ mode, endpoint, payload }) => {
  window.history.replaceState(null, "", `/?workflow=${mode}`);
  const abort = vi.spyOn(AbortController.prototype, "abort");
  let signal!: AbortSignal;
  let calls = 0;
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    calls += 1;
    if (calls > 1) return Promise.resolve({ ok: true, json: async () => payload });
    signal = init?.signal as AbortSignal;
    return new Promise((_resolve, reject) => {
      signal?.addEventListener("abort", () => reject(new DOMException("Cancelled", "AbortError")), { once: true });
    });
  });
  vi.stubGlobal("fetch", fetcher);
  const { unmount } = render(<App />);
  const user = userEvent.setup();
  const input = screen.getByLabelText(/ask the example/i);
  expect(screen.queryByRole("button", { name: "Cancel request" })).not.toBeInTheDocument();
  await user.type(input, "Synthetic question");
  await user.click(screen.getByRole("button", { name: "Ask" }));

  expect(signal).toBeInstanceOf(AbortSignal);
  expect(signal.aborted).toBe(false);
  expect(fetcher).toHaveBeenLastCalledWith(expect.stringContaining(endpoint), expect.objectContaining({ signal }));
  expect(screen.getByRole("button", { name: "Searching…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Compare workflows" })).toBeDisabled();
  expect(screen.getByRole("radio", { name: "Standard Q&A" })).toBeDisabled();
  // Programmatic or rapid submits must not bypass the disabled button.
  fireEvent.submit(input.closest("form")!);
  expect(calls).toBe(1);

  input.focus();
  await user.tab();
  const cancel = screen.getByRole("button", { name: "Cancel request" });
  expect(cancel).toHaveFocus();
  await user.keyboard("{Enter}");

  expect(signal.aborted).toBe(true);
  expect(abort).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent(messages.en.requestCancelled);
  expect(screen.queryByRole("button", { name: "Cancel request" })).not.toBeInTheDocument();
  expect(input).toHaveFocus();
  expect(input).toHaveValue("Synthetic question");
  expect(input.closest("form")).toHaveAttribute("aria-busy", "false");
  expect(screen.getByRole("button", { name: "Ask" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Compare workflows" })).toBeEnabled();

  await user.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByText((_content, element) => element?.textContent === payload.answer, { selector: ".answer > p" })).toBeInTheDocument();
  expect(calls).toBe(2);
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  unmount();
  expect(abort.mock.contexts.filter((controller) => controller instanceof AbortController && controller.signal === signal)).toHaveLength(1);
});

it.each(cancellableWorkflows)("aborts $mode on unmount without reporting a request failure", async ({ mode }) => {
  window.history.replaceState(null, "", `/?workflow=${mode}`);
  const abort = vi.spyOn(AbortController.prototype, "abort");
  const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);
  let signal!: AbortSignal;
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    signal = init?.signal as AbortSignal;
    return new Promise((_resolve, reject) => {
      signal?.addEventListener("abort", () => reject(new DOMException("Unmounted", "AbortError")), { once: true });
    });
  }));
  const { unmount } = render(<App />);
  fireEvent.change(screen.getByLabelText(/ask the example/i), { target: { value: "Synthetic question" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  await act(async () => unmount());
  expect(signal.aborted).toBe(true);
  expect(abort.mock.contexts.filter((controller) => controller instanceof AbortController && controller.signal === signal)).toHaveLength(1);
  expect(consoleError).not.toHaveBeenCalled();
});

it.each(["success", "network error", "API error"])("ignores late %s from a cancelled request while a retry is pending", async (outcome) => {
  const first = deferred<Response>();
  const retry = deferred<Response>();
  let calls = 0;
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    calls += 1;
    // Deliberately ignore abort to model a late response/body completion.
    return calls === 1 ? first.promise : retry.promise;
  }));
  render(<App />);
  fireEvent.change(screen.getByLabelText(/ask the example/i), { target: { value: "Synthetic question" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel request" }));
  expect(screen.getByRole("button", { name: "Ask" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  await act(async () => {
    if (outcome === "network error") first.reject(new Error("Late network failure"));
    else first.resolve(new Response(JSON.stringify(outcome === "API error"
      ? { detail: "Late API failure" }
      : { answer: "Stale answer", mode: "extractive", sources: [] }), { status: outcome === "API error" ? 503 : 200 }));
  });
  expect(screen.queryByText("Stale answer")).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Searching…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Cancel request" })).toBeEnabled();
  expect(calls).toBe(2);
  await act(async () => retry.resolve(new Response(JSON.stringify({ answer: "Fresh answer", mode: "extractive", sources: [] }))));
  expect(screen.getByText("Fresh answer", { selector: ".answer > p" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ask" })).toBeEnabled();
});

it.each(supportedLocales)("localizes active cancellation and its status in $code", async ({ code }) => {
  vi.stubGlobal("fetch", vi.fn((url: string) => url.endsWith("/api/v1/profile")
    ? Promise.resolve(profileResponse) : new Promise(() => undefined)));
  render(<App />);
  fireEvent.change(screen.getByLabelText(/ask the example/i), { target: { value: "Synthetic question" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  fireEvent.change(screen.getByRole("combobox", { name: "Language" }), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: messages[code].cancelRequest }));
  expect(screen.getByRole("status")).toHaveTextContent(messages[code].requestCancelled);
  expect(screen.getByRole("button", { name: messages[code].ask })).toBeEnabled();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it.each(cancellableWorkflows)("preserves genuine network and structured errors in $mode", async ({ mode }) => {
  window.history.replaceState(null, "", `/?workflow=${mode}`);
  let calls = 0;
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    calls += 1;
    if (calls === 1) return Promise.reject(new Error("Network failure"));
    // An AbortError without our signal being aborted is not an intentional cancellation.
    if (calls === 2) return Promise.reject(new DOMException("Unexpected failure", "AbortError"));
    return Promise.resolve(new Response(JSON.stringify({ detail: "Synthetic API error" }), { status: 503 }));
  }));
  render(<App />);
  fireEvent.change(screen.getByLabelText(/ask the example/i), { target: { value: "Synthetic question" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Request failed");
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Request failed");
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Request failed: Synthetic API error");
  expect(screen.queryByRole("button", { name: "Cancel request" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ask" })).toBeEnabled();
});

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
  document.documentElement.lang = "en";
  document.title = "Agent-Me | An inspectable AI Twin";
  let description = document.querySelector<HTMLMetaElement>('meta[name="description"]');
  if (!description) {
    description = document.createElement("meta");
    description.name = "description";
    document.head.append(description);
  }
  description.content = "Agent-Me — an open-source, auditable AI Twin built with memory, retrieval, multi-agent reasoning, and verification.";
  vi.restoreAllMocks();
});

it("sets useful localized metadata before the profile is available", () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => undefined)));

  render(<App />);

  expect(document.documentElement.lang).toBe("en");
  expect(document.title).toBe(
    "OPEN-SOURCE AI AGENT TWIN | Build a twin that learns from your decisions.",
  );
  expect(document.querySelector('meta[name="description"]')).toHaveAttribute(
    "content",
    expect.stringContaining("AI Twin"),
  );
});

it("submits a question and renders grounded sources", async () => {
  vi.stubGlobal(
    "fetch",
    routeFetch({
      answer: "Start with user goals.",
      mode: "extractive",
      sources: [
        {
          title: "Example",
          path: "example.md",
          excerpt: "Start with user goals.",
          score: 1,
        },
      ],
    }),
  );

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "How do I plan?");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));

  expect(
    await screen.findByText("Start with user goals.", { selector: ".answer > p" }),
  ).toBeInTheDocument();
  expect(screen.getByText("example.md")).toBeInTheDocument();
});

it("switches locale, translates the interface, and remembers the choice", async () => {
  render(<App />);

  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "zh-CN");

  expect(screen.getByRole("heading", { name: "让 AI 从你的经历和选择中认识你。" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "提问" })).toBeDisabled();
  expect(document.documentElement.lang).toBe("zh-CN");
  expect(document.title).toContain("让 AI 从你的经历和选择中认识你。");
  expect(document.querySelector('meta[name="description"]')).toHaveAttribute(
    "content",
    expect.stringContaining("决策理由"),
  );
  expect(window.localStorage.getItem("agent-me-locale")).toBe("zh-CN");
});

it("keeps localized metadata when profile loading fails", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));

  render(<App />);
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "fr");

  await waitFor(() => expect(document.documentElement.lang).toBe("fr"));
  expect(document.title).toContain("Créez un agent de réponse");
  expect(document.title.trim()).not.toBe("");
  expect(document.querySelector('meta[name="description"]')).toHaveAttribute(
    "content",
    expect.stringContaining("Ajoutez des documents Markdown"),
  );
});


it("translates provider mode and explains an empty source list", async () => {
  vi.stubGlobal(
    "fetch",
    routeFetch({
      answer: "The supplied context is insufficient.",
      mode: "openai-compatible",
      sources: [],
    }),
  );

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "Unknown question");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));

  expect(await screen.findByText("provider")).toBeInTheDocument();
  expect(screen.getByText("No matching source excerpts were found.")).toBeInTheDocument();
});

it("shows a structured API error and preserves the previous exchange while retrying", async () => {
  let rejectRequest: ((reason: Error) => void) | undefined;
  let chatCall = 0;
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    chatCall += 1;
    if (chatCall === 1) {
      return Promise.resolve({
        ok: true,
        json: async () => ({ answer: "Old answer", mode: "extractive", sources: [] }),
      });
    }
    return new Promise((_, reject) => {
      rejectRequest = reject;
    });
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<App />);
  const input = screen.getByLabelText(/ask the example/i);
  await userEvent.type(input, "First");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByText("Old answer", { selector: ".answer > p" })).toBeInTheDocument();

  await userEvent.clear(input);
  await userEvent.type(input, "Second");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(screen.getByText("Old answer")).toBeInTheDocument();
  expect(screen.getByText("First", { selector: "summary" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Searching…" })).toBeDisabled();

  rejectRequest?.(new Error("network"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Request failed");
});

it("relocalizes a generic request error without retrying or exposing diagnostics", async () => {
  let chatCalls = 0;
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    chatCalls += 1;
    return Promise.reject(new Error("Synthetic parser diagnostic"));
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "Trigger a generic error");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Request failed");
  expect(alert).not.toHaveTextContent("Synthetic parser diagnostic");
  expect(chatCalls).toBe(1);

  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "zh-CN");
  expect(screen.getByRole("alert")).toHaveTextContent("请求失败");
  expect(screen.getByRole("alert")).not.toHaveTextContent("Synthetic parser diagnostic");
  expect(chatCalls).toBe(1);
});

it("relocalizes an API error while preserving its safe detail", async () => {
  let chatCalls = 0;
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    chatCalls += 1;
    return Promise.resolve({
      ok: false,
      status: 422,
      json: async () => ({
        detail: "Synthetic request limit reached.",
        diagnostics: "Synthetic response body diagnostic",
      }),
    });
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "Trigger an API error");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Request failed: Synthetic request limit reached.");
  expect(alert).not.toHaveTextContent("Synthetic response body diagnostic");
  expect(chatCalls).toBe(1);

  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "ja");
  expect(screen.getByRole("alert")).toHaveTextContent(
    "リクエストに失敗しました: Synthetic request limit reached.",
  );
  expect(screen.getByRole("alert")).not.toHaveTextContent("Synthetic response body diagnostic");
  expect(chatCalls).toBe(1);
});


it("applies the configured public profile and question limit", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        name: "Documentation Helper",
        description: "Answers from reviewed documentation.",
        max_question_chars: 42,
        external_provider_enabled: false,
      }),
    }),
  );

  render(<App />);

  expect(await screen.findByText("Documentation Helper")).toBeInTheDocument();
  expect(screen.getByText("Answers from reviewed documentation.")).toBeInTheDocument();
  await waitFor(() => {
    expect(document.title).toContain("Documentation Helper");
    expect(document.querySelector('meta[name="description"]')).toHaveAttribute(
      "content",
      "Answers from reviewed documentation.",
    );
  });
  expect(screen.getByLabelText(/ask the example/i)).toHaveAttribute("maxlength", "42");
  expect(screen.getByText(/0 \/ 42 characters/)).toBeInTheDocument();
});

it("discloses external provider forwarding before question submission", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        name: "Provider-backed Agent",
        description: "Answers using a configured provider.",
        max_question_chars: 8000,
        external_provider_enabled: true,
      }),
    }),
  );

  render(<App />);

  expect(
    await screen.findByText(
      "Questions, recent conversation history, and retrieved context are forwarded to the configured model provider.",
    ),
  ).toBeInTheDocument();

  await userEvent.click(screen.getByRole("radio", { name: "Role-based multi-agent" }));
  expect(
    screen.getByText(
      "Questions are processed by this deployment and are not sent to an external model provider.",
    ),
  ).toBeInTheDocument();
});

it("uses a conservative disclosure when profile metadata is unavailable", () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => undefined)));

  render(<App />);

  expect(
    screen.getByText(
      "External provider use is not confirmed. Questions may be forwarded to a configured provider.",
    ),
  ).toBeInTheDocument();
});

it("selects standard Q&A when no workflow parameter is present", () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => undefined)));

  render(<App />);

  expect(screen.getByRole("radio", { name: "Standard Q&A" })).toBeChecked();
});

it("selects the workflow from a direct link and falls back for invalid values", () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => undefined)));

  window.history.replaceState(null, "", "/?workflow=collaboration");
  const { unmount } = render(<App />);
  expect(screen.getByRole("radio", { name: "Role-based multi-agent" })).toBeChecked();
  unmount();

  window.history.replaceState(null, "", "/?workflow=verified");
  const verified = render(<App />);
  expect(screen.getByRole("radio", { name: "Verified multi-agent" })).toBeChecked();
  verified.unmount();

  window.history.replaceState(null, "", "/?workflow=not-a-real-mode");
  render(<App />);
  expect(screen.getByRole("radio", { name: "Standard Q&A" })).toBeChecked();
});

it("updates the URL when the workflow changes without reloading and keeps unrelated params", async () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => undefined)));
  window.history.replaceState(null, "", "/?foo=bar");

  render(<App />);
  await userEvent.click(screen.getByRole("radio", { name: "Verified multi-agent" }));

  const params = new URLSearchParams(window.location.search);
  expect(params.get("workflow")).toBe("verified");
  expect(params.get("foo")).toBe("bar");
  expect(window.location.search).not.toMatch(/question|answer|source|run_id/i);
});

it("updates the selected workflow on browser back and forward navigation", async () => {
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => undefined)));

  render(<App />);
  await userEvent.click(screen.getByRole("radio", { name: "Role-based multi-agent" }));
  expect(screen.getByRole("radio", { name: "Role-based multi-agent" })).toBeChecked();

  window.history.replaceState(null, "", "/?workflow=verified");
  window.dispatchEvent(new PopStateEvent("popstate"));
  await waitFor(() =>
    expect(screen.getByRole("radio", { name: "Verified multi-agent" })).toBeChecked(),
  );

  window.history.replaceState(null, "", "/");
  window.dispatchEvent(new PopStateEvent("popstate"));
  await waitFor(() =>
    expect(screen.getByRole("radio", { name: "Standard Q&A" })).toBeChecked(),
  );
});

it("runs the multi-agent lab and renders its ordered operational trace", async () => {
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    return Promise.resolve({
      ok: true,
      json: async () => ({
        run_id: `run_${"b".repeat(32)}`,
        workflow: "planner-researcher-critic-writer",
        mode: "multi-agent-local",
        answer: "Use evidence first.\n\nSources: [example.md]",
        grounded: true,
        sources: [
          {
            title: "Example",
            path: "example.md",
            excerpt: "Use evidence first.",
            score: 1,
          },
        ],
        trace: ["planner", "researcher", "critic", "writer"].map((agent, index) => ({
          sequence: index + 1,
          agent,
          outcome: "completed",
          summary: `${agent} completed its handoff.`,
          metrics: { artifact_count: 1 },
        })),
      }),
    });
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<App />);
  await userEvent.click(screen.getByRole("radio", { name: "Role-based multi-agent" }));
  await userEvent.type(screen.getByLabelText(/ask the example/i), "How should I plan?");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));

  expect(await screen.findByRole("heading", { name: "Collaboration trace" })).toBeInTheDocument();
  expect(screen.getByText("Grounded")).toBeInTheDocument();
  expect(screen.getByText("planner")).toBeInTheDocument();
  expect(screen.getByText(`run_${"b".repeat(32)}`)).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    expect.stringContaining("/api/v1/collaborate"),
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ question: "How should I plan?", workflow: "baseline" }),
    }),
  );
});

it("runs verified collaboration and renders the verifier handoff", async () => {
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
    return Promise.resolve({
      ok: true,
      json: async () => ({
        run_id: `run_${"c".repeat(32)}`,
        workflow: "planner-researcher-critic-writer-verifier",
        mode: "multi-agent-local",
        answer: "Verified answer.\n\nSources: [example.md]",
        grounded: true,
        sources: [],
        trace: ["planner", "researcher", "critic", "writer", "verifier"].map(
          (agent, index) => ({
            sequence: index + 1,
            agent,
            outcome: "completed",
            summary: `${agent} completed its handoff.`,
            metrics: { approved: true },
          }),
        ),
      }),
    });
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<App />);
  await userEvent.click(screen.getByRole("radio", { name: "Verified multi-agent" }));
  await userEvent.type(screen.getByLabelText(/ask the example/i), "Verify this answer");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));

  expect(await screen.findByText("verifier")).toBeInTheDocument();
  expect(screen.getByText("verified multi-agent")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    expect.stringContaining("/api/v1/collaborate"),
    expect.objectContaining({
      body: JSON.stringify({ question: "Verify this answer", workflow: "verified" }),
    }),
  );
});

it("copies the answer and sources as deterministic plain text", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });

  vi.stubGlobal(
    "fetch",
    routeFetch({
      answer: "Start with user goals.",
      mode: "extractive",
      sources: [
        { title: "First", path: "first.md", excerpt: "…", score: 1 },
        { title: "Second", path: "second.md", excerpt: "…", score: 0.5 },
      ],
    }),
  );

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "How do I plan?");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  await screen.findByText("Start with user goals.", { selector: ".answer > p" });

  await userEvent.click(screen.getByRole("button", { name: "Copy answer" }));
  expect(writeText).toHaveBeenCalledWith("Start with user goals.");
  expect(await screen.findByRole("status")).toHaveTextContent("Answer copied to clipboard.");

  await userEvent.click(screen.getByRole("button", { name: "Copy sources" }));
  expect(writeText).toHaveBeenLastCalledWith("First — first.md\nSecond — second.md");
  expect(await screen.findByRole("status")).toHaveTextContent("Sources copied to clipboard.");
});

it("hides the copy sources control when there are no sources", async () => {
  vi.stubGlobal(
    "fetch",
    routeFetch({
      answer: "The supplied context is insufficient.",
      mode: "openai-compatible",
      sources: [],
    }),
  );

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "Unknown question");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  await screen.findByText("The supplied context is insufficient.", { selector: ".answer > p" });

  expect(screen.getByRole("button", { name: "Copy answer" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Copy sources" })).not.toBeInTheDocument();
});

it("shows a safe localized message when the clipboard write fails", async () => {
  const writeText = vi.fn().mockRejectedValue(new DOMException("denied", "NotAllowedError"));
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });

  vi.stubGlobal(
    "fetch",
    routeFetch({
      answer: "Start with user goals.",
      mode: "extractive",
      sources: [],
    }),
  );

  render(<App />);
  await userEvent.type(screen.getByLabelText(/ask the example/i), "How do I plan?");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  await screen.findByText("Start with user goals.", { selector: ".answer > p" });

  await userEvent.click(screen.getByRole("button", { name: "Copy answer" }));

  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent("Copy failed. Select and copy the text manually.");
  expect(status.textContent).not.toMatch(/NotAllowedError|denied/);
});

it("clears stale clipboard feedback when a subsequent question returns a new answer", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });

  let requestCount = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation((url: string) => {
      if (url.endsWith("/api/v1/profile")) return Promise.resolve(profileResponse);
      requestCount += 1;
      return Promise.resolve({
        ok: true,
        json: async () => ({
          answer: requestCount === 1 ? "First answer." : "Second answer.",
          mode: "extractive",
          sources: [],
        }),
      });
    }),
  );

  render(<App />);
  const input = screen.getByLabelText(/ask the example/i);
  await userEvent.type(input, "First question");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  await screen.findByText("First answer.", { selector: ".answer > p" });

  await userEvent.click(screen.getByRole("button", { name: "Copy answer" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Answer copied to clipboard.");

  // Unrelated re-render caused by typing next question preserves feedback
  await userEvent.clear(input);
  await userEvent.type(input, "Second question");
  expect(screen.getByRole("status")).toHaveTextContent("Answer copied to clipboard.");

  // Submitting second question and rendering new answer clears stale clipboard feedback
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  await screen.findByText("Second answer.", { selector: ".answer > p" });
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

it("exports only the validated collaboration response and revokes its object URL", () => {
  let blobParts: BlobPart[] = [];
  const createObjectURL = vi.fn(() => "blob:run");
  const revokeObjectURL = vi.fn();
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.stubGlobal(
    "Blob",
    vi.fn(function (parts: BlobPart[]) {
      blobParts = parts;
      return {};
    }),
  );
  vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });

  const result = {
    run_id: `run_${"d".repeat(32)}`,
    workflow: "planner-researcher-critic-writer",
    mode: "multi-agent-local",
    answer: "Public answer",
    grounded: true,
    sources: [],
    trace: [],
    question: "private submitted question",
    profile: { name: "private profile" },
  } as unknown as CollaborationResponse;

  downloadCollaborationRun(result);

  const exported = JSON.parse(String(blobParts[0])) as Record<string, unknown>;
  expect(Object.keys(exported)).toEqual([
    "run_id", "workflow", "mode", "answer", "grounded", "sources", "trace",
  ]);
  expect(exported).not.toHaveProperty("question");
  expect(exported).not.toHaveProperty("profile");
  expect(createObjectURL).toHaveBeenCalledTimes(1);
  expect(click).toHaveBeenCalledTimes(1);
  expect(revokeObjectURL).toHaveBeenCalledWith("blob:run");
});
