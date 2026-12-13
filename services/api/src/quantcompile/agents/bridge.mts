/** JSON Lines v1. One disposable, offline fixture session per Node 24 process. */
import { createInterface } from "node:readline";

type Evidence = {
  id: string;
  page: number;
  excerpt: string;
  confidence: string;
};
type Task = "analysis" | "specification" | "code" | "diagnosis" | "explanation";
type Session = {
  version: 1;
  id: string;
  provider: "fixture";
  task: Task;
  input: {
    template: { findings: Record<string, unknown>; open_questions: string[] };
    specification: { evidence: Evidence[] };
    strategy: string;
    failure: string | null;
    warnings: number;
  };
};

function fixture({ task, input }: Session) {
  switch (task) {
    case "analysis": {
      const document = input.template;
      for (const [field, id] of Object.entries({
        asset_universe: "ev_data",
        features: "ev_sma_definition",
        signal_construction: "ev_windows",
        entry_rules: "ev_entry",
        exit_rules: "ev_exit",
        position_sizing: "ev_position",
        execution_assumptions: "ev_signal_time",
        costs: "ev_unspecified",
      })) {
        const evidence = input.specification.evidence.find(
          (item) => item.id === id,
        );
        if (!evidence) throw new Error("Missing example anchor");
        const { id: _anchor, ...locator } = evidence;
        document.findings[field] = {
          status: "paper_stated",
          text: evidence.excerpt,
          evidence: [locator],
        };
      }
      document.open_questions.push(
        "Which costs, starting capital and gap policy should apply?",
      );
      return document;
    }
    case "specification":
      return input.specification;
    case "code":
      return input.strategy;
    case "diagnosis":
      if (
        input.failure === "docker_unavailable" ||
        input.failure === "worker_missing"
      )
        return "isolation";
      if (
        input.failure === "insufficient_data" ||
        input.failure === "missing_endpoint"
      )
        return "window";
      if (input.failure) return "review";
      return input.warnings ? "warnings" : "no_warnings";
    case "explanation":
      return "benchmark";
  }
}

const lines = createInterface({ input: process.stdin });
for await (const line of lines) {
  let id = "";
  const emit = (event: string, artifact?: unknown) => {
    process.stdout.write(
      JSON.stringify({ version: 1, id, event, artifact }) + "\n",
    );
  };
  try {
    const session: Session = JSON.parse(line);
    id = session.id;
    if (session.version !== 1 || !id || session.provider !== "fixture")
      throw new Error("Unsupported request");
    emit("session_started");
    emit("message_delta");
    const output = fixture(session);
    if (output === undefined) throw new Error("Unsupported task");
    emit("artifact_proposed", output);
    emit("completed");
  } catch {
    emit("failed");
    process.exitCode = 1;
  }
  break;
}
