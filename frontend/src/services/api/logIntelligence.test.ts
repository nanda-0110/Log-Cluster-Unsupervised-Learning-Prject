import { afterEach, describe, expect, it, vi } from "vitest";

import { analyzeExperimentLogs, analyzeLogFile } from "./experiments";
import type { LogIntelligenceResponse } from "../../types/logIntelligence";

const response: LogIntelligenceResponse = {
  source_mode: "upload",
  source_filename: "diagnostic.log",
  experiment_id: null,
  records_analyzed: 1,
  records_available: 1,
  error_count: 1,
  warning_count: 0,
  recurring_pattern_count: 0,
  notable_finding_count: 1,
  findings: [],
  time_buckets: [],
  timestamps_available: false,
  records_truncated: false,
  findings_truncated: false,
  unstructured_record_count: 1,
  format_note: null,
  scope_note: "Bounded analysis.",
  explanation_method: "transparent_rules",
  advisory_note: "Advisory only.",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("log-intelligence API client", () => {
  it("uploads a file with the configured record bound", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(response), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["ERROR timed out"], "diagnostic log.log", {
      type: "text/plain",
    });

    await expect(analyzeLogFile(file, 5_000)).resolves.toEqual(response);

    const [url, request] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(url.pathname).toBe("/api/v1/log-intelligence/analyze");
    expect(url.searchParams.get("limit")).toBe("5000");
    expect(new Headers(request.headers).get("X-File-Name")).toBe(
      "diagnostic%20log.log",
    );
    expect(request.body).toBe(file);
  });

  it("loads saved experiment intelligence without posting or rerunning a job", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ...response, source_mode: "experiment" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await analyzeExperimentLogs("experiment/id");

    const [url, request] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(url.pathname).toBe("/api/v1/log-intelligence/experiments/experiment%2Fid");
    expect(request.method).toBeUndefined();
    expect(request.body).toBeUndefined();
  });
});
