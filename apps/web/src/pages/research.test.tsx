import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Analysis, Paper, Specification, SpecificationRevision } from "../api/client";
import { findingKeys } from "../lib/analysis";
import { json, mockApi, renderApp } from "../test/render";

const project = {
  id: "p1",
  name: "Study",
  description: "",
  archived: false,
  created_at: "2026-12-06T10:00:00.000000Z",
  updated_at: "2026-12-06T10:00:00.000000Z",
};

const paper: Paper = {
  id: "pa1",
  project_id: "p1",
  title: "Two Moving Averages",
  title_source: "pdf_metadata",
  original_filename: "sma.pdf",
  sha256: "f".repeat(64),
  size_bytes: 8178,
  page_count: 3,
  extractor: "pypdf 7.2.0",
  needs_ocr: false,
  extraction: {
    status: "succeeded",
    job_id: "j1",
    error_code: null,
    error_message: null,
    milestone: null,
  },
  created_at: "2026-12-06T10:00:00.000000Z",
  updated_at: "2026-12-06T10:00:00.000000Z",
};

const HASH = "a".repeat(64);

function revision(overrides: Partial<SpecificationRevision> = {}): SpecificationRevision {
  return {
    id: "r1",
    specification_id: "s1",
    revision: 1,
    schema_version: 1,
    status: "draft",
    content_sha256: HASH,
    issue_count: 0,
    created_at: "2026-12-06T10:00:00.000000Z",
    approved_by: null,
    approved_at: null,
    content: { schema_version: 1, name: "SMA", warmup_bars: 50 },
    issues: [],
    approval_blockers: [],
    ...overrides,
  };
}

function specification(rev: SpecificationRevision): Specification {
  const { content: _c, issues: _i, approval_blockers: _b, ...summary } = rev;
  return {
    id: "s1",
    project_id: "p1",
    paper_id: "pa1",
    name: "SMA crossover",
    created_at: rev.created_at,
    updated_at: rev.created_at,
    latest_revision: rev.revision,
    approved_revision: rev.status === "approved" ? rev.revision : null,
    revisions: [summary],
  };
}

describe("specification editor", () => {
  it("adapts a market in the editor without saving, approving or replacing the paper", async () => {
    const user = userEvent.setup();
    const saved = revision({
      status: "approved",
      content: {
        research_mode: "replication",
        market: { symbols: ["OLD"], evidence: ["market_quote"] },
        source: { paper_id: "pa1" },
        approval: { status: "approved" },
      },
    });
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/specifications/s1": () => json(specification(saved)),
      "GET /api/v1/specifications/s1/revisions/1": () => json(saved),
      "GET /api/v1/projects/p1/datasets": () =>
        json({
          items: [{ id: "d1", declaration: { symbol: "TEST", venue: "spot", timeframe: "1m" } }],
        }),
      "POST /api/v1/specifications/validate": () => json({ issues: [], approval_blockers: [] }),
    });
    renderApp("/projects/p1/specifications/s1");
    await user.click(await screen.findByRole("button", { name: "Adapt to a dataset" }));
    await user.selectOptions(await screen.findByLabelText("Dataset version"), "d1");
    await user.selectOptions(screen.getByLabelText("Asset class"), "crypto_spot");
    await user.click(screen.getByRole("button", { name: "Apply to draft" }));
    const editor = screen.getByLabelText<HTMLTextAreaElement>("Specification JSON");
    expect(JSON.parse(editor.value)).toEqual({
      research_mode: "adaptation",
      source: { paper_id: "pa1" },
      market: {
        asset_class: "crypto_spot",
        symbols: ["TEST"],
        venue: "spot",
        timeframe: "1m",
        evidence: ["market_quote"],
      },
      approval: { status: "draft" },
    });
    expect(screen.getByRole("button", { name: "Save as revision 2" })).toBeEnabled();
    expect(calls.filter((r) => r.method === "POST" && !r.url.endsWith("/validate"))).toHaveLength(
      0,
    );
  });

  it("validates edits, saves a new revision and approves the exact hash", async () => {
    const user = userEvent.setup();
    let current = revision({
      issues: [{ code: "schema", path: "/market/symbols", message: "[] is too short" }],
      approval_blockers: [{ code: "schema", path: "/market/symbols", message: "[] is too short" }],
      issue_count: 1,
    });
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/specifications/s1": () => json(specification(current)),
      "GET /api/v1/specifications/s1/revisions/1": () => json(current),
      "GET /api/v1/specifications/s1/revisions/2": () => json(current),
      "POST /api/v1/specifications/validate": () =>
        json({ issues: [], approval_blockers: [], content_sha256: HASH }),
      "POST /api/v1/specifications/s1/revisions": () => {
        current = revision({
          id: "r2",
          revision: 2,
          content: { schema_version: 1, name: "SMA", warmup_bars: 60 },
        });
        return json(current, 201);
      },
      "POST /api/v1/specifications/s1/revisions/2/approve": () => {
        current = {
          ...current,
          status: "approved",
          approved_by: "Ana",
          approved_at: current.created_at,
        };
        return json(current);
      },
    });
    localStorage.setItem("quantcompile.reviewer", "Ana");
    const { router } = renderApp("/projects/p1/specifications/s1");

    const editor = await screen.findByLabelText("Specification JSON");
    expect(
      within(screen.getByRole("list", { name: "Issues" })).getByText("/market/symbols"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve revision 1" })).toBeDisabled();

    fireEvent.change(editor, {
      target: { value: '{"schema_version": 1, "name": "SMA", "warmup_bars": 60}' },
    });
    expect(await screen.findByText(/valid against schema version 1/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save as revision 2" }));
    await waitFor(() => expect(router.state.location.search).toBe("?revision=2"));
    const save = calls.find((request) => request.url.endsWith("/specifications/s1/revisions"))!;
    await expect(save.json()).resolves.toEqual({
      content_text: '{"schema_version": 1, "name": "SMA", "warmup_bars": 60}',
      base_revision: 1,
    });

    await user.click(await screen.findByRole("button", { name: "Approve revision 2" }));
    const dialog = screen.getByRole("dialog", { name: "Approve revision 2" });
    expect(within(dialog).getByText(`SHA-256 ${HASH}`)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Approve" }));
    const approval = calls.find((request) => request.url.endsWith("/revisions/2/approve"))!;
    await expect(approval.json()).resolves.toEqual({ content_sha256: HASH, approved_by: "Ana" });
    expect(await screen.findByText(/approved by ana/i)).toBeInTheDocument();
  });
});

it("stages code from an approved revision and reviews only the saved version", async () => {
  const user = userEvent.setup();
  const spec = revision({ status: "approved" });
  let staged = false;
  const row = {
    id: "st1",
    project_id: "p1",
    specification_revision_id: spec.id,
    source: "example",
    version: 1,
    status: "draft",
    runtime: "builtin_sma",
    source_sha256: "b".repeat(64),
    content_sha256: HASH,
  };
  const calls = mockApi({
    "GET /api/v1/projects/p1": () => json(project),
    "GET /api/v1/projects/p1/specifications": () => json({ items: [specification(spec)] }),
    "GET /api/v1/specifications/s1/revisions/1": () => json(spec),
    "GET /api/v1/strategy-environment": () => json({ docker_ready: false, sma_source: "example" }),
    "GET /api/v1/projects/p1/strategies": () => json({ items: staged ? [row] : [] }),
    "GET /api/v1/projects/p1/strategies/st1": () => json(row),
    "POST /api/v1/projects/p1/strategies": () => {
      staged = true;
      return json(row, 201);
    },
    "POST /api/v1/projects/p1/strategies/st1/review": () => {
      row.status = "approved";
      return json(row);
    },
  });
  renderApp("/projects/p1/strategies");
  const load = await screen.findByRole("button", { name: "Load SMA example" });
  await waitFor(() => expect(load).toBeEnabled());
  await user.click(load);
  await user.click(screen.getByRole("button", { name: "Save as v1" }));
  await screen.findByRole("button", { name: "Approve code" });
  await expect(calls.find((call) => call.method === "POST")!.json()).resolves.toEqual({
    specification_revision_id: "r1",
    source: "example",
    base_version: 0,
  });
  await user.type(screen.getByLabelText("Python source"), "#");
  expect(screen.queryByRole("button", { name: "Approve code" })).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Discard edits" }));
  await user.click(screen.getByRole("button", { name: "Approve code" }));
  await user.clear(screen.getByLabelText("Approved by"));
  await user.type(screen.getByLabelText("Approved by"), "Dev");
  await user.click(screen.getByRole("button", { name: "Approve" }));
  await expect(calls.find((call) => call.url.endsWith("/review"))!.json()).resolves.toEqual({
    reviewer: "Dev",
    decision: "approved",
    content_sha256: HASH,
  });
});

describe("manual analysis", () => {
  it("starts from unknown findings and saves cited evidence", async () => {
    const user = userEvent.setup();
    const template = {
      schema_version: 1,
      bibliography: { title: paper.title, authors: [], year: null, venue: "", identifier: "" },
      findings: Object.fromEntries(
        findingKeys.map((key) => [key, { status: "unknown", text: "", evidence: [] }]),
      ),
      flags: [],
      open_questions: [],
    };
    let saved: Analysis | null = null;
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/papers/pa1": () => json(paper),
      "GET /api/v1/papers/pa1/analyses": () =>
        json({ items: saved ? [{ ...saved, content: undefined, issues: undefined }] : [] }),
      "GET /api/v1/papers/pa1/analyses/template": () => json({ content: template }),
      "POST /api/v1/papers/pa1/analyses": async (request) => {
        const body = (await request.json()) as { content: unknown };
        saved = {
          id: "an1",
          paper_id: "pa1",
          revision: 1,
          origin: "manual",
          status: "draft",
          content_sha256: HASH,
          issue_count: 1,
          created_at: paper.created_at,
          approved_by: null,
          approved_at: null,
          content: body.content,
          issues: [
            {
              code: "excerpt_not_found",
              path: "/findings/entry_rules/evidence/0/excerpt",
              message: "the excerpt does not appear on PDF page 2",
            },
          ],
        };
        return json(saved, 201);
      },
      "GET /api/v1/analyses/an1": () => json(saved),
    });
    renderApp("/projects/p1/papers/pa1?tab=analysis");

    const status = await screen.findByLabelText("Entry rules: status");
    expect(status).toHaveValue("unknown");
    await user.selectOptions(status, "paper_stated");
    await user.type(screen.getByLabelText("Entry rules: text"), "Buy after a crossover.");
    await user.click(screen.getByRole("button", { name: /add evidence for entry rules/i }));
    await user.clear(screen.getByLabelText("Entry rules evidence 1: PDF page"));
    await user.type(screen.getByLabelText("Entry rules evidence 1: PDF page"), "2");
    await user.type(screen.getByLabelText("Entry rules evidence 1: excerpt"), "buys at the open");
    await user.click(screen.getByRole("button", { name: "Save as revision 1" }));

    expect(await screen.findByText("/findings/entry_rules/evidence/0/excerpt")).toBeInTheDocument();
    const post = calls.find((request) => request.method === "POST")!;
    const body = (await post.json()) as {
      base_revision: null;
      content: { findings: { entry_rules: unknown; costs: unknown } };
    };
    expect(body.base_revision).toBeNull();
    expect(body.content.findings.entry_rules).toEqual({
      status: "paper_stated",
      text: "Buy after a crossover.",
      evidence: [{ page: 2, excerpt: "buys at the open", confidence: "high" }],
    });
    expect(body.content.findings.costs).toEqual({ status: "unknown", text: "", evidence: [] });
    expect(screen.getByRole("button", { name: "Approve revision 1" })).toBeDisabled();
  });
});
