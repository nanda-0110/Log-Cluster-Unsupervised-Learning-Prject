import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../../components/ui/PageState";
import { StatusBadge } from "../../components/ui/StatusBadge";
import {
  getExperimentMetrics,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import type {
  Algorithm,
  Experiment,
  ExperimentListResponse,
  ExperimentMetrics,
  ExperimentStatus,
  Representation,
} from "../../types/api";
import {
  algorithmLabels,
  formatDuration,
  formatNumber,
  formatTimestamp,
  isAlgorithm,
  isExperimentStatus,
  representationDisplayLabel,
} from "./format";

const pageSize = 20;

interface ComparisonResult {
  experiments: [Experiment, Experiment];
  metrics: [ExperimentMetrics, ExperimentMetrics];
}

function messageFrom(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The experiment list could not be loaded.";
}

export function ExperimentsPage() {
  const [results, setResults] = useState<ExperimentListResponse | null>(null);
  const [representations, setRepresentations] = useState<Representation[]>([]);
  const [representationError, setRepresentationError] = useState<string | null>(null);
  const [representationRequestNumber, setRepresentationRequestNumber] = useState(0);
  const [algorithm, setAlgorithm] = useState<Algorithm | "">("");
  const [status, setStatus] = useState<ExperimentStatus | "">("");
  const [representation, setRepresentation] = useState("");
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [requestNumber, setRequestNumber] = useState(0);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [comparison, setComparison] = useState<ComparisonResult | null>(null);
  const [comparisonError, setComparisonError] = useState<string | null>(null);
  const [comparisonLoading, setComparisonLoading] = useState(false);

  const selectedExperiments =
    results?.items.filter((item) => selectedIds.includes(item.id)) ?? [];
  const [firstSelected, secondSelected] = selectedExperiments;
  const comparable =
    firstSelected !== undefined &&
    secondSelected !== undefined &&
    firstSelected.status === "completed" &&
    secondSelected.status === "completed" &&
    firstSelected.representation === secondSelected.representation &&
    firstSelected.component_count === secondSelected.component_count &&
    firstSelected.sample_size === secondSelected.sample_size &&
    firstSelected.sample_seed === secondSelected.sample_seed &&
    firstSelected.evaluation_seed === secondSelected.evaluation_seed;

  useEffect(() => {
    let active = true;
    listRepresentations()
      .then((items) => {
        if (active) {
          setRepresentations(items);
          setRepresentationError(null);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setRepresentationError(messageFrom(requestError));
        }
      });
    return () => {
      active = false;
    };
  }, [representationRequestNumber]);

  useEffect(() => {
    let active = true;
    listExperiments({
      algorithm: algorithm || undefined,
      representation: representation || undefined,
      status: status || undefined,
      limit: pageSize,
      offset,
    })
      .then((response) => {
        if (active) {
          setResults(response);
          setError(null);
          setLoading(false);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(messageFrom(requestError));
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [algorithm, offset, representation, requestNumber, status]);

  const changeFilter = (update: () => void) => {
    update();
    setOffset(0);
    setLoading(true);
    setSelectedIds([]);
    setComparison(null);
    setComparisonError(null);
  };

  const toggleComparisonSelection = (experimentId: string) => {
    setSelectedIds((current) =>
      current.includes(experimentId)
        ? current.filter((id) => id !== experimentId)
        : current.length < 2
          ? [...current, experimentId]
          : current,
    );
    setComparison(null);
    setComparisonError(null);
  };

  const compareSelected = async () => {
    if (!comparable || selectedExperiments.length !== 2) {
      return;
    }
    const [first, second] = selectedExperiments;
    if (!first || !second) {
      return;
    }
    setComparisonLoading(true);
    setComparisonError(null);
    try {
      const [firstMetrics, secondMetrics] = await Promise.all([
        getExperimentMetrics(first.id),
        getExperimentMetrics(second.id),
      ]);
      setComparison({
        experiments: [first, second],
        metrics: [firstMetrics, secondMetrics],
      });
    } catch (requestError: unknown) {
      setComparisonError(messageFrom(requestError));
    } finally {
      setComparisonLoading(false);
    }
  };

  const retry = () => {
    setError(null);
    setLoading(true);
    setRequestNumber((current) => current + 1);
  };

  return (
    <section aria-labelledby="experiments-title" className="space-y-7">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-300">Analysis</p>
          <h2
            id="experiments-title"
            className="mt-2 text-3xl font-semibold tracking-tight text-white"
          >
            Experiments
          </h2>
          <p className="mt-2 text-sm leading-6 text-slate-400">
            Browse and filter persisted clustering experiments.
          </p>
        </div>
        <Link
          to="/dashboard/experiments/new"
          className="inline-flex w-fit items-center rounded-lg bg-emerald-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-300"
        >
          Create experiment
        </Link>
      </div>

      <div className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900/40 p-4 sm:grid-cols-2 xl:grid-cols-4">
        <label className="space-y-1.5 text-xs font-medium text-slate-400">
          Algorithm
          <select
            aria-label="Filter by algorithm"
            value={algorithm}
            onChange={(event) => {
              const value = event.target.value;
              if (value === "" || isAlgorithm(value)) {
                changeFilter(() => setAlgorithm(value));
              }
            }}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 focus:border-emerald-400 focus:outline-none"
          >
            <option value="">All algorithms</option>
            {Object.entries(algorithmLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1.5 text-xs font-medium text-slate-400">
          Status
          <select
            aria-label="Filter by status"
            value={status}
            onChange={(event) => {
              const value = event.target.value;
              if (value === "" || isExperimentStatus(value)) {
                changeFilter(() => setStatus(value));
              }
            }}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 focus:border-emerald-400 focus:outline-none"
          >
            <option value="">All statuses</option>
            <option value="queued">Queued</option>
            <option value="running">Running</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
          </select>
        </label>
        <label className="space-y-1.5 text-xs font-medium text-slate-400">
          Representation
          <select
            aria-label="Filter by representation"
            value={representation}
            onChange={(event) =>
              changeFilter(() => setRepresentation(event.target.value))
            }
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 focus:border-emerald-400 focus:outline-none"
          >
            <option value="">All representations</option>
            {representations.map((item) => (
              <option key={item.representation_id} value={item.representation_id}>
                {representationDisplayLabel(item.representation_id)}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-end">
          <button
            type="button"
            onClick={() =>
              changeFilter(() => {
                setAlgorithm("");
                setStatus("");
                setRepresentation("");
              })
            }
            className="w-full rounded-lg border border-slate-700 px-3 py-2.5 text-sm font-medium text-slate-300 hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-300"
          >
            Clear filters
          </button>
        </div>
      </div>

      {representationError && (
        <div
          className="flex flex-wrap items-center gap-3 text-sm text-amber-200"
          role="status"
        >
          <span>Representation filters are unavailable: {representationError}</span>
          <button
            type="button"
            onClick={() => setRepresentationRequestNumber((current) => current + 1)}
            className="rounded-md border border-amber-800 px-2.5 py-1.5 font-medium hover:bg-amber-950/50"
          >
            Retry
          </button>
        </div>
      )}
      {loading ? (
        <LoadingState title="Loading experiments…" />
      ) : error ? (
        <ErrorState
          title="Experiments could not be loaded"
          description={error}
          onRetry={retry}
        />
      ) : results && results.items.length === 0 ? (
        <EmptyState
          title="No experiments match these filters"
          description="Adjust the filters or create a new clustering experiment."
        />
      ) : results ? (
        <>
          <section
            aria-label="Experiment comparison"
            className="border border-white/[0.08] bg-[#0b1017] p-4 sm:p-5"
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Compare completed experiments
                </h3>
                <p className="mt-1 text-xs leading-5 text-slate-500">
                  Select two runs with the same representation, sample size, and seeds
                  for a side-by-side metric view.
                </p>
              </div>
              <button
                type="button"
                disabled={!comparable || comparisonLoading}
                onClick={compareSelected}
                className="w-fit border border-cyan-200/20 px-3 py-2 text-xs font-semibold text-cyan-100 hover:bg-cyan-200/[0.06] disabled:cursor-not-allowed disabled:opacity-40"
              >
                {comparisonLoading ? "Loading metrics…" : "Compare selected"}
              </button>
            </div>
            {selectedIds.length > 0 && !comparable && (
              <p className="mt-3 text-xs text-amber-200" role="status">
                Choose two completed experiments with matching input and sampling
                settings.
              </p>
            )}
            {comparisonError && (
              <p className="mt-3 text-sm text-rose-200" role="alert">
                Comparison unavailable: {comparisonError}
              </p>
            )}
            {comparison && <ComparisonTable comparison={comparison} />}
          </section>
          <div className="overflow-x-auto rounded-xl border border-slate-800">
            <table className="w-full min-w-[980px] divide-y divide-slate-800 text-left text-sm">
              <thead className="bg-slate-900/80 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3">
                    Compare
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Experiment ID
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Algorithm
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Representation
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Status
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Created
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Duration
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-900/30">
                {results.items.map((experiment) => (
                  <tr key={experiment.id} className="text-slate-300">
                    <td className="px-4 py-4">
                      <input
                        type="checkbox"
                        aria-label={`Select ${experiment.id} for comparison`}
                        checked={selectedIds.includes(experiment.id)}
                        disabled={
                          experiment.status !== "completed" ||
                          (selectedIds.length === 2 &&
                            !selectedIds.includes(experiment.id))
                        }
                        onChange={() => toggleComparisonSelection(experiment.id)}
                        className="size-4 accent-cyan-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-200"
                      />
                    </td>
                    <td className="px-5 py-4">
                      <Link
                        to={`/dashboard/experiments/${experiment.id}`}
                        className="font-medium text-white hover:text-emerald-300"
                      >
                        {experiment.id}
                      </Link>
                    </td>
                    <td className="px-5 py-4">
                      {algorithmLabels[experiment.algorithm]}
                    </td>
                    <td className="px-5 py-4">
                      {representationDisplayLabel(experiment.representation)}
                    </td>
                    <td className="px-5 py-4">
                      <StatusBadge status={experiment.status} />
                    </td>
                    <td className="px-5 py-4 text-slate-400">
                      {formatTimestamp(experiment.created_at)}
                    </td>
                    <td className="px-5 py-4 text-slate-400">
                      {formatDuration(experiment.duration_seconds)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-slate-400" aria-live="polite">
              {results.total === 0
                ? "No experiments"
                : `Showing ${results.offset + 1}–${Math.min(
                    results.offset + results.items.length,
                    results.total,
                  )} of ${results.total}`}
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => {
                  setLoading(true);
                  setOffset(Math.max(0, offset - pageSize));
                  setSelectedIds([]);
                  setComparison(null);
                  setComparisonError(null);
                }}
                className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + pageSize >= results.total}
                onClick={() => {
                  setLoading(true);
                  setOffset(offset + pageSize);
                  setSelectedIds([]);
                  setComparison(null);
                  setComparisonError(null);
                }}
                className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
}

function ComparisonTable({ comparison }: { comparison: ComparisonResult }) {
  const first = {
    experiment: comparison.experiments[0],
    metrics: comparison.metrics[0],
  };
  const second = {
    experiment: comparison.experiments[1],
    metrics: comparison.metrics[1],
  };
  const metrics = [
    {
      label: "Silhouette score",
      first: first.metrics.silhouette_score,
      second: second.metrics.silhouette_score,
    },
    {
      label: "Davies–Bouldin index",
      first: first.metrics.davies_bouldin_index,
      second: second.metrics.davies_bouldin_index,
    },
    {
      label: "Calinski–Harabasz score",
      first: first.metrics.calinski_harabasz_score,
      second: second.metrics.calinski_harabasz_score,
    },
    {
      label: "Cluster count",
      first: first.metrics.cluster_count,
      second: second.metrics.cluster_count,
    },
    {
      label: "Noise ratio",
      first: first.metrics.noise_ratio * 100,
      second: second.metrics.noise_ratio * 100,
      percentage: true,
    },
    {
      label: "Noise records",
      first: first.metrics.noise_count,
      second: second.metrics.noise_count,
    },
  ];

  return (
    <div className="mt-5 overflow-x-auto border-t border-white/[0.08] pt-4">
      <table className="w-full min-w-[620px] text-left text-xs">
        <thead>
          <tr className="text-slate-500">
            <th scope="col" className="py-2 pr-4 font-medium">
              Metric
            </th>
            {[first.experiment, second.experiment].map((experiment) => (
              <th key={experiment.id} scope="col" className="px-3 py-2 font-medium">
                <span className="block text-slate-300">
                  {algorithmLabels[experiment.algorithm]}
                </span>
                <span className="mt-1 block max-w-48 truncate font-mono text-[10px]">
                  {experiment.id}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/[0.06]">
          {metrics.map((metric) => (
            <tr key={metric.label}>
              <th scope="row" className="py-2.5 pr-4 font-medium text-slate-400">
                {metric.label}
              </th>
              <td className="px-3 py-2.5 text-slate-100">
                {formatComparisonValue(metric.first, metric.percentage)}
              </td>
              <td className="px-3 py-2.5 text-slate-100">
                {formatComparisonValue(metric.second, metric.percentage)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function formatComparisonValue(value: number | null, percentage = false): string {
  if (value === null) {
    return "—";
  }
  return percentage ? `${value.toFixed(2)}%` : formatNumber(value);
}
