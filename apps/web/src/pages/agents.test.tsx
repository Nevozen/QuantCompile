import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { json, mockApi, renderApp } from "../test/render";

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
