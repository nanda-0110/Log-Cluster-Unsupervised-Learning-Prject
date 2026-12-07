import { afterEach, describe, expect, it, vi } from "vitest";

import { downloadRedactedFile, scanPrivacyFile } from "./privacy";
import type { PrivacyScanResponse } from "../../types/privacy";

const scanResponse: PrivacyScanResponse = {
  filename: "diagnostic.log",
  size_bytes: 20,
  scan_status: "completed",
  match_count: 0,
  affected_line_count: 0,
  category_counts: [
    { category: "email", label: "Emails", count: 0 },
    { category: "ipv4", label: "IP addresses", count: 0 },
    { category: "secret", label: "Secrets / API keys", count: 0 },
    { category: "password", label: "Passwords", count: 0 },
    { category: "authorization", label: "Authorization tokens", count: 0 },
  ],
  findings: [],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("privacy API client", () => {
  it("uploads a selected log to the scan endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(scanResponse), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["log"], "system log.log", { type: "text/plain" });

    await expect(scanPrivacyFile(file)).resolves.toEqual(scanResponse);

    const [url, request] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(url.pathname).toBe("/api/v1/privacy/scan");
    expect(new Headers(request.headers).get("X-File-Name")).toBe("system%20log.log");
    expect(request.body).toBe(file);
  });

  it("requests redaction and returns the actual downloaded file", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response("[EMAIL_REDACTED]", {
        status: 200,
        headers: {
          "Content-Disposition": "attachment; filename*=UTF-8''system.redacted.log",
          "Content-Type": "text/plain",
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["user@example.com"], "system.log");

    const downloaded = await downloadRedactedFile(file, ["email", "ipv4"]);

    const [url, request] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(url.pathname).toBe("/api/v1/privacy/redact");
    expect(url.searchParams.get("categories")).toBe("email,ipv4");
    expect(downloaded.filename).toBe("system.redacted.log");
    await expect(downloaded.blob.text()).resolves.toBe("[EMAIL_REDACTED]");
    expect(request.body).toBe(file);
  });
});
