import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { App } from "../App";
import type { Project } from "../api/client";
import { json, mockApi, renderApp } from "../test/render";

const project: Project = {
  id: "p1",
  name: "Momentum study",
  description: "Daily bars",
  archived: false,
  created_at: "2026-12-06T10:00:00.000000Z",
  updated_at: "2026-12-06T10:00:00.000000Z",
};

const list = (items: Project[]) => json({ items, total: items.length, limit: 200, offset: 0 });

describe("projects", () => {
  it("asks for the start-up link when no launch token is present", () => {
    render(<App token={null} />);
    expect(screen.getByText(/open quantcompile from its start-up link/i)).toBeInTheDocument();
  });

  it("shows an empty state and creates a project", async () => {
    const user = userEvent.setup();
    let created = false;
    const calls = mockApi({
      "GET /api/v1/projects": () => list(created ? [project] : []),
      "POST /api/v1/projects": () => {
        created = true;
        return json(project, 201);
      },
      "GET /api/v1/projects/p1": () => json(project),
    });
    const { router } = renderApp("/");
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: /new project/i })[0]!);
    const dialog = screen.getByRole("dialog", { name: "New project" });
    expect(screen.getByLabelText("Name")).toHaveFocus();
    await user.type(screen.getByLabelText("Name"), "Momentum study");
    await user.type(screen.getByLabelText("Description"), "Daily bars");
    await user.click(screen.getByRole("button", { name: "Create project" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/projects/p1"));
    expect(dialog).not.toBeInTheDocument();
    const post = calls.find((request) => request.method === "POST")!;
    await expect(post.json()).resolves.toEqual({
      name: "Momentum study",
      description: "Daily bars",
    });
    expect(await screen.findByRole("heading", { name: "Momentum study" })).toBeInTheDocument();
  });

  it("creates the example project from the empty state", async () => {
    const user = userEvent.setup();
    const example = { ...project, id: "ex1", name: "Example: synthetic SMA crossover" };
    const calls = mockApi({
      "GET /api/v1/projects": () => list([]),
      "POST /api/v1/projects/sample": () => json(example, 201),
      "GET /api/v1/projects/ex1": () => json(example),
      "GET /api/v1/projects/ex1/papers": () => json({ items: [] }),
      "GET /api/v1/projects/ex1/specifications": () => json({ items: [] }),
      "GET /api/v1/projects/ex1/datasets": () => json({ items: [] }),
    });
    const { router } = renderApp("/");
    await screen.findByText("No projects yet");
    await user.click(screen.getAllByRole("button", { name: /open the example project/i })[0]!);
    await waitFor(() => expect(router.state.location.pathname).toBe("/projects/ex1"));
    expect(calls.some((request) => request.url.endsWith("/projects/sample"))).toBe(true);
    expect(
      await screen.findByRole("heading", { name: "Example: synthetic SMA crossover" }),
    ).toBeInTheDocument();
  });

  it("shows API errors with a retry action", async () => {
    mockApi({
      "GET /api/v1/projects": () =>
        json(
          { error: { code: "internal_error", message: "boom", details: {}, request_id: "r9" } },
          500,
        ),
    });
    renderApp("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    expect(screen.getByText(/request r9/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("only deletes a project after its name is typed", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/projects": () => list([]),
      "DELETE /api/v1/projects/p1": () => new Response(null, { status: 204 }),
    });
    const { router } = renderApp("/projects/p1");
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    const confirm = screen.getByRole("button", { name: "Delete project" });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByLabelText(/type "momentum study" to confirm/i), "Momentum study");
    await user.click(confirm);
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    const request = calls.find((call) => call.method === "DELETE")!;
    expect(new URL(request.url).searchParams.get("confirm_name")).toBe("Momentum study");
  });

  it("archives a project", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "PATCH /api/v1/projects/p1": () => json({ ...project, archived: true }),
      "GET /api/v1/projects": () => list([]),
    });
    renderApp("/projects/p1");
    await user.click(await screen.findByRole("button", { name: "Archive" }));
    expect(await screen.findByText(/this project is archived/i)).toBeInTheDocument();
    await expect(calls.find((call) => call.method === "PATCH")!.json()).resolves.toEqual({
      archived: true,
    });
  });
});

describe("settings", () => {
  it("distinguishes the local demo from inference and keeps manual mode available", async () => {
    mockApi({
      "GET /api/v1/providers": () => json({ fixture_runtime_found: true }),
      "GET /api/v1/strategy-environment": () =>
        json({ docker_ready: false, message: "Start Docker", image: "pinned", sma_source: "" }),
      "GET /api/v1/settings": () =>
        json({
          version: "0.1.0",
          data_dir: "C:/data",
          database_path: "C:/data/quantcompile.sqlite3",
          schema_revision: "0001",
          telemetry: "off",
          limits: {
            max_pdf_bytes: 52428800,
            max_pdf_pages: 1000,
            max_csv_bytes: 10485760,
            max_csv_rows: 100000,
            max_parquet_bytes: 134217728,
            max_parquet_rows: 3000000,
          },
        }),
    });
    renderApp("/settings");
    expect(await screen.findByText("C:/data")).toBeInTheDocument();
    expect(screen.getByText(/works in manual mode/i)).toBeInTheDocument();
    expect(await screen.findByText(/Node runtime found/)).toBeInTheDocument();
    expect(screen.getByText("50 MiB")).toBeInTheDocument();
    expect(screen.getByText("128 MiB")).toBeInTheDocument();
    expect(await screen.findByText("docker pull pinned")).toBeInTheDocument();
  });
});
