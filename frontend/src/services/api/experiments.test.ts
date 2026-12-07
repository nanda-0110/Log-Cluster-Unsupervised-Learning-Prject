import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./client";
import {
  createExperiment,
  getExperimentVisualization,
  listExperiments,
} from "./experiments";
import { getApiHealth } from "./health";
import type { ExperimentCreateRequest } from "../../types/api";
import { testExperiment } from "../../test/fixtures";

describe("experiment API client", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("encodes supported experiment filters and pagination", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ items: [], total: 0, limit: 10, offset: 20 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    await listExperiments({
      algorithm: "dbscan",
      representation: "tfidf_reference_pca_100",
      status: "completed",
      limit: 10,
      offset: 20,
    });

    const requestUrl = new URL(String(fetchMock.mock.calls[0]?.[0]));
    expect(requestUrl.pathname).toBe("/api/v1/experiments");
    expect(requestUrl.searchParams.get("algorithm")).toBe("dbscan");
    expect(requestUrl.searchParams.get("representation")).toBe("tfidf_reference_pca_100");
    expect(requestUrl.searchParams.get("status")).toBe("completed");
    expect(requestUrl.searchParams.get("limit")).toBe("10");
    expect(requestUrl.searchParams.get("offset")).toBe("20");
  });

  it("uses the versioned health endpoint", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ status: "ok", service: "Log Cluster API", version: "0.1.0" }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    await getApiHealth();

    expect(new URL(String(fetchMock.mock.calls[0]?.[0])).pathname).toBe(
      "/api/v1/health",
    );
  });

  it("posts the typed experiment request body", async () => {
    const request: ExperimentCreateRequest = {
      algorithm: "kmeans",
      representation_id: "tfidf_reference_pca_100",
      component_count: 100,
      sample_size: 100,
      sampling_seed: 42,
      evaluation_seed: 42,
      parameters: {
        n_clusters: 3,
        random_state: 42,
        init: "k-means++",
        n_init: 10,
        max_iter: 300,
        tol: 0.0001,
      },
    };
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify(testExperiment), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await createExperiment(request);

    const [, options] = fetchMock.mock.calls[0] ?? [];
    expect(options?.method).toBe("POST");
    expect(new Headers(options?.headers).get("Content-Type")).toBe(
      "application/json",
    );
    expect(JSON.parse(String(options?.body))).toEqual(request);
  });

  it("requests a bounded PCA visualization with an optional cluster filter", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({
          experiment_id: testExperiment.id,
          method: "PCA",
          sample_count: 10,
          displayed_count: 3,
          cluster_filter_id: -1,
          explained_variance_ratio: [0.2, 0.1],
          points: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    await getExperimentVisualization(testExperiment.id, {
      limit: 3,
      cluster_id: -1,
    });

    const requestUrl = new URL(String(fetchMock.mock.calls[0]?.[0]));
    expect(requestUrl.pathname).toBe(
      `/api/v1/experiments/${testExperiment.id}/visualization`,
    );
    expect(requestUrl.searchParams.get("limit")).toBe("3");
    expect(requestUrl.searchParams.get("cluster_id")).toBe("-1");
  });

  it("preserves safe API validation errors", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({
          code: "validation_error",
          message: "The request is invalid.",
          errors: [{ field: "parameters.n_clusters", type: "greater_than" }],
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(
      listExperiments(),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      code: "validation_error",
      message: "The request is invalid.",
      validationErrors: [
        { field: "parameters.n_clusters", type: "greater_than" },
      ],
    } satisfies Partial<ApiError>);
  });

  it("uses a safe fallback when an HTTP error has no JSON body", async () => {
    fetchMock.mockResolvedValue(new Response("not JSON", { status: 503 }));

    await expect(listExperiments()).rejects.toMatchObject({
      status: 503,
      code: "http_error",
      message: "The API request failed (503).",
    });
  });
});
