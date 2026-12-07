import { useMemo, useRef, useState } from "react";

import { ApiError } from "../../services/api/client";
import { downloadRedactedFile, scanPrivacyFile } from "../../services/api/privacy";
import {
  privacyCategories,
  type PrivacyCategory,
  type PrivacyFinding,
  type PrivacyScanResponse,
} from "../../types/privacy";

const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024;
const PREVIEW_LIMIT = 16_000;
const REDACTION_PLACEHOLDERS: Record<PrivacyCategory, string> = {
  email: "[EMAIL_REDACTED]",
  ipv4: "[IP_REDACTED]",
  secret: "[SECRET_REDACTED]",
  password: "[SECRET_REDACTED]",
  authorization: "[TOKEN_REDACTED]",
};
const REDACTION_PRIORITY: Record<PrivacyCategory, number> = {
  ipv4: 1,
  email: 2,
  secret: 3,
  password: 4,
  authorization: 5,
};
const ALLOWED_EXTENSIONS = new Set([
  ".log",
  ".txt",
  ".out",
  ".trace",
  ".json",
  ".jsonl",
  ".ndjson",
]);

interface PreviewSpan {
  start: number;
  end: number;
  categories: Set<PrivacyCategory>;
}

function isSupportedFile(file: File): boolean {
  const extension = file.name.toLowerCase().slice(file.name.lastIndexOf("."));
  return ALLOWED_EXTENSIONS.has(extension);
}

function safeErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return "The privacy scan could not be completed. Please try again.";
}

function redactPreview(
  text: string,
  findings: PrivacyFinding[],
  categories: Set<PrivacyCategory>,
): string {
  const findingsByLine = new Map<number, PrivacyFinding[]>();
  for (const finding of findings) {
    if (!categories.has(finding.category)) {
      continue;
    }
    const lineFindings = findingsByLine.get(finding.line_number) ?? [];
    lineFindings.push(finding);
    findingsByLine.set(finding.line_number, lineFindings);
  }

  const lines = text.split(/(?<=\n)/u);
  return lines
    .map((line, index) => {
      const characters = Array.from(line);
      const lineFindings = findingsByLine.get(index + 1);
      if (!lineFindings?.length) {
        return line;
      }

      const spans: PreviewSpan[] = [];
      for (const finding of lineFindings.sort(
        (left, right) =>
          left.start_column - right.start_column || left.end_column - right.end_column,
      )) {
        const previous = spans.at(-1);
        if (previous && finding.start_column < previous.end) {
          previous.end = Math.max(previous.end, finding.end_column);
          previous.categories.add(finding.category);
        } else {
          spans.push({
            start: finding.start_column,
            end: finding.end_column,
            categories: new Set([finding.category]),
          });
        }
      }

      const parts: string[] = [];
      let cursor = 0;
      for (const span of spans) {
        parts.push(characters.slice(cursor, span.start).join(""));
        const category = [...span.categories].reduce((highest, current) =>
          REDACTION_PRIORITY[current] > REDACTION_PRIORITY[highest] ? current : highest,
        );
        parts.push(REDACTION_PLACEHOLDERS[category]);
        cursor = span.end;
      }
      parts.push(characters.slice(cursor).join(""));
      return parts.join("");
    })
    .join("");
}

function formatBytes(bytes: number): string {
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(1)} KB`
    : `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function fallbackRedactedFilename(filename: string): string {
  const basename = filename.replace(/^.*[/\\]/u, "");
  const extensionIndex = basename.lastIndexOf(".");
  if (extensionIndex <= 0) {
    return `${basename || "diagnostic"}.redacted`;
  }
  return `${basename.slice(0, extensionIndex)}.redacted${basename.slice(extensionIndex)}`;
}

function PreviewCard({ title, content }: { title: string; content: string }) {
  const truncated = content.length > PREVIEW_LIMIT;
  return (
    <section className="min-w-0 rounded-xl border border-slate-800 bg-[#0b1017] p-4">
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-950/80 p-3 font-mono text-xs leading-5 text-slate-300">
        {truncated
          ? `${content.slice(0, PREVIEW_LIMIT)}\n[Preview truncated]`
          : content}
      </pre>
      {truncated && (
        <p className="mt-2 text-xs text-slate-500">
          Preview limited to {PREVIEW_LIMIT.toLocaleString()} characters. The downloaded
          file contains the full log.
        </p>
      )}
    </section>
  );
}

export function PrivacyGuardianPage() {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [scan, setScan] = useState<PrivacyScanResponse | null>(null);
  const [sourceText, setSourceText] = useState<string | null>(null);
  const [selectedCategories, setSelectedCategories] = useState<Set<PrivacyCategory>>(
    new Set(),
  );
  const [scanning, setScanning] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [downloadMessage, setDownloadMessage] = useState<string | null>(null);

  const scanPreview = useMemo(() => {
    if (!scan || sourceText === null) {
      return null;
    }
    return redactPreview(
      sourceText,
      scan.findings,
      new Set(privacyCategories.map(({ id }) => id)),
    );
  }, [scan, sourceText]);

  const redactedPreview = useMemo(() => {
    if (!scan || sourceText === null || selectedCategories.size === 0) {
      return null;
    }
    return redactPreview(sourceText, scan.findings, selectedCategories);
  }, [scan, selectedCategories, sourceText]);

  function chooseFile(nextFile: File | undefined) {
    if (!nextFile) {
      return;
    }
    setScan(null);
    setSourceText(null);
    setSelectedCategories(new Set());
    setError(null);
    setDownloadMessage(null);

    if (!isSupportedFile(nextFile)) {
      setFile(null);
      setError("Choose a supported plain-text log file.");
      return;
    }
    if (nextFile.size > MAX_FILE_SIZE_BYTES) {
      setFile(null);
      setError("The uploaded log exceeds the 10 MiB size limit.");
      return;
    }
    setFile(nextFile);
  }

  async function handleScan() {
    if (!file) {
      return;
    }
    setScanning(true);
    setScan(null);
    setSourceText(null);
    setError(null);
    setDownloadMessage(null);
    try {
      const [result, text] = await Promise.all([scanPrivacyFile(file), file.text()]);
      setScan(result);
      setSourceText(text);
      setSelectedCategories(new Set());
    } catch (scanError: unknown) {
      setError(safeErrorMessage(scanError));
    } finally {
      setScanning(false);
    }
  }

  function toggleCategory(category: PrivacyCategory, checked: boolean) {
    setSelectedCategories((current) => {
      const next = new Set(current);
      if (checked) {
        next.add(category);
      } else {
        next.delete(category);
      }
      return next;
    });
    setDownloadMessage(null);
  }

  async function handleDownload() {
    if (!file || selectedCategories.size === 0) {
      return;
    }
    setDownloading(true);
    setError(null);
    setDownloadMessage(null);
    try {
      console.debug("Privacy Guardian selected category IDs:", [...selectedCategories]);
      const result = await downloadRedactedFile(file, [...selectedCategories]);
      const objectUrl = URL.createObjectURL(result.blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = result.filename ?? fallbackRedactedFilename(file.name);
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
      setDownloadMessage("Your redacted file has been downloaded.");
    } catch (downloadError: unknown) {
      setError(safeErrorMessage(downloadError));
    } finally {
      setDownloading(false);
    }
  }

  const affectedCategories =
    scan?.category_counts.filter(({ count }) => count > 0).length ?? 0;

  return (
    <section aria-labelledby="privacy-guardian-title" className="space-y-8">
      <header>
        <p className="text-sm font-medium text-emerald-300">Privacy tools</p>
        <h1
          id="privacy-guardian-title"
          className="mt-2 text-3xl font-semibold tracking-tight text-white"
        >
          Privacy Guardian
        </h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-400">
          Find common sensitive patterns in diagnostic logs, review a protected preview,
          and download a sanitized copy without changing your source file.
        </p>
      </header>

      <section
        aria-labelledby="upload-log-title"
        className="rounded-2xl border border-emerald-900/50 bg-[#0c1713] p-5 sm:p-7"
      >
        <div>
          <h2 id="upload-log-title" className="text-lg font-semibold text-white">
            Upload a diagnostic log
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Plain-text log files up to 10 MiB. Files are scanned in memory and are not
            stored.
          </p>
        </div>
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (!scanning) {
              chooseFile(event.dataTransfer.files[0]);
            }
          }}
          className={`mt-5 rounded-xl border border-dashed p-6 text-center transition ${
            dragging
              ? "border-lime-300 bg-lime-300/10"
              : "border-emerald-800/70 bg-slate-950/40"
          }`}
        >
          <p className="text-sm text-slate-300">
            Drop a log file here, or choose one from your device.
          </p>
          <label className="mt-4 inline-flex cursor-pointer items-center rounded-lg border border-emerald-700 px-4 py-2 text-sm font-semibold text-emerald-200 hover:bg-emerald-900/40 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-emerald-300">
            Choose log file
            <input
              ref={fileInputRef}
              type="file"
              accept=".log,.txt,.out,.trace,.json,.jsonl,.ndjson,text/plain,application/json"
              className="sr-only"
              disabled={scanning}
              onChange={(event) => {
                chooseFile(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
          </label>
        </div>

        {file && (
          <div className="mt-4 flex flex-col gap-3 rounded-lg border border-slate-800 bg-slate-950/50 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-white">{file.name}</p>
              <p className="mt-1 text-xs text-slate-500">{formatBytes(file.size)}</p>
            </div>
            <button
              type="button"
              onClick={handleScan}
              disabled={scanning}
              className="rounded-lg bg-lime-300 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-lime-200 disabled:cursor-wait disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-lime-200"
            >
              {scanning ? "Scanning log…" : "Scan log"}
            </button>
          </div>
        )}
      </section>

      {error && (
        <div
          className="rounded-xl border border-rose-900/70 bg-rose-950/30 p-4 text-sm text-rose-200"
          role="alert"
        >
          {error}
        </div>
      )}

      {scanning && (
        <div
          className="rounded-xl border border-slate-800 bg-slate-900/50 p-5 text-sm text-slate-300"
          role="status"
          aria-live="polite"
        >
          Scanning the selected log…
        </div>
      )}

      {scan && (
        <>
          <section aria-labelledby="scan-summary-title" className="space-y-4">
            <div>
              <h2 id="scan-summary-title" className="text-lg font-semibold text-white">
                Scan summary
              </h2>
              <p className="mt-1 text-sm text-slate-400">
                Status: <span className="text-emerald-300">Scan complete</span>
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {[
                { label: "Sensitive matches", value: scan.match_count },
                { label: "Affected lines", value: scan.affected_line_count },
                { label: "Detection categories", value: affectedCategories },
                { label: "File size", value: formatBytes(scan.size_bytes) },
              ].map(({ label, value }) => (
                <article
                  key={label}
                  className="rounded-xl border border-slate-800 bg-slate-900/60 p-4"
                >
                  <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                    {label}
                  </p>
                  <p className="mt-2 text-2xl font-semibold text-white">{value}</p>
                </article>
              ))}
            </div>
          </section>

          <section aria-labelledby="detection-breakdown-title" className="space-y-4">
            <div>
              <h2
                id="detection-breakdown-title"
                className="text-lg font-semibold text-white"
              >
                Detection breakdown
              </h2>
              <p className="mt-1 text-sm text-slate-400">
                Select the categories to redact from your downloaded copy.
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {privacyCategories.map(({ id, label }) => {
                const count =
                  scan.category_counts.find((item) => item.category === id)?.count ?? 0;
                return (
                  <label
                    key={id}
                    className="flex items-start gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4"
                  >
                    <input
                      type="checkbox"
                      checked={selectedCategories.has(id)}
                      onChange={(event) => toggleCategory(id, event.target.checked)}
                      className="mt-0.5 size-4 accent-lime-300"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium text-slate-200">
                        {label}
                      </span>
                      <span className="mt-1 block text-xs text-slate-500">
                        {count} {count === 1 ? "match" : "matches"}
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>
          </section>

          {scan.findings.length > 0 ? (
            <section aria-labelledby="findings-title" className="space-y-3">
              <h2 id="findings-title" className="text-lg font-semibold text-white">
                Findings
              </h2>
              <ul className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-900/50">
                {scan.findings.map((finding, index) => {
                  const label =
                    privacyCategories.find(({ id }) => id === finding.category)
                      ?.label ?? finding.category;
                  return (
                    <li
                      key={`${finding.category}-${finding.line_number}-${finding.start_column}-${index}`}
                      className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm"
                    >
                      <span className="text-slate-200">{label}</span>
                      <span className="font-mono text-xs text-slate-400">
                        Line {finding.line_number} · {finding.confidence} confidence
                      </span>
                      <code className="rounded bg-slate-950 px-2 py-1 text-xs text-emerald-200">
                        {finding.redacted_preview}
                      </code>
                    </li>
                  );
                })}
              </ul>
              <p className="text-xs text-slate-500">
                Findings show redaction markers only; detected values are not returned
                by the scanner.
              </p>
            </section>
          ) : (
            <section className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
              <h2 className="font-semibold text-white">No supported patterns found</h2>
              <p className="mt-2 text-sm text-slate-400">
                This scan did not identify values matching the current detection
                patterns. Review logs manually before sharing.
              </p>
            </section>
          )}

          {scanPreview !== null && (
            <section aria-labelledby="preview-title" className="space-y-4">
              <div>
                <h2 id="preview-title" className="text-lg font-semibold text-white">
                  Before-and-after preview
                </h2>
                <p className="mt-1 text-sm text-slate-400">
                  Detected values are masked in the source preview. The sanitized
                  preview reflects your selected categories.
                </p>
              </div>
              <div className="grid gap-4 xl:grid-cols-2">
                <PreviewCard title="Protected source preview" content={scanPreview} />
                {redactedPreview !== null ? (
                  <PreviewCard title="Redacted preview" content={redactedPreview} />
                ) : (
                  <section className="min-w-0 rounded-xl border border-slate-800 bg-[#0b1017] p-4">
                    <h3 className="text-sm font-semibold text-slate-200">
                      Redacted preview
                    </h3>
                    <p className="mt-3 text-sm text-slate-400">
                      No categories selected. Nothing will be redacted. Select at least
                      one category to preview the sanitized copy.
                    </p>
                  </section>
                )}
              </div>
            </section>
          )}

          {selectedCategories.size === 0 && (
            <p className="text-sm text-amber-200" role="status">
              No categories selected. Nothing will be redacted. Select one or more
              categories to enable download.
            </p>
          )}

          <section className="rounded-2xl border border-emerald-900/50 bg-[#0c1713] p-5 sm:p-6">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="font-semibold text-white">Download sanitized copy</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Your original upload stays unchanged. Redaction is a best-effort,
                  pattern-based process and may not detect every sensitive value.
                </p>
              </div>
              <button
                type="button"
                onClick={handleDownload}
                disabled={downloading || selectedCategories.size === 0}
                className="shrink-0 rounded-lg bg-lime-300 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-lime-200 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-lime-200"
              >
                {downloading ? "Preparing file…" : "Download Redacted File"}
              </button>
            </div>
            {downloadMessage && (
              <p className="mt-3 text-sm text-emerald-300" role="status">
                {downloadMessage}
              </p>
            )}
          </section>
        </>
      )}
    </section>
  );
}
