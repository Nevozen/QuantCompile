import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Paper } from "../api/client";
import { json, mockApi, renderApp } from "../test/render";

const project = {
  id: "p1",
  name: "Study",
  description: "",
  archived: false,
  created_at: "2026-12-06T10:00:00.000000Z",
  updated_at: "2026-12-06T10:00:00.000000Z",
};

function paper(overrides: Partial<Paper> = {}): Paper {
  return {
    id: "pa1",
    project_id: "p1",
    title: "Two Moving Averages",
    title_source: "pdf_metadata",
    original_filename: "sma.pdf",
    sha256: "f".repeat(64),
    size_bytes: 8178,
    page_count: 2,
    extractor: "pypdf 7.2.0",
    needs_ocr: false,
    extraction: {
      status: "succeeded",
      job_id: "j1",
      error_code: null,
      error_message: null,
      milestone: "completed",
    },
    created_at: "2026-12-06T10:00:00.000000Z",
    updated_at: "2026-12-06T10:00:00.000000Z",
    ...overrides,
  };
}

const pages = {
  paper_id: "pa1",
  items: [
    { number: 1, label: "12", warnings: [], characters: 10 },
    { number: 2, label: "13", warnings: [], characters: 10 },
  ],
};

const pageText = (number: number) =>
  json({
    paper_id: "pa1",
    number,
    label: String(11 + number),
    text: `Text of page ${number}`,
    warnings: [],
  });

describe("papers", () => {
  it("imports a PDF and lists it", async () => {
    const user = userEvent.setup();
    let imported = false;
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/projects/p1/papers": () => json({ items: imported ? [paper()] : [] }),
      "POST /api/v1/projects/p1/papers": () => {
        imported = true;
        return json(paper({ extraction: { ...paper().extraction, status: "queued" } }), 201);
      },
    });
    renderApp("/projects/p1/papers");
    expect(await screen.findByText("No papers yet")).toBeInTheDocument();
    const file = new File(["%PDF-1.7"], "sma.pdf", { type: "application/pdf" });
    await user.upload(screen.getByTestId("pdf-input"), file);
    expect(await screen.findByText("Two Moving Averages")).toBeInTheDocument();
    const post = calls.find((request) => request.method === "POST")!;
    expect(post.headers.get("Content-Type")).toMatch(/^multipart\/form-data/);
    expect(screen.getByText("Text extracted")).toBeInTheDocument();
  });

  it("links to the existing paper when a duplicate is imported", async () => {
    const user = userEvent.setup();
    mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/projects/p1/papers": () => json({ items: [paper()] }),
      "POST /api/v1/projects/p1/papers": () =>
        json(
          {
            error: {
              code: "duplicate_paper",
              message: "this PDF is already in the project",
              details: { paper_id: "pa1" },
              request_id: "r",
            },
          },
          409,
        ),
    });
    renderApp("/projects/p1/papers");
    await screen.findByText("Two Moving Averages");
    await user.upload(screen.getByTestId("pdf-input"), new File(["%PDF"], "copy.pdf"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("already in the project");
    expect(within(alert).getByRole("link", { name: /open the existing paper/i })).toHaveAttribute(
      "href",
      "/projects/p1/papers/pa1",
    );
  });

  it("shows page text with PDF index and printed label, and switches pages", async () => {
    const user = userEvent.setup();
    mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/papers/pa1": () => json(paper()),
      "GET /api/v1/papers/pa1/pages": () => json(pages),
      "GET /api/v1/papers/pa1/pages/1": () => pageText(1),
      "GET /api/v1/papers/pa1/pages/2": () => pageText(2),
    });
    const { router } = renderApp("/projects/p1/papers/pa1");
    expect(await screen.findByText("Text of page 1")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /pdf page 1 of 2/i })).toHaveTextContent(
      "printed page 12",
    );
    await user.click(screen.getByRole("button", { name: /page 2/i }));
    expect(await screen.findByText("Text of page 2")).toBeInTheDocument();
    expect(router.state.location.search).toBe("?page=2");
  });

  it("explains failed extraction and retries it", async () => {
    const user = userEvent.setup();
    const failed = paper({
      page_count: null,
      extraction: {
        status: "failed",
        job_id: "j1",
        error_code: "encrypted_pdf",
        error_message: "encrypted PDFs are not supported",
        milestone: null,
      },
    });
    const calls = mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/papers/pa1": () => json(failed),
      "POST /api/v1/papers/pa1/extraction": () =>
        json({ ...failed, extraction: { ...failed.extraction, status: "queued" } }, 202),
    });
    renderApp("/projects/p1/papers/pa1");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("encrypted PDFs are not supported");
    await user.click(within(alert).getByRole("button", { name: /retry extraction/i }));
    await waitFor(() => expect(calls.some((request) => request.method === "POST")).toBe(true));
    expect(await screen.findByText("Extracting page text…")).toBeInTheDocument();
  });

  it("warns that scanned papers need OCR", async () => {
    mockApi({
      "GET /api/v1/projects/p1": () => json(project),
      "GET /api/v1/papers/pa1": () => json(paper({ needs_ocr: true, page_count: 1 })),
      "GET /api/v1/papers/pa1/pages": () =>
        json({
          paper_id: "pa1",
          items: [{ number: 1, label: null, warnings: ["no_text_layer"], characters: 0 }],
        }),
      "GET /api/v1/papers/pa1/pages/1": () =>
        json({ paper_id: "pa1", number: 1, label: null, text: "", warnings: ["no_text_layer"] }),
    });
    renderApp("/projects/p1/papers/pa1");
    expect(await screen.findByText(/ocr is not supported, so/i)).toBeInTheDocument();
    expect(await screen.findByText("No text on this page")).toBeInTheDocument();
  });
});
