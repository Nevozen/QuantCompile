import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { json, mockApi, renderApp } from "../test/render";

it("shares nothing by default and authorizes only the selected page window", async () => {
  const user = userEvent.setup();
  const root = "/api/v1/projects/p";
  let shared = false;
  const calls = mockApi({
    [`GET ${root}`]: () => json({ id: "p", name: "Example" }),
    "GET /api/v1/providers": () =>
      json({ fixture_tasks: [], fixture_runtime_found: false, example_sha256: "" }),
    [`GET ${root}/papers`]: () =>
      json({
        items: [
          { id: "paper", title: "Study", page_count: 9, extraction: { status: "succeeded" } },
        ],
      }),
    [`GET ${root}/specifications`]: () => json({ items: [] }),
    [`GET ${root}/datasets`]: () =>
      json({ items: [{ id: "dataset", declaration: { symbol: "TEST" } }] }),
    [`GET ${root}/runs`]: () => json({ items: [] }),
    [`GET ${root}/agents`]: () => json({ items: [] }),
    [`GET ${root}/agents/events`]: () => json({ items: [] }),
    [`GET ${root}/connections`]: () =>
      json({
        items: shared
          ? [{ id: "grant", expires_at: "2026-12-13T12:00:00Z", remaining: 64, scope: {} }]
          : [],
        command: "C:\\Example path\\python.exe",
        args: ["-I"],
      }),
    [`POST ${root}/connections`]: () => {
      shared = true;
      return json({ id: "grant" }, 201);
    },
    [`DELETE ${root}/connections/grant`]: () => {
      shared = false;
      return new Response(null, { status: 204 });
    },
  });
  renderApp("/projects/p/agents");
  await user.click(await screen.findByRole("button", { name: "External connections" }));
  expect(await screen.findByText("Active connections (0)")).toBeInTheDocument();
  expect(screen.getByLabelText("Dataset metadata, not prices")).toHaveValue("");
  const choice = screen.getByLabelText("Paper identity and selected pages");
  expect(choice).toHaveValue("");
  await user.selectOptions(choice, "paper");
  await user.type(screen.getByLabelText("Verified client fingerprint"), "b".repeat(64));
  const end = screen.getByLabelText("Last PDF page");
  await user.clear(end);
  await user.type(end, "3");
  await user.type(screen.getByLabelText("Access approved by"), "Demo");
  expect(calls.some((request) => request.method !== "GET")).toBe(false);
  await user.click(screen.getByRole("button", { name: "Share selected resources" }));
  const revoke = await screen.findByRole("button", { name: "Disconnect" });
  const [grant] = calls.filter((request) => request.method === "POST");
  await expect(grant!.json()).resolves.toEqual({
    fingerprint: "b".repeat(64),
    approved_by: "Demo",
    scope: {
      paper_id: "paper",
      first_page: 1,
      last_page: 3,
      allow_proposals: false,
      dataset_id: null,
      run_id: null,
      revision_id: null,
    },
  });
  await user.click(revoke);
  expect(await screen.findByText("Active connections (0)")).toBeInTheDocument();
});

it("keeps the exact proposal inert until a named review stages an unapproved revision", async () => {
  const user = userEvent.setup();
  const root = "/api/v1/projects/p";
  const session = {
    job: { id: "s1", state: "succeeded", created_at: "2026-12-13T00:00:00Z" },
    binding: { provider: "fixture", task: "analysis", target_id: "paper", target_sha256: "sample" },
    candidate: { text: "<script>verify this excerpt</script>", blockers: [] },
    content_sha256: "d".repeat(64),
  };
  let decision: unknown = null;
  const calls = mockApi({
    [`GET ${root}`]: () => json({ id: "p", name: "Example" }),
    "GET /api/v1/providers": () =>
      json({ fixture_tasks: ["analysis"], fixture_runtime_found: true, example_sha256: "sample" }),
    [`GET ${root}/papers`]: () =>
      json({
        items: [
          { id: "paper", title: "Paper", sha256: "sample", extraction: { status: "succeeded" } },
        ],
      }),
    [`GET ${root}/specifications`]: () => json({ items: [] }),
    [`GET ${root}/runs`]: () => json({ items: [], total: 0 }),
    [`GET ${root}/agents`]: () => json({ items: [] }),
    [`POST ${root}/agents`]: () => json(session, 202),
    [`GET ${root}/agents/s1`]: () => json({ ...session, review: decision }),
    [`GET ${root}/agents/events`]: () => json({ items: [] }),
    [`POST ${root}/agents/s1/review`]: async (request) => {
      const body = await request.json();
      decision = { actor: body.reviewer, decision: body.decision, artifact_id: "draft" };
      return json(decision);
    },
  });
  renderApp("/projects/p/agents");
  await user.click(await screen.findByRole("button", { name: "Start offline task" }));
  expect(await screen.findByText(session.candidate.text)).toHaveProperty("tagName", "PRE");
  const stage = screen.getByRole("button", { name: "Stage draft" });
  expect(stage).toBeDisabled();
  expect(decision).toBeNull();
  await user.type(screen.getByLabelText("Reviewed by"), "Demo");
  await user.click(stage);
  expect(await screen.findByRole("link", { name: "Review saved draft" })).toHaveAttribute(
    "href",
    "/projects/p/papers/paper?tab=analysis",
  );
  const writes = calls.filter((request) => request.method === "POST");
  expect(writes).toHaveLength(2);
  await expect(writes[1]!.json()).resolves.toEqual({
    content_sha256: session.content_sha256,
    reviewer: "Demo",
    decision: "stage",
  });
});
