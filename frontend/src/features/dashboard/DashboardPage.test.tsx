import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getExperimentMetrics,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import {
  experimentList,
  testExperiment,
  testMetrics,
  testRepresentation,
} from "../../test/fixtures";
import { DashboardPage } from "./DashboardPage";

vi.mock("../../services/api/experiments", () => ({
  getExperimentMetrics: vi.fn(),
  listExperiments: vi.fn(),
  listRepresentations: vi.fn(),
}));

const renderPage = () =>
  render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );

describe("dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders experiment counts, recent records and discovered representations", async () => {
    vi.mocked(listExperiments).mockImplementation(async (params = {}) => {
      if (params.status === "completed") {
        return experimentList([], 3, 1);
      }
      if (params.status === "running") {
        return experimentList([], 1, 1);
      }
      if (params.status === "failed") {
        return experimentList([], 2, 1);
      }
      return experimentList([testExperiment], 8, 5);
    });
    vi.mocked(listRepresentations).mockResolvedValue([testRepresentation]);
    vi.mocked(getExperimentMetrics).mockResolvedValue(testMetrics);

    renderPage();

    expect(await screen.findAllByText("tfidf_reference_reduced_100")).toHaveLength(2);
    expect(screen.getByText("Total experiments")).toBeInTheDocument();
    expect(screen.getByText("8", { selector: "p" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: testExperiment.id })).toHaveAttribute(
      "href",
      `/dashboard/experiments/${testExperiment.id}`,
    );
    expect(screen.getByText("K-Means")).toBeInTheDocument();
    expect(listExperiments).toHaveBeenCalledWith({ status: "completed", limit: 1 });
    expect(listExperiments).toHaveBeenCalledWith({ status: "running", limit: 1 });
    expect(listExperiments).toHaveBeenCalledWith({ status: "failed", limit: 1 });
  });

  it("shows neutral metrics for the recovered reduced representation", async () => {
    vi.mocked(listExperiments).mockResolvedValue(experimentList([], 0));
    vi.mocked(listRepresentations).mockResolvedValue([
      {
        ...testRepresentation,
        representation_id: "tfidf_reference",
        method: "TruncatedSVD",
      },
    ]);

    renderPage();

    expect(
      await screen.findByText("Reduced feature representation"),
    ).toBeInTheDocument();
    expect(screen.getByText("Component count")).toBeInTheDocument();
    expect(screen.getByText("Explained variance")).toBeInTheDocument();
    expect(screen.getByText("Processing duration")).toBeInTheDocument();
    expect(screen.getByText("100 dimensions")).toBeInTheDocument();
    expect(screen.getByText("42.00%")).toBeInTheDocument();
    expect(screen.getByText("24.70 s")).toBeInTheDocument();
    expect(screen.queryByText("PCA")).not.toBeInTheDocument();
    expect(screen.queryByText("Truncated SVD (legacy)")).not.toBeInTheDocument();
  });

  it("renders actual evaluation values from the latest completed experiment", async () => {
    vi.mocked(listExperiments).mockImplementation(async (params = {}) => {
      if (params.status === "completed") {
        return experimentList([testExperiment], 1, 1);
      }
      return experimentList([], 0, 1);
    });
    vi.mocked(listRepresentations).mockResolvedValue([]);
    vi.mocked(getExperimentMetrics).mockResolvedValue(testMetrics);

    renderPage();

    expect(await screen.findByText("Latest completed evaluation")).toBeInTheDocument();
    expect(screen.getByText("0.410")).toBeInTheDocument();
    expect(screen.getByText("5.00%")).toBeInTheDocument();
    expect(getExperimentMetrics).toHaveBeenCalledWith(testExperiment.id);
  });

  it("shows loading and empty states without inventing experiment data", async () => {
    const resolveLists: ((value: ReturnType<typeof experimentList>) => void)[] = [];
    vi.mocked(listExperiments).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLists.push(resolve);
        }),
    );
    vi.mocked(listRepresentations).mockResolvedValue([]);

    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading dashboard data");

    resolveLists.forEach((resolve) => resolve(experimentList([], 0)));
    expect(await screen.findByText("No experiments yet")).toBeInTheDocument();
    expect(screen.getByText("No representations available")).toBeInTheDocument();
  });

  it("shows a retryable API error", async () => {
    vi.mocked(listExperiments).mockRejectedValue(new Error("Service unavailable."));
    vi.mocked(listRepresentations).mockResolvedValue([]);

    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("Service unavailable.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
