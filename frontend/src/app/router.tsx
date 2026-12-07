import { createBrowserRouter, type RouteObject } from "react-router-dom";

import { App } from "./App";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { ExperimentCreatePage } from "../features/experiments/ExperimentCreatePage";
import { ExperimentDetailPage } from "../features/experiments/ExperimentDetailPage";
import { ExperimentsPage } from "../features/experiments/ExperimentsPage";
import { LandingPage } from "../features/landing/LandingPage";
import { NotFoundPage } from "../features/landing/NotFoundPage";
import { LogIntelligencePage } from "../features/log-intelligence/LogIntelligencePage";
import { PrivacyGuardianPage } from "../features/privacy/PrivacyGuardianPage";
import { RepresentationsPage } from "../features/representations/RepresentationsPage";

export const appRoutes: RouteObject[] = [
  {
    path: "/",
    element: <LandingPage />,
  },
  {
    path: "/dashboard",
    element: <App />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "experiments", element: <ExperimentsPage /> },
      { path: "experiments/new", element: <ExperimentCreatePage /> },
      { path: "experiments/:experimentId", element: <ExperimentDetailPage /> },
      { path: "representations", element: <RepresentationsPage /> },
      { path: "privacy", element: <PrivacyGuardianPage /> },
      { path: "log-intelligence", element: <LogIntelligencePage /> },
    ],
  },
  { path: "*", element: <NotFoundPage /> },
];

export const router = createBrowserRouter(appRoutes);
