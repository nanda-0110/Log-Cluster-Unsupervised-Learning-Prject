import { fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listRepresentations } from "../../services/api/experiments";
import { testRepresentation } from "../../test/fixtures";
import { appRoutes } from "../../app/router";

vi.mock("../../services/api/experiments", () => ({
  listRepresentations: vi.fn(),
}));

function renderPage() {
  const router = createMemoryRouter(appRoutes, {
    initialEntries: ["/dashboard/representations"],
  });
  render(<RouterProvider router={router} />);
}

describe("representations page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders metadata and checksums from the API contract only", async () => {
    vi.mocked(listRepresentations).mockResolvedValue([testRepresentation]);

    renderPage();

    expect(await screen.findByText("10,000 × 100")).toBeInTheDocument();
    expect(screen.getByText("Component count: 100")).toBeInTheDocument();
    expect(
      screen.queryByText(/feature type|artifact availability/i),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("View artifact checksums"));
    expect(screen.getByText(testRepresentation.matrix_checksum)).toBeInTheDocument();
    expect(
      screen.getByText(testRepresentation.artifact_manifest_checksum),
    ).toBeInTheDocument();
  });

  it("uses neutral terminology for a reduced feature representation", async () => {
    vi.mocked(listRepresentations).mockResolvedValue([
      {
        ...testRepresentation,
        representation_id: "tfidf_reference_pca_100",
        method: "TruncatedSVD",
      },
    ]);

    renderPage();

    expect(
      await screen.findByText(
        "Representation type: Approved Reduced Feature Representation",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("tfidf_reference_reduced_100")).toBeInTheDocument();
    expect(screen.queryByText(/PCA|SVD|Truncated/i)).not.toBeInTheDocument();
  });

  it("renders an honest empty state", async () => {
    vi.mocked(listRepresentations).mockResolvedValue([]);

    renderPage();

    expect(await screen.findByText("No representations available")).toBeInTheDocument();
  });

  it("renders a retryable error state", async () => {
    vi.mocked(listRepresentations).mockRejectedValue(new Error("Catalog unavailable."));

    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("Catalog unavailable.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
