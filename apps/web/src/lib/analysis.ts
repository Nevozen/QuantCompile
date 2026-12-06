/** TypeScript view of the paper analysis contract, schema version 1 (packages/contracts). */

export type FindingStatus = "paper_stated" | "inferred" | "user_assumption" | "unknown";
export type Confidence = "high" | "medium" | "low";

export interface Evidence {
  page: number;
  page_label?: string;
  section?: string;
  excerpt: string;
  confidence: Confidence;
}

export interface Finding {
  status: FindingStatus;
  text: string;
  evidence: Evidence[];
}

export const findingLabels = {
  objective: "Research objective",
  hypothesis: "Hypothesis",
  key_findings: "Key findings",
  asset_universe: "Asset universe",
  dataset: "Dataset",
  sampling_frequency: "Sampling frequency",
  sample_period: "Sample period",
  features: "Features and definitions",
  signal_construction: "Signal construction",
  entry_rules: "Entry rules",
  exit_rules: "Exit rules",
  position_sizing: "Position sizing",
  execution_assumptions: "Execution assumptions",
  evaluation_method: "Evaluation method",
  reported_results: "Reported results",
  baseline: "Baseline",
  costs: "Transaction costs",
  limitations: "Limitations",
  prerequisites: "Prerequisites",
} as const;

export type FindingKey = keyof typeof findingLabels;
export const findingKeys = Object.keys(findingLabels) as FindingKey[];

export type FlagKind =
  "missing_input" | "contradiction" | "non_reproducible" | "unsupported_method";

export const flagLabels: Record<FlagKind, string> = {
  missing_input: "Missing input",
  contradiction: "Contradiction",
  non_reproducible: "Non-reproducible result",
  unsupported_method: "Unsupported method",
};

export interface Flag {
  kind: FlagKind;
  description: string;
  evidence: Evidence[];
}

export interface AnalysisDocument {
  schema_version: 1;
  bibliography: {
    title: string;
    authors: string[];
    year: number | null;
    venue: string;
    identifier: string;
  };
  findings: Record<FindingKey, Finding>;
  flags: Flag[];
  open_questions: string[];
}

export const statusLabels: Record<FindingStatus, string> = {
  paper_stated: "Stated in the paper",
  inferred: "Inferred interpretation",
  user_assumption: "User assumption",
  unknown: "Unknown",
};
