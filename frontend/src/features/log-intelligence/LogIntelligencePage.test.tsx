import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { appRoutes } from "../../app/router";
import { ApiError } from "../../services/api/client";
import {
  analyzeExperimentLogs,
  analyzeLogFile,
  getExperimentClusters,
  getExperimentMetrics,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import type { Experiment, ExperimentListResponse } from "../../types/api";
import type { LogIntelligenceResponse } from "../../types/logIntelligence";

vi.mock("../../services/api/experiments", () => ({
  analyzeExperimentLogs: vi.fn(),
  analyzeLogFile: vi.fn(),
  getExperimentClusters: vi.fn(),
  getExperimentMetrics: vi.fn(),
  listExperiments: vi.fn(),
  listRepresentations: vi.fn(),
}));

const result: LogIntelligenceResponse = {
  source_mode: "upload",
  source_filename: "diagnostic.log",
  experiment_id: null,
  records_analyzed: 3,
  records_available: 4,
  error_count: 2,
  warning_count: 1,
  recurring_pattern_count: 1,
  notable_finding_count: 1,
  findings: [
    {
      finding_id: "abc123",
      rule_id: "connection_timeout",
      title: "Repeated connection timeouts",
      severity: "error",
      occurrences: 2,
      relevant_line_numbers: [1, 2],
      representative_messages: [
        {
          line_number: 1,
          severity: "error",
          severity_source: "explicit",
          timestamp: "2025-03-01T10:01:02Z",
          message: "Connection timed out for [EMAIL_REDACTED]",
        },
      ],
      explanation: "Repeated timeout messages were observed.",
      observed_facts: ["Two timeout messages were observed."],
      possible_causes: ["A remote service may be responding slowly."],
      recommended_steps: ["Compare event times with service availability."],
      evidence_level: "moderate",
      evidence_note: "This does not confirm a root cause.",
      related_patterns: [],
      related_cluster_ids: [],
      cluster_contexts: [],
      time_concentrations: [],
    },
  ],
  time_buckets: [],
  timestamps_available: true,
  records_truncated: true,
  findings_truncated: false,
  unstructured_record_count: 1,
  format_note: "One unstructured record.",
  scope_note: "At most 10,000 records are analyzed.",
  explanation_method: "transparent_rules",
  advisory_note: "Rule-based guidance is advisory.",
};

const experiment: Experiment = {
  id: "experiment-123",
  algorithm: "kmeans",
  representation: "tfidf_reference",
  configuration: {},
  component_count: 100,
  sample_size: 100,
  sample_seed: 42,
  evaluation_seed: 42,
  status: "completed",
  created_at: "2025-01-01T00:00:00Z",
  started_at: null,
  completed_at: null,
  duration_seconds: 1,
  input_artifact_reference: "svd:tfidf_reference:100",
  input_checksum: "checksum",
  output_artifact_reference: "experiment:123",
  error_code: null,
  error_summary: null,
};

const experimentList: ExperimentListResponse = {
  items: [experiment],
  total: 1,
  limit: 50,
  offset: 0,
};

function renderPage() {
  const router = createMemoryRouter(appRoutes, {
    initialEntries: ["/dashboard/log-intelligence"],
  });
  render(<RouterProvider router={router} />);
}

describe("Log Intelligence page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listRepresentations).mockResolvedValue([]);
    vi.mocked(listExperiments).mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    });
    vi.mocked(getExperimentMetrics).mockResolvedValue({
      experiment_id: "",
      silhouette_score: null,
      davies_bouldin_index: null,
      calinski_harabasz_score: null,
      cluster_count: 0,
      noise_ratio: 0,
      noise_count: 0,
      sample_count: 0,
      evaluation_sample_count: 0,
      minimum_cluster_size: null,
      maximum_cluster_size: null,
      average_cluster_size: null,
      metric_details: {},
    });
    vi.mocked(getExperimentClusters).mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
      sample_count: 0,
      cluster_count: 0,
      noise_count: 0,
      noise_ratio: 0,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("uploads a log, shows findings and downloads a sanitized report", async () => {
    const user = userEvent.setup();
    vi.mocked(analyzeLogFile).mockResolvedValue(result);
    const file = new File(["ERROR Connection timed out"], "diagnostic.log", {
      type: "text/plain",
    });

    renderPage();
    expect(screen.getAllByRole("link", { name: "Log Intelligence" })).toHaveLength(2);
    await user.upload(screen.getByLabelText("Choose diagnostic log"), file);
    expect(screen.getByText("diagnostic.log")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Analyze logs" }));

    expect(await screen.findByText("Analysis summary")).toBeInTheDocument();
    expect(screen.getByText("Repeated connection timeouts")).toBeInTheDocument();
    expect(screen.getByText("2", { selector: "dd" })).toBeInTheDocument();
    expect(screen.getByText("Line 1")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Known sensitive patterns are masked before results and reports are returned/,
      ),
    ).toBeInTheDocument();
    expect(analyzeLogFile).toHaveBeenCalledWith(file, 10_000);

    const createObjectURL = vi.fn((blob: Blob) => {
      expect(blob).toBeInstanceOf(Blob);
      return "blob:report";
    });
    vi.stubGlobal("URL", {
      createObjectURL,
      revokeObjectURL: vi.fn(),
    });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    await user.click(
      screen.getByRole("button", { name: "Download diagnostic report" }),
    );

    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    const blob = createObjectURL.mock.calls[0]?.[0];
    if (!blob) {
      throw new Error("The sanitized report was not passed to the download.");
    }
    const report = await blob.text();
    expect(report).toContain("[EMAIL_REDACTED]");
    expect(report).not.toContain("user@example.com");
  });

  it("uses saved experiment explanations without uploading a file", async () => {
    const user = userEvent.setup();
    vi.mocked(listExperiments).mockResolvedValue(experimentList);
    vi.mocked(analyzeExperimentLogs).mockResolvedValue({
      ...result,
      source_mode: "experiment",
      source_filename: null,
      experiment_id: experiment.id,
      records_truncated: false,
      scope_note: "Persisted representative records only.",
      cluster_intelligence: {
        status: "available",
        fitted_sample_count: 0,
        total_cluster_count: 0,
        truncated: false,
        clusters: [],
        unavailable_reason: null,
      },
    });

    renderPage();
    await user.click(screen.getByRole("button", { name: "Existing experiment" }));
    expect(
      await screen.findAllByRole("option", {
        name: `${experiment.id} · ${experiment.algorithm} · ${experiment.representation}`,
      }),
    ).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "Analyze logs" }));

    expect(await screen.findByText("Analysis summary")).toBeInTheDocument();
    expect(
      await screen.findByText(
        "No cluster summaries are available for this experiment.",
      ),
    ).toBeInTheDocument();
    expect(analyzeExperimentLogs).toHaveBeenCalledWith(experiment.id);
    expect(analyzeLogFile).not.toHaveBeenCalled();
    expect(listExperiments).toHaveBeenCalledWith({
      status: "completed",
      limit: 50,
      offset: 0,
    });
  });

  it("shows persisted cluster evidence and fitted-sample counts for the selected experiment", async () => {
    const user = userEvent.setup();
    vi.mocked(listExperiments).mockResolvedValue(experimentList);
    vi.mocked(analyzeExperimentLogs).mockResolvedValue({
      ...result,
      source_mode: "experiment",
      source_filename: null,
      experiment_id: experiment.id,
      records_truncated: false,
      scope_note: "Persisted representative records only.",
      cluster_intelligence: {
        status: "available",
        fitted_sample_count: 4,
        total_cluster_count: 2,
        truncated: false,
        unavailable_reason: null,
        clusters: [
          {
            cluster_id: -1,
            record_count: 1,
            share_of_fitted_sample: 25,
            pattern_interpretation: "Observed evidence: Event category: replication.",
            evidence_status: "available",
            representative_messages: [
              { source_line_number: 31, message: "replication warning" },
            ],
            frequent_tokens: [],
            profile_evidence: ["Event category: replication"],
            source_line_numbers: [31],
          },
          {
            cluster_id: 0,
            record_count: 3,
            share_of_fitted_sample: 75,
            pattern_interpretation:
              "Observed evidence: Event category: block_reception.",
            evidence_status: "available",
            representative_messages: [
              { source_line_number: 11, message: "received block" },
            ],
            frequent_tokens: ["received", "block"],
            profile_evidence: [
              "Event category: block_reception",
              "Operation: Received block",
            ],
            source_line_numbers: [11],
          },
        ],
      },
    });

    renderPage();
    await user.click(screen.getByRole("button", { name: "Existing experiment" }));
    await screen.findAllByRole("option", {
      name: `${experiment.id} · ${experiment.algorithm} · ${experiment.representation}`,
    });
    const sourceSection = screen
      .getByRole("heading", { name: "Choose an analysis source" })
      .closest("section");
    expect(sourceSection).not.toBeNull();
    await user.selectOptions(
      within(sourceSection as HTMLElement).getByLabelText("Completed experiment"),
      experiment.id,
    );

    const section = await screen.findByRole("region", {
      name: "Cluster Intelligence",
    });
    expect(
      await within(section).findByText(
        "Observed evidence: Event category: block_reception.",
      ),
    ).toBeInTheDocument();
    expect(
      within(section).getByText("Observed evidence: Event category: replication."),
    ).toBeInTheDocument();
    expect(within(section).getByText("Source lines: 11")).toBeInTheDocument();
    expect(within(section).getByText("Source lines: 31")).toBeInTheDocument();
    expect(within(section).getByText("3 records")).toBeInTheDocument();
    expect(within(section).getByText("1 record")).toBeInTheDocument();
    expect(
      within(section).getByText(
        /fitted sample of 4 records, not the full source dataset/,
      ),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("link", {
        name: "Inspect saved evidence for cluster 0",
      }),
    ).toHaveAttribute(
      "href",
      `/dashboard/experiments/${experiment.id}#cluster-profile-0`,
    );
    const clusterCard = within(section)
      .getByRole("heading", { name: "Cluster 0" })
      .closest("article");
    expect(clusterCard).not.toBeNull();
    await user.click(
      within(clusterCard as HTMLElement).getByText("View representative evidence"),
    );
    expect(within(section).getByText("received block")).toBeInTheDocument();
    expect(within(section).getByText("Source line 11")).toBeInTheDocument();
    expect(analyzeExperimentLogs).toHaveBeenCalledWith(experiment.id);
  });

  it("shows the insufficient-evidence fallback and handles experiment switching", async () => {
    const user = userEvent.setup();
    const secondExperiment = { ...experiment, id: "experiment-456" };
    vi.mocked(listExperiments).mockResolvedValue({
      ...experimentList,
      items: [experiment, secondExperiment],
      total: 2,
    });
    vi.mocked(analyzeExperimentLogs).mockImplementation(async (id) => ({
      ...result,
      source_mode: "experiment",
      source_filename: null,
      experiment_id: id,
      cluster_intelligence: {
        status: "available",
        fitted_sample_count: 2,
        total_cluster_count: 1,
        truncated: false,
        unavailable_reason: null,
        clusters:
          id === experiment.id
            ? [
                {
                  cluster_id: 0,
                  record_count: 2,
                  share_of_fitted_sample: 100,
                  pattern_interpretation: "Pattern not confidently identified.",
                  evidence_status: "unavailable",
                  representative_messages: [],
                  frequent_tokens: [],
                  profile_evidence: [],
                  source_line_numbers: [],
                },
              ]
            : [
                {
                  cluster_id: 7,
                  record_count: 2,
                  share_of_fitted_sample: 100,
                  pattern_interpretation:
                    "Observed evidence: Event category: replication.",
                  evidence_status: "available",
                  representative_messages: [],
                  frequent_tokens: [],
                  profile_evidence: ["Event category: replication"],
                  source_line_numbers: [],
                },
              ],
      },
    }));

    renderPage();
    await user.click(screen.getByRole("button", { name: "Existing experiment" }));
    const sourceSection = screen
      .getByRole("heading", { name: "Choose an analysis source" })
      .closest("section");
    expect(sourceSection).not.toBeNull();
    const selector = within(sourceSection as HTMLElement).getByLabelText(
      "Completed experiment",
    );
    await screen.findAllByRole("option", {
      name: `${secondExperiment.id} · ${secondExperiment.algorithm} · ${secondExperiment.representation}`,
    });
    await user.selectOptions(selector, experiment.id);

    let section = await screen.findByRole("region", {
      name: "Cluster Intelligence",
    });
    expect(
      await within(section).findByText("Pattern not confidently identified."),
    ).toBeInTheDocument();
    expect(within(section).getByText("Cluster 0")).toBeInTheDocument();

    await user.selectOptions(selector, secondExperiment.id);

    section = await screen.findByRole("region", { name: "Cluster Intelligence" });
    expect(await within(section).findByText("Cluster 7")).toBeInTheDocument();
    expect(
      within(section).getByText("Observed evidence: Event category: replication."),
    ).toBeInTheDocument();
    expect(within(section).queryByText("Cluster 0")).not.toBeInTheDocument();
  });

  it("reports when the cluster response is truncated", async () => {
    const user = userEvent.setup();
    vi.mocked(listExperiments).mockResolvedValue(experimentList);
    vi.mocked(analyzeExperimentLogs).mockResolvedValue({
      ...result,
      source_mode: "experiment",
      source_filename: null,
      experiment_id: experiment.id,
      cluster_intelligence: {
        status: "available",
        fitted_sample_count: 21,
        total_cluster_count: 21,
        truncated: true,
        unavailable_reason: null,
        clusters: [
          {
            cluster_id: 0,
            record_count: 1,
            share_of_fitted_sample: 1,
            pattern_interpretation: "Observed evidence: Event category: read.",
            evidence_status: "available",
            representative_messages: [],
            frequent_tokens: [],
            profile_evidence: ["Event category: read"],
            source_line_numbers: [],
          },
        ],
      },
    });

    renderPage();
    await user.click(screen.getByRole("button", { name: "Existing experiment" }));
    await screen.findAllByRole("option", {
      name: `${experiment.id} · ${experiment.algorithm} · ${experiment.representation}`,
    });
    const sourceSection = screen
      .getByRole("heading", { name: "Choose an analysis source" })
      .closest("section");
    expect(sourceSection).not.toBeNull();
    await user.selectOptions(
      within(sourceSection as HTMLElement).getByLabelText("Completed experiment"),
      experiment.id,
    );
    const section = await screen.findByRole("region", {
      name: "Cluster Intelligence",
    });
    expect(
      await within(section).findByText("Showing 1 of 21 clusters."),
    ).toBeInTheDocument();
  });

  it("shows a clear state when selected experiment artifacts are unavailable", async () => {
    const user = userEvent.setup();
    vi.mocked(listExperiments).mockResolvedValue(experimentList);
    vi.mocked(analyzeExperimentLogs).mockResolvedValue({
      ...result,
      source_mode: "experiment",
      source_filename: null,
      experiment_id: experiment.id,
      analysis_status: "unavailable",
      cluster_intelligence: {
        status: "unavailable",
        fitted_sample_count: null,
        total_cluster_count: null,
        truncated: false,
        clusters: [],
        unavailable_reason: "experiment_artifact_invalid",
      },
    });

    renderPage();
    await user.click(screen.getByRole("button", { name: "Existing experiment" }));
    const section = await screen.findByRole("region", {
      name: "Cluster Intelligence",
    });
    expect(
      await within(section).findByText(
        /Persisted experiment artifacts are unavailable/,
      ),
    ).toBeInTheDocument();
    expect(analyzeExperimentLogs).toHaveBeenCalledWith(experiment.id);
  });

  it("shows analysis errors and rejects unsupported files before upload", async () => {
    const user = userEvent.setup({ applyAccept: false });
    vi.mocked(analyzeLogFile).mockRejectedValue(
      new ApiError("The log is invalid.", 422, "invalid_log"),
    );
    renderPage();

    await user.upload(
      screen.getByLabelText("Choose diagnostic log"),
      new File(["not a log"], "payload.exe"),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose a supported plain-text log file.",
    );
    expect(analyzeLogFile).not.toHaveBeenCalled();

    await user.upload(
      screen.getByLabelText("Choose diagnostic log"),
      new File(["ERROR"], "diagnostic.log"),
    );
    await user.click(screen.getByRole("button", { name: "Analyze logs" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The log is invalid.");
  });

  it("accepts dropped logs and exposes the bounded record limit", () => {
    const file = new File(["ERROR dropped"], "dropped.log");
    renderPage();
    const dropTarget = screen.getByText(
      "Drop a log file here or choose a supported text file.",
    ).parentElement;
    if (!dropTarget) {
      throw new Error("The log upload area is missing.");
    }

    fireEvent.drop(dropTarget, { dataTransfer: { files: [file] } });

    expect(screen.getByText("dropped.log")).toBeInTheDocument();
    expect(screen.getByLabelText("Maximum records to analyze")).toHaveValue("10000");
  });
});
