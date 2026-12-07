import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getExperimentClusters,
  getExperimentMetrics,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import type {
  ClusterPageResponse,
  Experiment,
  ExperimentListResponse,
  ExperimentMetrics,
  Representation,
} from "../../types/api";
import { MethodologyDashboard } from "./MethodologyDashboard";

vi.mock("../../services/api/experiments", () => ({
  getExperimentClusters: vi.fn(),
  getExperimentMetrics: vi.fn(),
  listExperiments: vi.fn(),
  listRepresentations: vi.fn(),
}));

const firstExperiment: Experiment = {
  id: "run-kmeans",
  algorithm: "kmeans",
  representation: "tfidf_reference",
  configuration: {
    evaluation_sample_limit: 2_000,
    dimensionality_reduction: { method: "TruncatedSVD" },
  },
  component_count: 100,
  sample_size: 100,
  sample_seed: 42,
  evaluation_seed: 42,
  status: "completed",
  created_at: "2026-12-01T10:00:00Z",
  started_at: "2026-12-01T10:00:01Z",
  completed_at: "2026-12-01T10:00:02Z",
  duration_seconds: 1.25,
  input_artifact_reference: "svd:tfidf_reference:100",
  input_checksum: "matrix-sha256",
  output_artifact_reference: "api-experiments:run-kmeans",
  error_code: null,
  error_summary: null,
};

const secondExperiment: Experiment = {
  ...firstExperiment,
  id: "run-dbscan",
  algorithm: "dbscan",
  duration_seconds: 2.5,
};

const representation: Representation = {
  representation_id: "tfidf_reference",
  source_representation_id: "tfidf_reference",
  method: "TruncatedSVD",
  component_count: 100,
  row_count: 300_000,
  feature_count: 100,
  original_feature_count: 14_068,
  explained_variance_ratio: 0.25,
  cumulative_explained_variance_ratio: 0.25,
  processing_duration_seconds: 100,
  matrix_checksum: "matrix-sha256",
  artifact_manifest_checksum: "manifest-sha256",
};

const approvedRepresentations: Representation[] = [
  representation,
  { ...representation, representation_id: "tfidf_plus_categorical" },
  { ...representation, representation_id: "tfidf_plus_numeric" },
  { ...representation, representation_id: "tfidf_plus_combined" },
];

function metrics(
  experimentId: string,
  silhouetteScore: number | null = 0.62,
): ExperimentMetrics {
  return {
    experiment_id: experimentId,
    silhouette_score: silhouetteScore,
    davies_bouldin_index: 0.71,
    calinski_harabasz_score: 84.4,
    cluster_count: 2,
    noise_ratio: 0.1,
    noise_count: 10,
    sample_count: 100,
    evaluation_sample_count: 80,
    minimum_cluster_size: 40,
    maximum_cluster_size: 50,
    average_cluster_size: 45,
    metric_details: {
      metrics: {
        silhouette: {
          value: silhouetteScore,
          reason:
            silhouetteScore === null ? "at least two clusters are required" : null,
          sample_count: 80,
          duration_seconds: 0.02,
        },
        davies_bouldin: {
          value: 0.71,
          reason: null,
          sample_count: 80,
          duration_seconds: 0.01,
        },
        calinski_harabasz: {
          value: 84.4,
          reason: null,
          sample_count: 80,
          duration_seconds: 0.01,
        },
      },
      cluster_summary: {},
      evaluation_sample_count: 80,
      duration_seconds: 0.05,
    },
  };
}

const clusterPage: ClusterPageResponse = {
  items: [
    { cluster_id: 0, record_count: 50, percentage: 50, noise: false },
    { cluster_id: 1, record_count: 40, percentage: 40, noise: false },
    { cluster_id: -1, record_count: 10, percentage: 10, noise: true },
  ],
  total: 3,
  limit: 100,
  offset: 0,
  sample_count: 100,
  cluster_count: 2,
  noise_count: 10,
  noise_ratio: 0.1,
};

function completedList(items: Experiment[]): ExperimentListResponse {
  return { items, total: items.length, limit: 100, offset: 0 };
}

function renderDashboard() {
  return render(<MethodologyDashboard />);
}

describe("Log Intelligence methodology dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listRepresentations).mockResolvedValue(approvedRepresentations);
    vi.mocked(listExperiments).mockResolvedValue(
      completedList([firstExperiment, secondExperiment]),
    );
    vi.mocked(getExperimentMetrics).mockImplementation(async (id) => metrics(id));
    vi.mocked(getExperimentClusters).mockResolvedValue(clusterPage);
  });

  it("shows the active backend method, pipeline, and distinct algorithm capabilities", async () => {
    renderDashboard();

    expect(
      await screen.findByText("Approved Reduced Feature Representation"),
    ).toBeInTheDocument();
    expect(screen.getByText("Representation Catalog")).toBeInTheDocument();
    expect(screen.getByText("4 approved representations")).toBeInTheDocument();
    expect(screen.getByText("Feature Dimensions")).toBeInTheDocument();
    expect(screen.getByText("14,068 → 100")).toBeInTheDocument();
    expect(
      screen.queryByText(/(?:SVD|PCA|Principal Component)/i),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/Raw Log Data/)).toBeInTheDocument();
    expect(screen.getByText(/TF-IDF Feature Extraction/)).toBeInTheDocument();
    const algorithmBadges = [
      ["K-Means", "Predicts new records"],
      ["MiniBatch K-Means", "Predicts new records"],
      ["DBSCAN", "Detects noise"],
      ["Agglomerative Clustering", "Hierarchical grouping"],
      ["HDBSCAN", "Variable-density clustering"],
    ] as const;
    for (const [algorithm, badge] of algorithmBadges) {
      const card = screen.getByRole("heading", { name: algorithm }).closest("details");
      expect(card).not.toBeNull();
      expect(within(card as HTMLElement).getByText(badge)).toBeInTheDocument();
    }
    expect(screen.queryByText("No new-record prediction")).not.toBeInTheDocument();
    await userEvent
      .setup()
      .click(screen.getByRole("heading", { name: "Agglomerative Clustering" }));
    expect(screen.getByText(/restricts it to 2,000 rows/)).toBeInTheDocument();
    expect(listRepresentations).toHaveBeenCalledOnce();
  });

  it("renders persisted metric values, sample sizes, and cluster distribution", async () => {
    renderDashboard();

    expect(await screen.findByText("Silhouette Score")).toBeInTheDocument();
    expect(screen.getByText("0.62")).toBeInTheDocument();
    expect(screen.getByText("0.71")).toBeInTheDocument();
    expect(screen.getAllByText("Evaluation sample: 80")).toHaveLength(2);
    expect(
      screen.queryByRole("heading", { name: "Calinski-Harabasz Index" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Stability" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Not available for one run")).not.toBeInTheDocument();
    expect(screen.getAllByText("10%")).toHaveLength(2);
    expect(screen.getByText("Cluster Size Distribution")).toBeInTheDocument();
    expect(screen.getByText("Noise (-1)")).toBeInTheDocument();
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(getExperimentMetrics).toHaveBeenCalledWith(firstExperiment.id);
    expect(getExperimentClusters).toHaveBeenCalledWith(firstExperiment.id, {
      limit: 100,
      offset: 0,
    });
  });

  it("shows unavailable metrics instead of converting null scores to zero", async () => {
    vi.mocked(getExperimentMetrics).mockImplementation(async (id) => metrics(id, null));
    renderDashboard();

    const silhouetteHeading = await screen.findByRole("heading", {
      name: "Silhouette Score",
    });
    const card = silhouetteHeading.closest("article");
    expect(card).not.toBeNull();
    expect(within(card as HTMLElement).getByText("Not available")).toBeInTheDocument();
    expect(
      within(card as HTMLElement).getByText(
        "Not computed: at least two clusters are required",
      ),
    ).toBeInTheDocument();
    expect(within(card as HTMLElement).queryByText(/^0(?:\.0+)?$/)).toBeNull();
  });

  it("compares compatible completed runs using persisted values only", async () => {
    const user = userEvent.setup();
    renderDashboard();

    await user.click(
      await screen.findByRole("button", { name: "Compare experiments" }),
    );
    expect(screen.getByText("run-kmea", { selector: "td" })).toBeInTheDocument();
    expect(screen.getByText("run-dbsc", { selector: "td" })).toBeInTheDocument();
    expect(
      screen.getAllByText("Shared subset · 100 records", { selector: "td" }),
    ).toHaveLength(2);
    expect(screen.getAllByText("0.62", { selector: "td" })).toHaveLength(2);
    expect(screen.getByText(/not a universal algorithm ranking/i)).toBeInTheDocument();
    expect(getExperimentMetrics).toHaveBeenCalledWith(secondExperiment.id);
  });

  it("disables comparison for experiments with different sampling seeds", async () => {
    vi.mocked(listExperiments).mockResolvedValue(
      completedList([firstExperiment, { ...secondExperiment, sample_seed: 99 }]),
    );
    renderDashboard();

    const compareButton = await screen.findByRole("button", {
      name: "Compare experiments",
    });
    expect(compareButton).toBeDisabled();
    expect(
      screen.getByText(/Select two distinct experiments with matching subset/),
    ).toBeInTheDocument();
  });

  it("keeps historical experiments separate from live results and rule-based validation", async () => {
    renderDashboard();

    const historySummary = await screen.findByText("Historical Experiment Context");
    await userEvent.setup().click(historySummary);
    expect(screen.getByText("139")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    const fullReferenceCard = screen.getByText(
      "Completed full-reference run",
    ).parentElement;
    const algorithmCard = screen.getByText("Algorithms evaluated").parentElement;
    const representationCard = screen.getByText(
      "Approved 100-component representations",
    ).parentElement;
    expect(fullReferenceCard).not.toBeNull();
    expect(algorithmCard).not.toBeNull();
    expect(representationCard).not.toBeNull();
    expect(within(fullReferenceCard as HTMLElement).getByText("1")).toBeInTheDocument();
    expect(within(algorithmCard as HTMLElement).getByText("5")).toBeInTheDocument();
    expect(
      within(representationCard as HTMLElement).getByText("4"),
    ).toBeInTheDocument();
    expect(screen.getByText("phase72_controlled_20261202T190652Z")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Formal predictive accuracy has not yet been established for the rule-based Log Intelligence engine\./,
      ),
    ).toBeInTheDocument();
    const evaluationSection = screen.getByRole("region", {
      name: "Model Evaluation",
    });
    expect(
      within(evaluationSection).queryByText(/Formal predictive accuracy/),
    ).toBeNull();
  });

  it("shows helpful empty states without inventing evaluation results", async () => {
    vi.mocked(listExperiments).mockResolvedValue(completedList([]));
    renderDashboard();

    expect(
      await screen.findByText(/No completed experiments are available yet/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/At least two completed experiments are needed/),
    ).toBeInTheDocument();
    expect(getExperimentMetrics).not.toHaveBeenCalled();
  });
});
