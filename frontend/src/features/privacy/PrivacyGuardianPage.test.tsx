import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { appRoutes } from "../../app/router";
import { downloadRedactedFile, scanPrivacyFile } from "../../services/api/privacy";
import type { PrivacyScanResponse } from "../../types/privacy";

vi.mock("../../services/api/privacy", () => ({
  downloadRedactedFile: vi.fn(),
  scanPrivacyFile: vi.fn(),
}));

const scanResult: PrivacyScanResponse = {
  filename: "diagnostic.log",
  size_bytes: 43,
  scan_status: "completed",
  match_count: 2,
  affected_line_count: 2,
  category_counts: [
    { category: "email", label: "Emails", count: 1 },
    { category: "ipv4", label: "IP addresses", count: 0 },
    { category: "secret", label: "Secrets / API keys", count: 1 },
    { category: "password", label: "Passwords", count: 0 },
    { category: "authorization", label: "Authorization tokens", count: 0 },
  ],
  findings: [
    {
      category: "email",
      line_number: 1,
      start_column: 6,
      end_column: 22,
      confidence: "high",
      detection_type: "email_pattern",
      redacted_preview: "[EMAIL_REDACTED]",
    },
    {
      category: "secret",
      line_number: 2,
      start_column: 8,
      end_column: 18,
      confidence: "medium",
      detection_type: "credential_assignment",
      redacted_preview: "[SECRET_REDACTED]",
    },
  ],
};

const allCategoriesContent =
  "email=user@example.com\n" +
  "ip=192.168.1.10\n" +
  "API_KEY=secret-value\n" +
  "password=hunter2\n" +
  "Authorization: Bearer bearer-value\n";

const allCategoriesScanResult: PrivacyScanResponse = {
  ...scanResult,
  size_bytes: allCategoriesContent.length,
  match_count: 5,
  affected_line_count: 5,
  category_counts: [
    { category: "email", label: "Emails", count: 1 },
    { category: "ipv4", label: "IP addresses", count: 1 },
    { category: "secret", label: "Secrets / API keys", count: 1 },
    { category: "password", label: "Passwords", count: 1 },
    { category: "authorization", label: "Authorization tokens", count: 1 },
  ],
  findings: [
    {
      category: "email",
      line_number: 1,
      start_column: 6,
      end_column: 22,
      confidence: "high",
      detection_type: "email_pattern",
      redacted_preview: "[EMAIL_REDACTED]",
    },
    {
      category: "ipv4",
      line_number: 2,
      start_column: 3,
      end_column: 15,
      confidence: "high",
      detection_type: "validated_ipv4_pattern",
      redacted_preview: "[IP_REDACTED]",
    },
    {
      category: "secret",
      line_number: 3,
      start_column: 8,
      end_column: 20,
      confidence: "medium",
      detection_type: "credential_assignment",
      redacted_preview: "[SECRET_REDACTED]",
    },
    {
      category: "password",
      line_number: 4,
      start_column: 9,
      end_column: 16,
      confidence: "medium",
      detection_type: "password_assignment",
      redacted_preview: "[SECRET_REDACTED]",
    },
    {
      category: "authorization",
      line_number: 5,
      start_column: 15,
      end_column: 34,
      confidence: "high",
      detection_type: "authorization_header",
      redacted_preview: "[TOKEN_REDACTED]",
    },
  ],
};

function renderPage() {
  const router = createMemoryRouter(appRoutes, {
    initialEntries: ["/dashboard/privacy"],
  });
  render(<RouterProvider router={router} />);
}

describe("Privacy Guardian page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("scans a selected file and renders safe findings and previews", async () => {
    const user = userEvent.setup();
    vi.mocked(scanPrivacyFile).mockResolvedValue(scanResult);
    const file = new File(
      ["email user@example.com\nAPI_KEY=top-secret\n"],
      "diagnostic.log",
      { type: "text/plain" },
    );

    renderPage();
    expect(screen.getAllByRole("link", { name: "Privacy Guardian" })).toHaveLength(2);
    await user.upload(screen.getByLabelText("Choose log file"), file);
    expect(screen.getByText("diagnostic.log")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Scan log" }));

    expect(await screen.findByText("Scan summary")).toBeInTheDocument();
    expect(screen.getByText("Sensitive matches")).toBeInTheDocument();
    expect(screen.getByText("Protected source preview")).toBeInTheDocument();
    expect(screen.getByText("Redacted preview")).toBeInTheDocument();
    expect(screen.getByText("[EMAIL_REDACTED]")).toBeInTheDocument();
    expect(screen.getByText("[SECRET_REDACTED]")).toBeInTheDocument();
    expect(screen.queryByText("user@example.com")).not.toBeInTheDocument();
    expect(screen.queryByText("top-secret")).not.toBeInTheDocument();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "No categories selected. Nothing will be redacted.",
    );
    expect(
      screen.getByRole("button", { name: "Download Redacted File" }),
    ).toBeDisabled();
    expect(downloadRedactedFile).not.toHaveBeenCalled();
    expect(scanPrivacyFile).toHaveBeenCalledWith(file);
  });

  it("applies category selections to the preview and downloaded file", async () => {
    const user = userEvent.setup();
    vi.mocked(scanPrivacyFile).mockResolvedValue(scanResult);
    const emailOnlyOutput = "email [EMAIL_REDACTED]\nAPI_KEY=top-secret\n";
    const emailOnlyBlob = new Blob([emailOnlyOutput], { type: "text/plain" });
    vi.mocked(downloadRedactedFile).mockResolvedValue({
      blob: emailOnlyBlob,
      filename: "diagnostic.redacted.log",
    });
    const createObjectURL = vi.fn(() => "blob:privacy-download");
    vi.stubGlobal("URL", {
      createObjectURL,
      revokeObjectURL: vi.fn(),
    });
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    const file = new File(
      ["email user@example.com\nAPI_KEY=top-secret\n"],
      "diagnostic.log",
      { type: "text/plain" },
    );

    renderPage();
    await user.upload(screen.getByLabelText("Choose log file"), file);
    await user.click(screen.getByRole("button", { name: "Scan log" }));
    await screen.findByText("Redacted preview");

    const emailCheckbox = screen.getByRole("checkbox", { name: /Emails/ });
    const secretCheckbox = screen.getByRole("checkbox", {
      name: /Secrets \/ API keys/,
    });
    expect(emailCheckbox).not.toBeChecked();
    expect(secretCheckbox).not.toBeChecked();
    await user.click(emailCheckbox);
    expect(emailCheckbox).toBeChecked();
    expect(screen.getByText(/API_KEY=top-secret/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Download Redacted File" }));

    await waitFor(() =>
      expect(downloadRedactedFile).toHaveBeenCalledWith(file, ["email"]),
    );
    await expect(emailOnlyBlob.text()).resolves.toBe(emailOnlyOutput);
    expect(createObjectURL).toHaveBeenCalledWith(emailOnlyBlob);
    expect(anchorClick).toHaveBeenCalledOnce();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Your redacted file has been downloaded.",
    );
    expect(screen.getAllByRole("link", { name: "Privacy Guardian" })).toHaveLength(2);
  });

  it("sends exactly Email and IPv4 selections and preserves other categories", async () => {
    const user = userEvent.setup();
    const categoryDebugLog = vi
      .spyOn(console, "debug")
      .mockImplementation(() => undefined);
    vi.mocked(scanPrivacyFile).mockResolvedValue(allCategoriesScanResult);
    const expectedOutput =
      "email=[EMAIL_REDACTED]\n" +
      "ip=[IP_REDACTED]\n" +
      "API_KEY=secret-value\n" +
      "password=hunter2\n" +
      "Authorization: Bearer bearer-value\n";
    const outputBlob = new Blob([expectedOutput], { type: "text/plain" });
    vi.mocked(downloadRedactedFile).mockResolvedValue({
      blob: outputBlob,
      filename: "diagnostic.redacted.log",
    });
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:privacy-download"),
      revokeObjectURL: vi.fn(),
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const file = new File([allCategoriesContent], "diagnostic.log", {
      type: "text/plain",
    });

    renderPage();
    await user.upload(screen.getByLabelText("Choose log file"), file);
    await user.click(screen.getByRole("button", { name: "Scan log" }));
    await screen.findByText("Redacted preview");

    const emailCheckbox = screen.getByRole("checkbox", { name: /Emails/ });
    const ipv4Checkbox = screen.getByRole("checkbox", { name: /IP addresses/ });
    const secretCheckbox = screen.getByRole("checkbox", {
      name: /Secrets \/ API keys/,
    });
    const passwordCheckbox = screen.getByRole("checkbox", { name: /Passwords/ });
    const authorizationCheckbox = screen.getByRole("checkbox", {
      name: /Authorization tokens/,
    });
    expect(emailCheckbox).not.toBeChecked();
    expect(ipv4Checkbox).not.toBeChecked();
    expect(secretCheckbox).not.toBeChecked();
    expect(passwordCheckbox).not.toBeChecked();
    expect(authorizationCheckbox).not.toBeChecked();

    await user.click(emailCheckbox);
    await user.click(ipv4Checkbox);
    const redactedPreview = screen.getByText("Redacted preview").parentElement;
    if (!redactedPreview) {
      throw new Error("The redacted preview is missing.");
    }
    expect(redactedPreview).toHaveTextContent(
      /email=\[EMAIL_REDACTED\]\s+ip=\[IP_REDACTED\]\s+API_KEY=secret-value\s+password=hunter2\s+Authorization: Bearer bearer-value/,
    );
    await user.click(screen.getByRole("button", { name: "Download Redacted File" }));

    await waitFor(() =>
      expect(downloadRedactedFile).toHaveBeenCalledWith(file, ["email", "ipv4"]),
    );
    expect(categoryDebugLog).toHaveBeenCalledWith(
      "Privacy Guardian selected category IDs:",
      ["email", "ipv4"],
    );
    await expect(outputBlob.text()).resolves.toBe(expectedOutput);
  });

  it("shows loading and API error states without displaying file contents", async () => {
    const user = userEvent.setup();
    let rejectScan: (reason: Error) => void = () => undefined;
    vi.mocked(scanPrivacyFile).mockReturnValue(
      new Promise<PrivacyScanResponse>((_resolve, reject) => {
        rejectScan = reject;
      }),
    );
    const file = new File(["API_KEY=private-value"], "diagnostic.log", {
      type: "text/plain",
    });

    renderPage();
    await user.upload(screen.getByLabelText("Choose log file"), file);
    await user.click(screen.getByRole("button", { name: "Scan log" }));
    expect(screen.getByRole("status")).toHaveTextContent("Scanning the selected log");

    rejectScan(new Error("Service unavailable."));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The privacy scan could not be completed.",
    );
    expect(screen.queryByText("private-value")).not.toBeInTheDocument();
    expect(screen.queryByText("Protected source preview")).not.toBeInTheDocument();
  });

  it("rejects unsupported files before making an API request", async () => {
    const user = userEvent.setup({ applyAccept: false });
    renderPage();
    await user.upload(
      screen.getByLabelText("Choose log file"),
      new File(["not executable"], "payload.exe"),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose a supported plain-text log file.",
    );
    expect(scanPrivacyFile).not.toHaveBeenCalled();
  });

  it("accepts dropped files and includes the mobile navigation link", () => {
    const file = new File(["log"], "dropped.log", { type: "text/plain" });
    renderPage();

    const dropTarget = screen.getByText(
      "Drop a log file here, or choose one from your device.",
    ).parentElement;
    if (!dropTarget) {
      throw new Error("The drop target is missing.");
    }
    fireEvent.drop(dropTarget, { dataTransfer: { files: [file] } });

    expect(screen.getByText("dropped.log")).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "Workspace navigation" }),
    ).toHaveTextContent("Privacy Guardian");
  });
});
