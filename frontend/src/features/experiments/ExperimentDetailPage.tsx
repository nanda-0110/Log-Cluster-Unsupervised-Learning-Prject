import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../../components/ui/PageState";
import { MetricCard } from "../../components/ui/MetricCard";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { ClusterDistributionChart } from "../../components/charts/ClusterDistributionChart";
import { ClusterVisualizationChart } from "../../components/charts/ClusterVisualizationChart";
import { NoiseBreakdownChart } from "../../components/charts/NoiseBreakdownChart";
import {
  getExperiment,
  getExperimentClusters,
  getExperimentExplanations,
  getExperimentMetrics,
  getExperimentStatus,
  getExperimentVisualization,
  getRepresentation,
} from "../../services/api/experiments";
import type {
  ClusterPageResponse,
  Experiment,
  ExperimentMetrics,
  ExplanationPageResponse,
  Representation,
  ClusterVisualizationResponse,
} from "../../types/api";
import {
  algorithmLabels,
  formatDuration,
  formatNumber,
  formatTimestamp,
  representationDisplayLabel,
} from "./format";

const resultPageSize = 20;

interface ExperimentEntry {
  id: string;
  value: Experiment;
}

interface ResultEntry<T> {
  id: string;
  value: T;
}

function messageFrom(error: unknown): string {
  return error instanceof Error ? error.message : "The experiment could not be loaded.";
}

function jsonText(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

function configurationForDisplay(
  configuration: Record<string, unknown>,
): Record<string, unknown> {
  const reduction = configuration.dimensionality_reduction;
  if (typeof reduction !== "object" || reduction === null || Array.isArray(reduction)) {
    return configuration;
  }
  const displayedReduction = Object.fromEntries(
    Object.entries(reduction).filter(([key]) => key !== "method"),
  );
  return { ...configuration, dimensionality_reduction: displayedReduction };
}

function noiseSummaryWithoutRecords(
  summary: Record<string, unknown>,
): Record<string, unknown> {
  const safeSummary = { ...summary };
  delete safeSummary.representative_records;
  return safeSummary;
}

function explanationWithoutMessages(
  explanation: Record<string, unknown>,
): Record<string, unknown> {
  const safeExplanation = { ...explanation };
  delete safeExplanation.representative_normalized_messages;
  return safeExplanation;
}

export function ExperimentDetailPage() {
  const { experimentId = "" } = useParams();
  const [experimentEntry, setExperimentEntry] = useState<ExperimentEntry | null>(null);
  const [experimentError, setExperimentError] = useState<string | null>(null);
  const [metricsEntry, setMetricsEntry] =
    useState<ResultEntry<ExperimentMetrics> | null>(null);
  const [clustersEntry, setClustersEntry] =
    useState<ResultEntry<ClusterPageResponse> | null>(null);
  const [explanationsEntry, setExplanationsEntry] =
    useState<ResultEntry<ExplanationPageResponse> | null>(null);
  const [resultError, setResultError] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [clusterOffset, setClusterOffset] = useState(0);
  const [explanationOffset, setExplanationOffset] = useState(0);
  const [resultRequestNumber, setResultRequestNumber] = useState(0);
  const [experimentRequestNumber, setExperimentRequestNumber] = useState(0);
  const [representationEntry, setRepresentationEntry] =
    useState<ResultEntry<Representation> | null>(null);
  const [representationErrorEntry, setRepresentationErrorEntry] =
    useState<ResultEntry<string> | null>(null);
  const [visualizationEntry, setVisualizationEntry] =
    useState<ResultEntry<ClusterVisualizationResponse> | null>(null);
  const [visualizationErrorEntry, setVisualizationErrorEntry] =
    useState<ResultEntry<string> | null>(null);
  const [selectedClusterId, setSelectedClusterId] = useState<number | null>(null);
  const visualizationKey = `${experimentId}:${selectedClusterId ?? "all"}`;

  const experiment =
    experimentEntry?.id === experimentId ? experimentEntry.value : null;
  const metrics = metricsEntry?.id === experimentId ? metricsEntry.value : null;
  const clusters = clustersEntry?.id === experimentId ? clustersEntry.value : null;
  const explanations =
    explanationsEntry?.id === experimentId ? explanationsEntry.value : null;
  const representationId = experiment?.representation;
  const representation =
    representationEntry && representationEntry.id === representationId
      ? representationEntry.value
      : null;
  const representationError =
    representationErrorEntry && representationErrorEntry.id === representationId
      ? representationErrorEntry.value
      : null;
  const visualization =
    visualizationEntry?.id === visualizationKey ? visualizationEntry.value : null;
  const visualizationError =
    visualizationErrorEntry?.id === visualizationKey
      ? visualizationErrorEntry.value
      : null;
  const experimentStatus = experiment?.status;
  const isSvdExperiment =
    experiment?.input_artifact_reference.startsWith("svd:") ?? false;

  useEffect(() => {
    let active = true;
    getExperiment(experimentId)
      .then((response) => {
        if (active) {
          setExperimentEntry({ id: experimentId, value: response });
          setExperimentError(null);
          setMetricsEntry(null);
          setClustersEntry(null);
          setExplanationsEntry(null);
          setRepresentationEntry(null);
          setVisualizationEntry(null);
          setSelectedClusterId(null);
          setResultError(null);
          setPollError(null);
          setRepresentationErrorEntry(null);
          setClusterOffset(0);
          setExplanationOffset(0);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setExperimentError(messageFrom(error));
        }
      });
    return () => {
      active = false;
    };
  }, [experimentId, experimentRequestNumber]);

  useEffect(() => {
    if (!representationId) {
      return;
    }

    let active = true;
    getRepresentation(representationId)
      .then((response) => {
        if (active) {
          setRepresentationEntry({ id: representationId, value: response });
          setRepresentationErrorEntry(null);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setRepresentationErrorEntry({
            id: representationId,
            value: messageFrom(error),
          });
        }
      });
    return () => {
      active = false;
    };
  }, [representationId]);

  useEffect(() => {
    if (experimentStatus !== "queued" && experimentStatus !== "running") {
      return;
    }

    let active = true;
    const timer = window.setInterval(() => {
      getExperimentStatus(experimentId)
        .then((response) => {
          if (active) {
            setExperimentEntry((current) => {
              if (!current || current.id !== experimentId) {
                return current;
              }
              return {
                id: experimentId,
                value: {
                  ...current.value,
                  status: response.status,
                  started_at: response.started_at,
                  completed_at: response.completed_at,
                  duration_seconds: response.duration_seconds,
                  error_code: response.error_code,
                  error_summary: response.error_summary,
                },
              };
            });
            setPollError(null);
          }
        })
        .catch((error: unknown) => {
          if (active) {
            setPollError(messageFrom(error));
          }
        });
    }, 2000);

    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [experimentStatus, experimentId]);

  useEffect(() => {
    if (experimentStatus !== "completed") {
      return;
    }

    let active = true;
    Promise.all([
      getExperimentMetrics(experimentId),
      getExperimentClusters(experimentId, {
        limit: resultPageSize,
        offset: clusterOffset,
      }),
      getExperimentExplanations(experimentId, {
        limit: resultPageSize,
        offset: explanationOffset,
      }),
    ])
      .then(([metricsResponse, clustersResponse, explanationsResponse]) => {
        if (active) {
          setMetricsEntry({ id: experimentId, value: metricsResponse });
          setClustersEntry({ id: experimentId, value: clustersResponse });
          setExplanationsEntry({ id: experimentId, value: explanationsResponse });
          setResultError(null);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setResultError(messageFrom(error));
        }
      });

    return () => {
      active = false;
    };
  }, [
    clusterOffset,
    experimentStatus,
    explanationOffset,
    experimentId,
    resultRequestNumber,
  ]);

  useEffect(() => {
    if (
      experimentStatus !== "completed" ||
      !experiment?.input_artifact_reference.startsWith("pca:")
    ) {
      return;
    }

    let active = true;
    const requestId = `${experimentId}:${selectedClusterId ?? "all"}`;
    getExperimentVisualization(experimentId, {
      limit: 1_000,
      ...(selectedClusterId === null ? {} : { cluster_id: selectedClusterId }),
    })
      .then((response) => {
        if (active) {
          setVisualizationEntry({
            id: requestId,
            value: response,
          });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setVisualizationErrorEntry({
            id: requestId,
            value: messageFrom(error),
          });
        }
      });

    return () => {
      active = false;
    };
  }, [
    experiment?.input_artifact_reference,
    experimentId,
    experimentStatus,
    selectedClusterId,
    resultRequestNumber,
  ]);

  const retryResults = () => {
    setResultError(null);
    setResultRequestNumber((current) => current + 1);
  };

  const retryExperiment = () => {
    setExperimentEntry((current) => (current?.id === experimentId ? null : current));
    setExperimentError(null);
    setExperimentRequestNumber((current) => current + 1);
  };

  if (!experiment && experimentError) {
    return (
      <ErrorState
        title="Experiment could not be loaded"
        description={experimentError}
        onRetry={retryExperiment}
      />
    );
  }
  if (!experiment) {
    return <LoadingState title="Loading experiment…" />;
  }

  return (
    <section aria-labelledby="experiment-detail-title" className="space-y-7">
      <div>
        <Link
          to="/dashboard/experiments"
          className="text-sm text-slate-400 hover:text-emerald-300"
        >
          Experiments
        </Link>
        <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <p className="text-sm font-medium text-emerald-300">
              {algorithmLabels[experiment.algorithm]}
            </p>
            <h2
              id="experiment-detail-title"
              className="mt-2 break-all text-2xl font-semibold tracking-tight text-white sm:text-3xl"
            >
              Experiment details
            </h2>
            <p className="mt-2 break-all font-mono text-xs text-slate-500">
              {experiment.id}
            </p>
          </div>
          <StatusBadge status={experiment.status} />
        </div>
      </div>

      <section
        aria-label="Experiment summary"
        className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
      >
        <MetricCard
          label="Representation"
          value={representationDisplayLabel(experiment.representation)}
        />
        <MetricCard
          label="Sample size"
          value={experiment.sample_size.toLocaleString()}
        />
        <MetricCard
          label="Experiment duration"
          value={formatDuration(experiment.duration_seconds)}
        />
      </section>

      {representation && (
        <section
          aria-label="Reduced feature representation metrics"
          className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/40 p-5"
        >
          <h3 className="text-base font-semibold text-white">Representation metrics</h3>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4 2xl:grid-cols-7">
            <MetricCard
              label="Reduced feature representation"
              value={`${representation.feature_count.toLocaleString()} dimensions`}
            />
            <MetricCard
              label="Component count"
              value={representation.component_count}
            />
            <MetricCard
              label="Explained variance"
              value={`${(representation.explained_variance_ratio * 100).toFixed(2)}%`}
            />
            <MetricCard
              label="Processing duration"
              value={`${representation.processing_duration_seconds.toFixed(2)} s`}
            />
          </div>
        </section>
      )}
      {representationError && (
        <p className="text-sm text-amber-200" role="status">
          Representation metadata could not be loaded: {representationError}
        </p>
      )}
      {isSvdExperiment && (
        <p className="text-sm text-slate-500" role="note">
          A 2D cluster visualization is not available for this reduced feature
          representation.
        </p>
      )}

      <section className="grid gap-5 xl:grid-cols-2">
        <article className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
          <h3 className="text-base font-semibold text-white">Lifecycle</h3>
          <dl className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <dt className="text-xs text-slate-500">Created</dt>
              <dd className="mt-1 text-sm text-slate-200">
                {formatTimestamp(experiment.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Started</dt>
              <dd className="mt-1 text-sm text-slate-200">
                {formatTimestamp(experiment.started_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Completed</dt>
              <dd className="mt-1 text-sm text-slate-200">
                {formatTimestamp(experiment.completed_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Status</dt>
              <dd className="mt-1 text-sm capitalize text-slate-200">
                {experiment.status}
              </dd>
            </div>
          </dl>
        </article>
        <article className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
          <h3 className="text-base font-semibold text-white">Configuration</h3>
          <pre className="mt-4 max-h-72 overflow-auto rounded-lg bg-slate-950 p-4 text-xs leading-5 text-slate-300">
            {jsonText(configurationForDisplay(experiment.configuration))}
          </pre>
        </article>
      </section>

      {experiment.status === "failed" && (
        <div
          className="rounded-xl border border-rose-900/70 bg-rose-950/30 p-5"
          role="alert"
        >
          <h3 className="font-semibold text-rose-200">Experiment failed</h3>
          <p className="mt-2 text-sm leading-6 text-rose-200/80">
            {experiment.error_summary ?? "The API did not provide a failure summary."}
          </p>
        </div>
      )}
      {pollError && (
        <p className="text-sm text-amber-200" role="status">
          Status refresh failed: {pollError}
        </p>
      )}
      {(experiment.status === "queued" || experiment.status === "running") && (
        <div
          className="rounded-xl border border-sky-900/70 bg-sky-950/30 p-4 text-sm text-sky-200"
          role="status"
        >
          Status refreshes automatically while the in-process worker is running.
        </div>
      )}

      {experiment.status === "completed" && (
        <>
          {resultError && (
            <ErrorState
              title="Experiment results could not be loaded"
              description={resultError}
              onRetry={retryResults}
            />
          )}
          <section aria-labelledby="metrics-title" className="space-y-4">
            <div>
              <h3 id="metrics-title" className="text-lg font-semibold text-white">
                Evaluation metrics
              </h3>
              <p className="mt-1 text-sm text-slate-400">
                Values are provided by the experiment evaluation API.
              </p>
            </div>
            {!metrics ? (
              resultError ? null : (
                <LoadingState title="Loading evaluation metrics…" />
              )
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <MetricCard label="Clusters" value={metrics.cluster_count} />
                <MetricCard
                  label="Silhouette score"
                  value={formatNumber(metrics.silhouette_score)}
                />
                <MetricCard
                  label="Davies–Bouldin index"
                  value={formatNumber(metrics.davies_bouldin_index)}
                />
                <MetricCard
                  label="Noise ratio"
                  value={`${(metrics.noise_ratio * 100).toFixed(2)}%`}
                />
                <MetricCard
                  label="Noise records"
                  value={metrics.noise_count.toLocaleString()}
                />
                <MetricCard
                  label="Evaluated records"
                  value={metrics.evaluation_sample_count.toLocaleString()}
                />
                <MetricCard
                  label="Average cluster size"
                  value={formatNumber(metrics.average_cluster_size)}
                />
              </div>
            )}
          </section>

          <section aria-labelledby="clusters-title" className="space-y-4">
            <div>
              <h3 id="clusters-title" className="text-lg font-semibold text-white">
                Cluster summaries
              </h3>
              <p className="mt-1 text-sm text-slate-400">
                Noise is shown separately where the clustering algorithm returned it.
              </p>
            </div>
            {!clusters ? (
              resultError ? null : (
                <LoadingState title="Loading cluster summaries…" />
              )
            ) : clusters.items.length === 0 ? (
              <EmptyState title="No cluster summaries are available" />
            ) : (
              <>
                <div className="overflow-x-auto rounded-xl border border-slate-800">
                  <table className="w-full min-w-[560px] divide-y divide-slate-800 text-left text-sm">
                    <thead className="bg-slate-900/80 text-xs uppercase tracking-wide text-slate-500">
                      <tr>
                        <th scope="col" className="px-5 py-3">
                          Cluster
                        </th>
                        <th scope="col" className="px-5 py-3">
                          Records
                        </th>
                        <th scope="col" className="px-5 py-3">
                          Share of fitted sample
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800 bg-slate-900/30">
                      {clusters.items.map((item) => (
                        <tr key={item.cluster_id} className="text-slate-300">
                          <td className="px-5 py-4">
                            {item.noise ? "Noise" : `Cluster ${item.cluster_id}`}
                          </td>
                          <td className="px-5 py-4">
                            {item.record_count.toLocaleString()}
                          </td>
                          <td className="px-5 py-4">{item.percentage.toFixed(2)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  label="clusters"
                  total={clusters.total}
                  offset={clusters.offset}
                  count={clusters.items.length}
                  onPrevious={() =>
                    setClusterOffset(Math.max(0, clusterOffset - resultPageSize))
                  }
                  onNext={() => setClusterOffset(clusterOffset + resultPageSize)}
                />
              </>
            )}
          </section>

          {clusters && clusters.items.length > 0 && (
            <ClusterDistributionChart
              items={clusters.items}
              label={`Cluster size distribution · ${clusters.items.length} shown`}
            />
          )}
          {experiment.input_artifact_reference.startsWith("pca:") &&
          visualizationError ? (
            <p className="text-sm text-amber-200" role="alert">
              Cluster visualization could not be loaded: {visualizationError}
            </p>
          ) : experiment.input_artifact_reference.startsWith("pca:") &&
            !visualization ? (
            <LoadingState title="Loading cluster visualization…" />
          ) : experiment.input_artifact_reference.startsWith("pca:") &&
            visualization &&
            clusters ? (
            <ClusterVisualizationChart
              clusters={clusters.items}
              data={visualization}
              selectedClusterId={selectedClusterId}
              onClusterChange={setSelectedClusterId}
            />
          ) : null}
          {metrics && (
            <NoiseBreakdownChart
              recordCount={metrics.sample_count}
              noiseCount={metrics.noise_count}
            />
          )}

          <section aria-labelledby="explanations-title" className="space-y-4">
            <div>
              <h3 id="explanations-title" className="text-lg font-semibold text-white">
                Explanation summaries
              </h3>
              <p className="mt-1 text-sm text-slate-400">
                Profile and text explanation payloads returned by the backend.
                Representative log records are not rendered here.
              </p>
            </div>
            {!explanations ? (
              resultError ? null : (
                <LoadingState title="Loading explanation summaries…" />
              )
            ) : explanations.cluster_profiles.length === 0 &&
              explanations.cluster_text_explanations.length === 0 &&
              Object.keys(explanations.noise_summary).length === 0 ? (
              <EmptyState title="No explanation summaries are available" />
            ) : (
              <div className="grid gap-4 xl:grid-cols-2">
                <ExplanationPanel
                  title="Cluster profiles"
                  anchorPrefix="cluster-profile"
                  items={explanations.cluster_profiles}
                />
                <ExplanationPanel
                  title="Text explanations"
                  anchorPrefix="cluster-text"
                  items={explanations.cluster_text_explanations.map(
                    explanationWithoutMessages,
                  )}
                />
                <article className="rounded-xl border border-slate-800 bg-slate-900/40 p-5 xl:col-span-2">
                  <h4 className="font-semibold text-slate-200">Noise summary</h4>
                  <pre
                    id="noise-summary"
                    className="mt-3 max-h-64 overflow-auto rounded-lg bg-slate-950 p-4 text-xs leading-5 text-slate-300"
                  >
                    {jsonText(noiseSummaryWithoutRecords(explanations.noise_summary))}
                  </pre>
                </article>
                <Pagination
                  label="explanations"
                  total={explanations.total}
                  offset={explanations.offset}
                  count={explanations.cluster_profiles.length}
                  onPrevious={() =>
                    setExplanationOffset(
                      Math.max(0, explanationOffset - resultPageSize),
                    )
                  }
                  onNext={() =>
                    setExplanationOffset(explanationOffset + resultPageSize)
                  }
                />
              </div>
            )}
          </section>
        </>
      )}
    </section>
  );
}

function ExplanationPanel({
  title,
  anchorPrefix,
  items,
}: {
  title: string;
  anchorPrefix: string;
  items: Record<string, unknown>[];
}) {
  return (
    <article className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
      <h4 className="font-semibold text-slate-200">{title}</h4>
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-slate-500">No entries returned.</p>
      ) : (
        <div className="mt-3 max-h-96 space-y-3 overflow-auto">
          {items.map((item, index) => (
            <pre
              key={`${title}-${index}`}
              id={
                typeof item.cluster_id === "number"
                  ? `${anchorPrefix}-${item.cluster_id}`
                  : undefined
              }
              className="overflow-x-auto rounded-lg bg-slate-950 p-4 text-xs leading-5 text-slate-300"
            >
              {jsonText(item)}
            </pre>
          ))}
        </div>
      )}
    </article>
  );
}

function Pagination({
  label,
  total,
  offset,
  count,
  onPrevious,
  onNext,
}: {
  label: string;
  total: number;
  offset: number;
  count: number;
  onPrevious: () => void;
  onNext: () => void;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-slate-400">
        Showing {offset + 1}–{Math.min(offset + count, total)} of {total} {label}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={offset === 0}
          onClick={onPrevious}
          className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Previous
        </button>
        <button
          type="button"
          disabled={offset + count >= total}
          onClick={onNext}
          className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  );
}
