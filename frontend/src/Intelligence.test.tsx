import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { HistoryPanel, Intelligence } from "./Intelligence";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const callbacks = { onChanged: async () => {}, openReview: () => {}, token: "fictional", onLock: () => {} };
it("explains total rejection and conflict in Chinese without printing raw trace objects", () => {
  const trace = {
    score: 0.75,
    decision: "RETRIEVE_PROFILE",
    categories: ["profile"],
    retrieved: true,
    selected: [],
    private: "do-not-display",
    utility: { excluded: { outdated: 2 }, clarification: true, conflict: true, influence: false },
  };
  render(<HistoryPanel trace={trace} target="edit" zh={true} />);
  fireEvent.click(screen.getByText("为何使用或跳过记忆？"));
  expect(screen.getByText(/已过期 × 2/)).toBeVisible();
  expect(screen.getByText("存在冲突，请核实记录。")).toBeVisible();
  expect(screen.queryByText(/do-not-display/)).toBeNull();
  expect(screen.getByRole("link")).toHaveAttribute("href", "#edit");
});
it("does not refetch private data on language change or evaluation", async () => {
  const fetcher = vi.fn(async () => new Response("[]"));
  vi.stubGlobal("fetch", fetcher);
  const view = render(<Intelligence {...callbacks} zh={false} />);
  await screen.findByText(/No reviewed choices/);
  view.rerender(<Intelligence {...callbacks} zh={true} />);
  fireEvent.click(screen.getByRole("button", { name: "评估" }));
  await screen.findByText("Gate F1");
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher).toHaveBeenCalledWith(
    expect.stringMatching(/personal\/decisions$/),
    expect.objectContaining({ headers: { Authorization: "Bearer fictional" } }),
  );
});
it("locks when authorization expires", async () => {
  const onLock = vi.fn();
  vi.stubGlobal("fetch", async () => new Response("", { status: 401 }));
  render(<Intelligence {...callbacks} zh={false} onLock={onLock} />);
  await waitFor(() => expect(onLock).toHaveBeenCalledOnce());
});
it("shows actual unmet prerequisites and a copyable agenda", async () => {
  vi.stubGlobal(
    "fetch",
    async (url: string) =>
      new Response(
        url.endsWith("/agenda")
          ? JSON.stringify([
              {
                id: "a",
                revision: 2,
                status: "blocked",
                title: "Review",
                priority: "high",
                waiting: 1,
                conflict: true,
              },
            ])
          : "[]",
      ),
  );
  render(<Intelligence {...callbacks} zh={false} />);
  await screen.findByText(/No reviewed choices/);
  fireEvent.click(screen.getByRole("button", { name: "Tools" }));
  await screen.findByText(/Waiting for 1/);
  fireEvent.click(screen.getByText("Local agenda report"));
  expect(screen.getByLabelText("Agenda text")).toHaveValue("blocked · Review · conflict");
});
