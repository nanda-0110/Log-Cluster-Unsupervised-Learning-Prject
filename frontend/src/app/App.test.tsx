import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { appRoutes } from "./router";

vi.mock("../services/api/experiments", () => ({
  getExperimentMetrics: vi.fn(),
  listExperiments: vi.fn().mockResolvedValue({
    items: [],
    total: 0,
    limit: 5,
    offset: 0,
  }),
  listRepresentations: vi.fn().mockResolvedValue([]),
}));

describe("application shell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders the public website and navigates to the workspace", async () => {
    const user = userEvent.setup();
    const router = createMemoryRouter(appRoutes, { initialEntries: ["/"] });

    render(<RouterProvider router={router} />);

    expect(screen.getByRole("heading", { name: /Turn raw logs into meaningful intelligence/i })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Explore Dashboard" }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByText("HDFS v1 workspace")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Workspace navigation" })).toBeInTheDocument();
  });

  it("opens the responsive public navigation", async () => {
    const user = userEvent.setup();
    const router = createMemoryRouter(appRoutes, { initialEntries: ["/"] });

    render(<RouterProvider router={router} />);
    await user.click(screen.getByRole("button", { name: "Open navigation" }));

    expect(screen.getByRole("navigation", { name: "Mobile navigation" })).toBeInTheDocument();
    expect(
      within(screen.getByRole("navigation", { name: "Mobile navigation" })).getByRole(
        "link",
        { name: "How it works" },
      ),
    ).toHaveAttribute(
      "href",
      "#how-it-works",
    );
  });

  it("renders a not-found page for unknown routes", () => {
    const router = createMemoryRouter(appRoutes, { initialEntries: ["/not-a-page"] });

    render(<RouterProvider router={router} />);

    expect(screen.getByRole("heading", { name: "This page isn’t in the pattern." })).toBeInTheDocument();
  });
});
