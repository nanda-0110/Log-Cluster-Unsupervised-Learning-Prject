import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  createExperiment,
  getExperiment,
  getExperimentClusters,
  getExperimentExplanations,
  getExperimentMetrics,
  getExperimentVisualization,
  getRepresentation,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import {
  experimentList,
  testClusters,
  testExperiment,
  testExplanations,
  testMetrics,
  testRepresentation,
  testVisualization,
} from "../../test/fixtures";
import { appRoutes } from "../../app/router";

vi.mock("../../services/api/experiments", () => ({
  createExperiment: vi.fn(),
  getExperiment: vi.fn(),
  getExperimentClusters: vi.fn(),
  getExperimentExplanations: vi.fn(),
  getExperimentMetrics: vi.fn(),
  getExperimentVisualization: vi.fn(),
  getRepresentation: vi.fn(),
  listExperiments: vi.fn(),
  listRepresentations: vi.fn(),
}));

function renderAt(path: string) {
  const router = createMemoryRouter(appRoutes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

describe("experiment workflows", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listRepresentations).mockResolvedValue([testRepresentation]);
    vi.mocked(listExperiments).mockResolvedValue(experimentList());
    vi.mocked(getRepresentation).mockResolvedValue(testRepresentation);
    vi.mocked(getExperimentVisualization).mockResolvedValue(testVisualization);
  });

  it("applies backend filters and paginates experiment results", async () => {
    const user = userEvent.setup();
    vi.mocked(listExperiments).mockImplementation(async (params = {}) =>
      experimentList([testExperiment], 21, 20, params.offset ?? 0),
    );

    renderAt("/dashboard/experiments");
    expect(
      await screen.findByRole("link", { name: testExperiment.id }),
    ).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by status"), "completed");
    await waitFor(() =>
      expect(listExperiments).toHaveBeenLastCalledWith({
        algorithm: undefined,
        representation: undefined,
        status: "completed",
        limit: 20,
        offset: 0,
      }),
    );

    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(listExperiments).toHaveBeenLastCalledWith({
        algorithm: undefined,
        representation: undefined,
        status: "completed",
        limit: 20,
        offset: 20,
      }),
    );
  });

  it("shows a real empty state for a filtered list", async () => {
    vi.mocked(listExperiments).mockResolvedValue(experimentList([], 0));

    renderAt("/dashboard/experiments");

    expect(
      await screen.findByText("No experiments match these filters"),
    ).toBeInTheDocument();
  });

  it("validates cluster count against the selected sample before submission", async () => {
    const user = userEvent.setup();
    renderAt("/dashboard/experiments/new");

    const sampleSizeInput = await screen.findByLabelText("Sample size");
    await user.clear(sampleSizeInput);
    await user.type(sampleSizeInput, "5");
    await user.click(screen.getByRole("button", { name: "Start experiment" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Clusters cannot exceed the sample size.",
    );
    expect(createExperiment).not.toHaveBeenCalled();
  });

  it("shows neutral reduction details for a legacy SVD representation", async () => {
    vi.mocked(listRepresentations).mockResolvedValue([
      {
        ...testRepresentation,
        representation_id: "tfidf_reference",
        method: "TruncatedSVD",
      },
    ]);

    renderAt("/dashboard/experiments/new");

    expect(
      await screen.findByText(
        "Dimensionality Reduction: Reduced Feature Representation",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Dimensionality-reduction method"),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Component count")).toHaveValue("100");
    expect(
      screen.getByText(
        /14,068 features → 100-dimensional reduced feature representation/,
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByText("42.00%")).toHaveLength(2);
  });

  it("submits a valid supported configuration and opens the returned experiment", async () => {
    const user = userEvent.setup();
    const queuedExperiment = { ...testExperiment, status: "queued" as const };
    vi.mocked(createExperiment).mockResolvedValue(queuedExperiment);
    vi.mocked(getExperiment).mockResolvedValue(queuedExperiment);

    renderAt("/dashboard/experiments/new");
    await screen.findByLabelText("Source representation");
    await user.click(screen.getByRole("button", { name: "Start experiment" }));

    await waitFor(() =>
      expect(createExperiment).toHaveBeenCalledWith({
        algorithm: "kmeans",
        representation_id: "tfidf_reference_pca_100",
        component_count: 100,
        sample_size: 2000,
        sampling_seed: 42,
        evaluation_seed: 42,
        parameters: {
          n_clusters: 8,
          random_state: 42,
          init: "k-means++",
          n_init: 10,
          max_iter: 300,
          tol: 0.0001,
        },
      }),
    );
    expect(
      await screen.findByText(
        "Status refreshes automatically while the in-process worker is running.",
      ),
    ).toBeInTheDocument();
  });

  it("renders actual results and never renders representative log records", async () => {
    const user = userEvent.setup();
    vi.mocked(getExperiment).mockResolvedValue(testExperiment);
    vi.mocked(getExperimentMetrics).mockResolvedValue(testMetrics);
    vi.mocked(getExperimentClusters).mockResolvedValue(testClusters);
    vi.mocked(getExperimentVisualization).mockResolvedValue(testVisualization);
    vi.mocked(getExperimentExplanations).mockResolvedValue(testExplanations);

    renderAt(`/dashboard/experiments/${testExperiment.id}`);

    expect(await screen.findByText("Silhouette score")).toBeInTheDocument();
    const metricsSection = screen
      .getByRole("heading", { name: "Evaluation metrics" })
      .closest("section");
    expect(metricsSection).not.toBeNull();
    expect(
      within(metricsSection as HTMLElement).getByText("Clusters"),
    ).toBeInTheDocument();
    expect(
      within(metricsSection as HTMLElement).getByText("Davies–Bouldin index"),
    ).toBeInTheDocument();
    expect(
      within(metricsSection as HTMLElement).queryByText("Calinski–Harabasz score"),
    ).not.toBeInTheDocument();
    expect(
      within(metricsSection as HTMLElement).getByText("Noise ratio"),
    ).toBeInTheDocument();
    expect(
      within(metricsSection as HTMLElement).getByText("Noise records"),
    ).toBeInTheDocument();
    expect(
      within(metricsSection as HTMLElement).getByText("Evaluated records"),
    ).toBeInTheDocument();
    expect(
      within(metricsSection as HTMLElement).getByText("Average cluster size"),
    ).toBeInTheDocument();
    expect(within(metricsSection as HTMLElement).getAllByRole("article")).toHaveLength(
      7,
    );
    expect(screen.getByText("0.410")).toBeInTheDocument();
    expect(screen.getAllByText("Cluster 0").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Noise").length).toBeGreaterThan(0);
    const clusterTable = screen
      .getByRole("heading", { name: "Cluster summaries" })
      .closest("section")
      ?.querySelector("table");
    expect(clusterTable).not.toBeNull();
    expect(
      within(clusterTable as HTMLElement).getByRole("columnheader", {
        name: "Share of fitted sample",
      }),
    ).toBeInTheDocument();
    expect(
      within(clusterTable as HTMLElement).queryByRole("columnheader", {
        name: "Pattern Interpretation",
      }),
    ).not.toBeInTheDocument();
    expect(within(clusterTable as HTMLElement).getByText("70.00%")).toBeInTheDocument();
    expect(within(clusterTable as HTMLElement).getByText("5.00%")).toBeInTheDocument();
    expect(
      within(clusterTable as HTMLElement).getAllByRole("columnheader"),
    ).toHaveLength(3);
    expect(
      screen.getByRole("img", { name: /Cluster size distribution/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /sampled records/ })).toBeInTheDocument();
    const visualization = await screen.findByRole("img", {
      name: "Cluster visualization",
    });

    expect(screen.queryByText(/PCA|SVD|Truncated/i)).not.toBeInTheDocument();
    expect(visualization.querySelector("circle")).toHaveAttribute(
      "aria-label",
      "Record ID: 1001; Cluster ID: 0",
    );
    expect(visualization.querySelector("circle > title")).toHaveTextContent(
      "Record ID: 1001; Cluster ID: 0",
    );
    expect(screen.getByText("100 dimensions")).toBeInTheDocument();
    expect(screen.getAllByText("Explained variance")).toHaveLength(1);
    expect(screen.getByText("42.00%")).toBeInTheDocument();
    expect(screen.getByText("24.70 s")).toBeInTheDocument();
    expect(screen.getByText(/Synthetic profile summary/)).toBeInTheDocument();
    expect(screen.queryByText("synthetic normalized message")).not.toBeInTheDocument();
    expect(screen.queryByText("BLOCK_SYNTHETIC_1")).not.toBeInTheDocument();
    expect(screen.queryByText("BLOCK_NOISE_SYNTHETIC_2")).not.toBeInTheDocument();
    await user.selectOptions(
      screen.getByLabelText("Filter clusters in visualization"),
      "-1",
    );
    await waitFor(() =>
      expect(getExperimentVisualization).toHaveBeenLastCalledWith(testExperiment.id, {
        limit: 1_000,
        cluster_id: -1,
      }),
    );
  });

  it("renders a safe failure summary without requesting completed-only results", async () => {
    vi.mocked(getExperiment).mockResolvedValue({
      ...testExperiment,
      status: "failed",
      error_code: "experiment_failed",
      error_summary: "The synthetic run could not complete.",
    });

    renderAt(`/dashboard/experiments/${testExperiment.id}`);

    expect(
      await screen.findByText("The synthetic run could not complete."),
    ).toBeInTheDocument();
    expect(getExperimentMetrics).not.toHaveBeenCalled();
  });

  it("uses neutral result labels and hides the implementation method", async () => {
    vi.mocked(getExperiment).mockResolvedValue({
      ...testExperiment,
      representation: "tfidf_reference",
      input_artifact_reference: "svd:tfidf_reference:100",
      configuration: {
        ...testExperiment.configuration,
        dimensionality_reduction: {
          method: "TruncatedSVD",
          component_count: 100,
          original_feature_count: 14_068,
        },
      },
    });
    vi.mocked(getRepresentation).mockResolvedValue({
      ...testRepresentation,
      representation_id: "tfidf_reference",
      method: "TruncatedSVD",
    });

    renderAt(`/dashboard/experiments/${testExperiment.id}`);

    expect(
      await screen.findByLabelText("Reduced feature representation metrics"),
    ).toBeInTheDocument();
    expect(screen.getByText("100 dimensions")).toBeInTheDocument();
    expect(screen.queryByText(/"method": "TruncatedSVD"/)).not.toBeInTheDocument();
    expect(screen.queryByText(/PCA|SVD|Truncated/)).not.toBeInTheDocument();
    expect(getExperimentVisualization).not.toHaveBeenCalled();
    expect(getRepresentation).toHaveBeenCalledWith("tfidf_reference");
  });

  it("compares metrics only for compatible completed experiments", async () => {
    const user = userEvent.setup();
    const secondExperiment = {
      ...testExperiment,
      id: "ddc1bc84-c003-4476-87a3-e8707956020b",
      algorithm: "dbscan" as const,
    };
    vi.mocked(listExperiments).mockResolvedValue(
      experimentList([testExperiment, secondExperiment], 2),
    );
    vi.mocked(getExperimentMetrics)
      .mockResolvedValueOnce(testMetrics)
      .mockResolvedValueOnce({
        ...testMetrics,
        experiment_id: secondExperiment.id,
        silhouette_score: 0.22,
      });

    renderAt("/dashboard/experiments");

    await user.click(
      await screen.findByRole("checkbox", {
        name: `Select ${testExperiment.id} for comparison`,
      }),
    );
    await user.click(
      screen.getByRole("checkbox", {
        name: `Select ${secondExperiment.id} for comparison`,
      }),
    );
    await user.click(screen.getByRole("button", { name: "Compare selected" }));

    expect(await screen.findByText("0.410")).toBeInTheDocument();
    expect(screen.getByText("0.220")).toBeInTheDocument();
    expect(getExperimentMetrics).toHaveBeenCalledTimes(2);
  });
});
