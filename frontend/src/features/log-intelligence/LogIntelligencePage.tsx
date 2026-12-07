import { useEffect, useRef, useState } from "react";

import { ApiError } from "../../services/api/client";
import {
  analyzeExperimentLogs,
  analyzeLogFile,
  listExperiments,
} from "../../services/api/experiments";
import type { Experiment } from "../../types/api";
import type {
  LogIntelligenceFinding,
  LogIntelligenceResponse,
} from "../../types/logIntelligence";
import { representationDisplayLabel } from "../experiments/format";
import { ClusterInterpretationsSection } from "./ClusterInterpretationsSection";
import { MethodologyDashboard } from "./MethodologyDashboard";

type SourceMode = "upload" | "experiment";

const maxFileSizeBytes = 10 * 1024 * 1024;
const allowedExtensions = new Set([
  ".log",
  ".txt",
  ".out",
  ".trace",
  ".json",
  ".jsonl",
  ".ndjson",
]);

function messageFrom(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return "The log analysis could not be completed. Please try again.";
}

function isSupportedFile(file: File): boolean {
  const extension = file.name.toLowerCase().slice(file.name.lastIndexOf("."));
  return allowedExtensions.has(extension);
}

function formatBytes(bytes: number): string {
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(1)} KB`
    : `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function reportFilename(result: LogIntelligenceResponse): string {
  if (result.source_filename) {
    const basename = result.source_filename.replace(/^.*[/\\]/u, "");
    const extensionIndex = basename.lastIndexOf(".");
    const stem = extensionIndex > 0 ? basename.slice(0, extensionIndex) : basename;
    return `${stem || "diagnostic"}.intelligence-report.json`;
  }
  return `experiment-${result.experiment_id ?? "analysis"}.intelligence-report.json`;
}

function downloadReport(result: LogIntelligenceResponse): void {
  const report = new Blob([JSON.stringify(result, null, 2)], {
    type: "application/json",
  });
  const objectUrl = URL.createObjectURL(report);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = reportFilename(result);
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}

function SeverityBadge({ severity }: { severity: LogIntelligenceFinding["severity"] }) {
  const palette: Record<LogIntelligenceFinding["severity"], string> = {
    error: "border-rose-400/30 bg-rose-400/10 text-rose-300",
    warning: "border-amber-400/30 bg-amber-400/10 text-amber-300",
    info: "border-sky-400/30 bg-sky-400/10 text-sky-300",
    debug: "border-slate-500/30 bg-slate-500/10 text-slate-300",
    unknown: "border-slate-600 bg-slate-800 text-slate-300",
  };
  return (
    <span
      className={`rounded-full border px-2.5 py-1 text-xs font-medium capitalize ${palette[severity]}`}
    >
      {severity}
    </span>
  );
}

function FindingCard({ finding }: { finding: LogIntelligenceFinding }) {
  return (
    <article className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-white">{finding.title}</h3>
          <p className="mt-1 text-sm text-slate-400">
            {finding.occurrences.toLocaleString()} observed occurrence
            {finding.occurrences === 1 ? "" : "s"} · Evidence: {finding.evidence_level}
          </p>
        </div>
        <SeverityBadge severity={finding.severity} />
      </div>

      <p className="mt-4 text-sm leading-6 text-slate-300">{finding.explanation}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        {finding.relevant_line_numbers.slice(0, 8).map((lineNumber) => (
          <span
            key={lineNumber}
            className="rounded-md bg-slate-800 px-2 py-1 font-mono text-xs text-slate-300"
          >
            Line {lineNumber}
          </span>
        ))}
        {finding.related_cluster_ids.map((clusterId) => (
          <span
            key={clusterId}
            className="rounded-md bg-emerald-400/10 px-2 py-1 text-xs text-emerald-200"
          >
            Cluster {clusterId}
          </span>
        ))}
      </div>

      <details className="mt-5 border-t border-slate-800 pt-4">
        <summary className="cursor-pointer text-sm font-medium text-emerald-300">
          Investigation details and evidence
        </summary>
        <div className="mt-4 grid gap-5 lg:grid-cols-2">
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Observed facts
            </h4>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-300">
              {finding.observed_facts.map((fact) => (
                <li key={fact}>{fact}</li>
              ))}
            </ul>
            {finding.possible_causes.length > 0 && (
              <>
                <h4 className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-400">
                  Possible causes — not confirmed
                </h4>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-300">
                  {finding.possible_causes.map((cause) => (
                    <li key={cause}>{cause}</li>
                  ))}
                </ul>
              </>
            )}
            <h4 className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-400">
              Recommended investigation
            </h4>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-slate-300">
              {finding.recommended_steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </div>
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Sanitized representative messages
            </h4>
            <div className="mt-2 space-y-2">
              {finding.representative_messages.map((message) => (
                <div
                  key={`${message.line_number}-${message.message}`}
                  className="rounded-lg bg-slate-950 p-3"
                >
                  <p className="mb-1 text-xs text-slate-500">
                    Line {message.line_number} · {message.severity}
                    {message.timestamp ? ` · ${message.timestamp}` : ""}
                  </p>
                  <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-5 text-slate-300">
                    {message.message}
                  </pre>
                </div>
              ))}
              {finding.representative_messages.length === 0 && (
                <p className="text-sm text-slate-500">
                  No representative text is available.
                </p>
              )}
            </div>
            {finding.related_patterns.length > 0 && (
              <p className="mt-3 text-xs text-slate-400">
                Related patterns:{" "}
                {finding.related_patterns.map(({ title }) => title).join(", ")}
              </p>
            )}
            <p className="mt-3 text-xs leading-5 text-slate-500">
              {finding.evidence_note}
            </p>
          </div>
        </div>
      </details>
    </article>
  );
}

export function LogIntelligencePage() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [sourceMode, setSourceMode] = useState<SourceMode>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [recordLimit, setRecordLimit] = useState(10_000);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [experimentId, setExperimentId] = useState("");
  const [experimentLoading, setExperimentLoading] = useState(false);
  const [experimentError, setExperimentError] = useState<string | null>(null);
  const [result, setResult] = useState<LogIntelligenceResponse | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (sourceMode !== "experiment") {
      return;
    }
    let active = true;
    listExperiments({ status: "completed", limit: 50, offset: 0 })
      .then((response) => {
        if (active) {
          setExperiments(response.items);
          setExperimentId((current) =>
            response.items.some((item) => item.id === current)
              ? current
              : (response.items[0]?.id ?? ""),
          );
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setExperimentError(messageFrom(requestError));
        }
      })
      .finally(() => {
        if (active) {
          setExperimentLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [sourceMode]);

  const acceptFile = (selected: File | undefined) => {
    setError(null);
    setResult(null);
    if (!selected) {
      setFile(null);
      return;
    }
    if (!isSupportedFile(selected)) {
      setFile(null);
      setError("Choose a supported plain-text log file.");
      return;
    }
    if (selected.size > maxFileSizeBytes) {
      setFile(null);
      setError("The selected file exceeds the 10 MiB size limit.");
      return;
    }
    setFile(selected);
  };

  const analyze = async () => {
    setAnalyzing(true);
    setError(null);
    setResult(null);
    try {
      let analysis: LogIntelligenceResponse;
      if (sourceMode === "upload" && file) {
        analysis = await analyzeLogFile(file, recordLimit);
      } else if (sourceMode === "experiment" && experimentId) {
        analysis = await analyzeExperimentLogs(experimentId);
      } else {
        setError(
          sourceMode === "upload"
            ? "Choose a log file before analysis."
            : "Select a completed experiment before analysis.",
        );
        return;
      }
      if (analysis.analysis_status === "unavailable") {
        setError(
          "Saved experiment artifacts are unavailable; no log analysis was performed.",
        );
        return;
      }
      setResult(analysis);
    } catch (requestError: unknown) {
      setError(messageFrom(requestError));
    } finally {
      setAnalyzing(false);
    }
  };

  const canAnalyze =
    !analyzing && (sourceMode === "upload" ? file !== null : experimentId.length > 0);

  return (
    <section aria-labelledby="log-intelligence-title" className="space-y-7">
      <header>
        <p className="text-sm font-medium text-emerald-300">Understand your logs</p>
        <h2
          id="log-intelligence-title"
          className="mt-2 text-3xl font-semibold tracking-tight text-white"
        >
          Log Intelligence
        </h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-400">
          Find recurring errors and warnings, see the supporting evidence, and review
          cautious troubleshooting guidance. Analysis uses transparent rules and never
          reruns clustering automatically.
        </p>
      </header>

      <MethodologyDashboard />

      <section className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
        <h3 className="text-base font-semibold text-white">
          Choose an analysis source
        </h3>
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            aria-pressed={sourceMode === "upload"}
            onClick={() => {
              setSourceMode("upload");
              setExperimentLoading(false);
              setError(null);
              setResult(null);
            }}
            className={`rounded-lg border px-4 py-2 text-sm font-medium ${
              sourceMode === "upload"
                ? "border-emerald-300 bg-emerald-400/10 text-emerald-200"
                : "border-slate-700 text-slate-300"
            }`}
          >
            Upload a log
          </button>
          <button
            type="button"
            aria-pressed={sourceMode === "experiment"}
            onClick={() => {
              setSourceMode("experiment");
              setExperimentLoading(true);
              setExperimentError(null);
              setError(null);
              setResult(null);
            }}
            className={`rounded-lg border px-4 py-2 text-sm font-medium ${
              sourceMode === "experiment"
                ? "border-emerald-300 bg-emerald-400/10 text-emerald-200"
                : "border-slate-700 text-slate-300"
            }`}
          >
            Existing experiment
          </button>
        </div>

        {sourceMode === "upload" ? (
          <div
            className="mt-5 rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-5"
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              acceptFile(event.dataTransfer.files[0]);
            }}
          >
            <input
              ref={inputRef}
              className="sr-only"
              type="file"
              accept=".log,.txt,.out,.trace,.json,.jsonl,.ndjson"
              aria-label="Choose diagnostic log"
              onChange={(event) => acceptFile(event.target.files?.[0])}
            />
            <p className="text-sm text-slate-300">
              Drop a log file here or choose a supported text file.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Up to 10 MiB. Uploaded content is analyzed in memory and is not retained.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:border-emerald-300/60"
              >
                Choose log file
              </button>
              {file && (
                <p className="text-sm text-slate-300">
                  <span className="font-medium text-white">{file.name}</span>
                  <span className="ml-2 text-slate-500">{formatBytes(file.size)}</span>
                </p>
              )}
            </div>
            <label className="mt-5 block max-w-xs space-y-1.5 text-xs font-medium text-slate-400">
              Maximum records to analyze
              <select
                aria-label="Maximum records to analyze"
                value={recordLimit}
                onChange={(event) => setRecordLimit(Number(event.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
              >
                <option value={1_000}>1,000 records</option>
                <option value={5_000}>5,000 records</option>
                <option value={10_000}>10,000 records</option>
              </select>
            </label>
          </div>
        ) : (
          <div className="mt-5 max-w-2xl space-y-2">
            <label
              htmlFor="intelligence-experiment"
              className="text-xs font-medium text-slate-400"
            >
              Completed experiment
            </label>
            {experimentLoading ? (
              <p role="status" className="text-sm text-slate-400">
                Loading completed experiments…
              </p>
            ) : (
              <select
                id="intelligence-experiment"
                aria-label="Completed experiment"
                value={experimentId}
                onChange={(event) => {
                  setExperimentId(event.target.value);
                  setResult(null);
                  setError(null);
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
              >
                <option value="">Select an experiment</option>
                {experiments.map((experiment) => (
                  <option key={experiment.id} value={experiment.id}>
                    {experiment.id} · {experiment.algorithm} ·{" "}
                    {representationDisplayLabel(experiment.representation)}
                  </option>
                ))}
              </select>
            )}
            {experiments.length === 0 && !experimentLoading && !experimentError && (
              <p className="text-sm text-slate-500">
                No completed experiments are available.
              </p>
            )}
            {experimentError && (
              <p role="alert" className="text-sm text-rose-300">
                {experimentError}
              </p>
            )}
            <p className="text-xs leading-5 text-slate-500">
              Only persisted representative records are analyzed. Counts describe those
              representatives, not all records assigned to a cluster.
            </p>
          </div>
        )}

        <button
          type="button"
          onClick={() => void analyze()}
          disabled={!canAnalyze}
          className="mt-5 rounded-lg bg-emerald-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-300 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {analyzing ? "Analyzing logs…" : "Analyze logs"}
        </button>
        {analyzing && (
          <p role="status" className="ml-3 inline text-sm text-slate-400">
            Analysis is in progress.
          </p>
        )}
      </section>

      {sourceMode === "experiment" &&
        (experimentId ? (
          <ClusterInterpretationsSection
            key={experimentId}
            experimentId={experimentId}
          />
        ) : (
          <section
            aria-labelledby="cluster-intelligence-empty-title"
            className="rounded-xl border border-slate-800 bg-slate-900/40 p-5"
          >
            <h3
              id="cluster-intelligence-empty-title"
              className="text-xl font-semibold text-white"
            >
              Cluster Intelligence
            </h3>
            <p className="mt-1 text-sm leading-6 text-slate-400">
              Select a completed experiment to inspect its saved clusters,
              representative messages, and explainability evidence. This view does not
              rerun clustering.
            </p>
          </section>
        ))}

      {error && (
        <p
          role="alert"
          className="rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-sm text-rose-200"
        >
          {error}
        </p>
      )}

      {result && (
        <div className="space-y-6">
          <section
            aria-label="Analysis summary"
            className="rounded-xl border border-slate-800 bg-slate-900/40 p-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h3 className="text-base font-semibold text-white">Analysis summary</h3>
                <p className="mt-1 text-sm text-slate-400">
                  {result.source_filename ?? `Experiment ${result.experiment_id}`}
                </p>
              </div>
              <button
                type="button"
                onClick={() => downloadReport(result)}
                className="rounded-lg border border-emerald-300/40 px-3 py-2 text-sm font-medium text-emerald-200 hover:bg-emerald-400/10"
              >
                Download diagnostic report
              </button>
            </div>
            <dl className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
              {[
                ["Records analyzed", result.records_analyzed],
                ["Errors", result.error_count],
                ["Warnings", result.warning_count],
                ["Recurring patterns", result.recurring_pattern_count],
                ["Notable findings", result.notable_finding_count],
              ].map(([label, value]) => (
                <div key={label} className="rounded-lg bg-slate-950 p-4">
                  <dt className="text-xs text-slate-500">{label}</dt>
                  <dd className="mt-2 text-2xl font-semibold text-white">
                    {Number(value).toLocaleString()}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="mt-4 space-y-1 text-sm text-slate-400">
              <p>
                {result.records_available.toLocaleString()} source records available.
                {result.records_truncated
                  ? " The source was bounded or representative-only."
                  : ""}
              </p>
              {result.format_note && <p>{result.format_note}</p>}
              <p>{result.scope_note}</p>
              <p>{result.advisory_note}</p>
            </div>
          </section>

          {result.time_buckets.length > 0 && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
              <h3 className="text-base font-semibold text-white">
                Time-based concentrations
              </h3>
              <div className="mt-3 flex flex-wrap gap-2">
                {result.time_buckets.map((bucket) => (
                  <span
                    key={bucket.bucket}
                    className="rounded-lg bg-slate-950 px-3 py-2 text-xs text-slate-300"
                  >
                    {bucket.bucket}: {bucket.error_occurrences} errors /{" "}
                    {bucket.warning_occurrences} warnings
                  </span>
                ))}
              </div>
            </section>
          )}

          <section aria-labelledby="findings-title" className="space-y-3">
            <div>
              <h3 id="findings-title" className="text-xl font-semibold text-white">
                Findings
              </h3>
              <p className="mt-1 text-sm text-slate-400">
                Evidence and possible explanations are kept separate; no root cause is
                assumed.
              </p>
            </div>
            {result.findings.length > 0 ? (
              result.findings.map((finding) => (
                <FindingCard key={finding.finding_id} finding={finding} />
              ))
            ) : (
              <p className="rounded-xl border border-slate-800 bg-slate-900/40 p-5 text-sm text-slate-400">
                No notable error, warning, or recurring message patterns were found in
                the analyzed records.
              </p>
            )}
            {result.findings_truncated && (
              <p className="text-sm text-slate-500">
                Findings are capped at 100; the summary count includes additional
                findings.
              </p>
            )}
          </section>
        </div>
      )}
      <p className="text-xs leading-5 text-slate-500">
        Log Intelligence is advisory. It uses local transparent rules, may miss
        patterns, and does not execute recommendations. Known sensitive patterns are
        masked before results and reports are returned; review them before sharing.
      </p>
    </section>
  );
}
