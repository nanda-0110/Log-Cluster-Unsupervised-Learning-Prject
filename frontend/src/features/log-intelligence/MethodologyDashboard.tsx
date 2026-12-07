import { useEffect, useMemo, useState } from "react";

import { ApiError } from "../../services/api/client";
import {
  getExperimentClusters,
  getExperimentMetrics,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import { representationDisplayLabel } from "../experiments/format";
import type {
  ClusterItem,
  ClusterPageResponse,
  Experiment,
  ExperimentMetrics,
  Representation,
} from "../../types/api";

const HISTORICAL_RUN = {
  runId: "phase72_controlled_20261202T190652Z",
  sharedCompleted: 139,
  fullReferenceCompleted: 1,
  resourceSkipped: 3,
  algorithmCount: 5,
  representationCount: 4,
  componentCount: 100,
  fullReferenceRows: 300_000,
};

const algorithms = [
  {
    id: "kmeans",
    name: "K-Means",
    overview: "Partitions records into a configured number of groups.",
    grouping:
      "Moves each record to the nearest centroid and updates centroids to reduce within-cluster squared distance.",
    strengths:
      "Simple, reproducible with a fixed seed, and can assign new records with predict().",
    limitations:
      "Requires the cluster count in advance; results can be affected by initialization, outliers, and non-spherical groups.",
    badge: "Predicts new records",
    configuration: "scikit-learn KMeans with Lloyd's algorithm.",
  },
  {
    id: "minibatch_kmeans",
    name: "MiniBatch K-Means",
    overview: "Approximates K-Means using smaller batches of records.",
    grouping:
      "Updates centroids from successive mini-batches rather than using every record for each update.",
    strengths:
      "Uses faster, incremental centroid updates and supports predict() for new records.",
    limitations:
      "Requires a configured cluster count; its approximate updates can produce different partitions from full K-Means.",
    badge: "Predicts new records",
    configuration:
      "scikit-learn MiniBatchKMeans with configured batch size and fixed random state.",
  },
  {
    id: "dbscan",
    name: "DBSCAN",
    overview:
      "Finds groups of densely connected records and marks sparse records as noise.",
    grouping:
      "Forms clusters from neighborhoods controlled by eps and min_samples; noise receives label -1.",
    strengths:
      "Does not require a cluster count and can identify noise and non-spherical groups.",
    limitations:
      "Sensitive to neighborhood settings and varying densities; this engine bounds it to 5,000 rows and it has no predict() method here.",
    badge: "Detects noise",
    configuration: "scikit-learn DBSCAN; pairwise resource admission checks apply.",
  },
  {
    id: "agglomerative",
    name: "Agglomerative Clustering",
    overview: "Builds groups by repeatedly merging nearby clusters.",
    grouping:
      "Uses the configured linkage rule until the requested number of clusters remains.",
    strengths:
      "Supports several linkage choices and exposes a hierarchical grouping process.",
    limitations:
      "Does not assign unseen records in this implementation; dense pairwise work restricts it to 2,000 rows.",
    badge: "Hierarchical grouping",
    configuration:
      "scikit-learn AgglomerativeClustering; Ward linkage requires Euclidean distance.",
  },
  {
    id: "hdbscan",
    name: "HDBSCAN",
    overview: "Builds density-based groups across varying density levels.",
    grouping:
      "Uses a hierarchy of density-connected groups and can label outliers as noise (-1).",
    strengths:
      "Does not require a fixed cluster count and can represent groups at different densities.",
    limitations:
      "Settings affect cluster selection; this engine bounds it to 5,000 rows and does not provide predict() for unseen records.",
    badge: "Variable-density clustering",
    configuration: "scikit-learn HDBSCAN with EOM or leaf cluster selection.",
  },
] as const;

const pipeline = [
  {
    title: "Raw Log Data",
    purpose: "The source log records and their original order.",
  },
  {
    title: "Log Parsing and Normalization",
    purpose:
      "Parse HDFS v1 fields, preserve line mapping, and normalize variable identifiers.",
  },
  {
    title: "TF-IDF Feature Extraction",
    purpose: "Represent message words and word pairs as sparse numeric features.",
  },
  {
    title: "Dimensionality Reduction",
    purpose: "Map a wide feature matrix into the approved, smaller representation.",
  },
  {
    title: "Clustering",
    purpose: "Group the reduced records with one of five supported algorithms.",
  },
  {
    title: "Cluster Evaluation",
    purpose: "Measure internal separation, dispersion, noise, and cluster sizes.",
  },
  {
    title: "Cluster Explainability",
    purpose: "Summarize saved groups with representative records and feature evidence.",
  },
] as const;

const metricDefinitions = [
  {
    id: "silhouette",
    title: "Silhouette Score",
    description:
      "Compares how close a record is to its own cluster versus the nearest other cluster. Higher is generally better; values near zero indicate overlap, while negative values can indicate a questionable assignment.",
    scoreKey: "silhouette_score",
    detailKey: "silhouette",
  },
  {
    id: "davies_bouldin",
    title: "Davies-Bouldin Index",
    description:
      "Summarizes within-cluster scatter relative to separation between clusters. Lower is generally better.",
    scoreKey: "davies_bouldin_index",
    detailKey: "davies_bouldin",
  },
] as const;

type MetricDetail = {
  sampleCount: number | null;
  reason: string | null;
};

interface ExperimentEvaluation {
  experiment: Experiment;
  metrics: ExperimentMetrics;
  clusters: ClusterPageResponse;
}

interface ExperimentComparison {
  first: Experiment;
  firstMetrics: ExperimentMetrics;
  second: Experiment;
  secondMetrics: ExperimentMetrics;
}

function messageFrom(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return "Evaluation data could not be loaded. Please try again.";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function formatNumber(value: number, digits = 4): string {
  return new Intl.NumberFormat(undefined, {
    maximumFractionDigits: digits,
  }).format(value);
}

function formatMetric(value: number | null): string {
  return value === null ? "Not available" : formatNumber(value);
}

function compatibleExperiments(first: Experiment, second: Experiment): boolean {
  return (
    first.id !== second.id &&
    first.representation === second.representation &&
    first.component_count === second.component_count &&
    first.sample_size === second.sample_size &&
    first.sample_seed === second.sample_seed &&
    first.evaluation_seed === second.evaluation_seed &&
    first.input_checksum === second.input_checksum
  );
}

function sampleScope(
  experiment: Experiment,
  representations: Representation[],
): string {
  const representation = representations.find(
    (item) => item.representation_id === experiment.representation,
  );
  if (!representation) {
    return "Scope unavailable";
  }
  return experiment.sample_size === representation.row_count
    ? "Full reference"
    : "Shared subset";
}

function metricDetail(metrics: ExperimentMetrics, key: string): MetricDetail {
  const allDetails = metrics.metric_details.metrics;
  if (!isRecord(allDetails)) {
    return { sampleCount: null, reason: null };
  }
  const detail = allDetails[key];
  if (!isRecord(detail)) {
    return { sampleCount: null, reason: null };
  }
  return {
    sampleCount: typeof detail.sample_count === "number" ? detail.sample_count : null,
    reason: typeof detail.reason === "string" ? detail.reason : null,
  };
}

function configuredMetricLimit(experiment: Experiment): number | null {
  const value = experiment.configuration.evaluation_sample_limit;
  return typeof value === "number" ? value : null;
}

function MetricCard({
  title,
  description,
  value,
  detail,
}: {
  title: string;
  description: string;
  value: number | null;
  detail: MetricDetail;
}) {
  return (
    <article className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
      <h4 className="text-sm font-semibold text-slate-100">{title}</h4>
      <p className="mt-2 text-2xl font-semibold text-emerald-200">
        {formatMetric(value)}
      </p>
      <p className="mt-2 text-xs leading-5 text-slate-400">{description}</p>
      <p className="mt-3 text-xs text-slate-500">
        Evaluation sample:{" "}
        {detail.sampleCount === null
          ? "Not available"
          : detail.sampleCount.toLocaleString()}
      </p>
      {value === null && detail.reason && (
        <p className="mt-1 text-xs text-amber-200">Not computed: {detail.reason}</p>
      )}
    </article>
  );
}

function clusterDistribution(items: ClusterItem[]) {
  return [...items].sort((first, second) => {
    if (first.noise) return -1;
    if (second.noise) return 1;
    return first.cluster_id - second.cluster_id;
  });
}

export function MethodologyDashboard() {
  const [representations, setRepresentations] = useState<Representation[]>([]);
  const [representationsLoading, setRepresentationsLoading] = useState(true);
  const [representationsError, setRepresentationsError] = useState<string | null>(null);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [experimentTotal, setExperimentTotal] = useState(0);
  const [experimentsLoading, setExperimentsLoading] = useState(true);
  const [experimentsError, setExperimentsError] = useState<string | null>(null);
  const [evaluationExperimentId, setEvaluationExperimentId] = useState("");
  const [evaluation, setEvaluation] = useState<ExperimentEvaluation | null>(null);
  const [evaluationLoading, setEvaluationLoading] = useState(false);
  const [evaluationError, setEvaluationError] = useState<string | null>(null);
  const [firstComparisonId, setFirstComparisonId] = useState("");
  const [secondComparisonId, setSecondComparisonId] = useState("");
  const [comparison, setComparison] = useState<ExperimentComparison | null>(null);
  const [comparisonLoading, setComparisonLoading] = useState(false);
  const [comparisonError, setComparisonError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listRepresentations()
      .then((items) => {
        if (active) {
          setRepresentations(items);
          setRepresentationsError(null);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setRepresentationsError(messageFrom(error));
        }
      })
      .finally(() => {
        if (active) {
          setRepresentationsLoading(false);
        }
      });

    listExperiments({ status: "completed", limit: 100, offset: 0 })
      .then((response) => {
        if (active) {
          setExperiments(response.items);
          setExperimentTotal(response.total);
          setExperimentsError(null);
          const firstId = response.items[0]?.id ?? "";
          if (firstId) {
            setEvaluationLoading(true);
          }
          setEvaluationExperimentId((current) =>
            response.items.some((item) => item.id === current) ? current : firstId,
          );
          setFirstComparisonId((current) =>
            response.items.some((item) => item.id === current)
              ? current
              : (response.items[0]?.id ?? ""),
          );
          setSecondComparisonId((current) => {
            if (response.items.some((item) => item.id === current)) {
              return current;
            }
            const first = response.items[0];
            return (
              response.items.find((item) => first && compatibleExperiments(first, item))
                ?.id ?? ""
            );
          });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setExperimentsError(messageFrom(error));
        }
      })
      .finally(() => {
        if (active) {
          setExperimentsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!evaluationExperimentId) {
      return;
    }
    let active = true;
    const experiment = experiments.find((item) => item.id === evaluationExperimentId);
    if (!experiment) {
      return;
    }
    Promise.all([
      getExperimentMetrics(experiment.id),
      getExperimentClusters(experiment.id, { limit: 100, offset: 0 }),
    ])
      .then(([metrics, clusters]) => {
        if (active) {
          setEvaluation({ experiment, metrics, clusters });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setEvaluationError(messageFrom(error));
        }
      })
      .finally(() => {
        if (active) {
          setEvaluationLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [evaluationExperimentId, experiments]);

  const firstComparison = experiments.find((item) => item.id === firstComparisonId);
  const secondComparison = experiments.find((item) => item.id === secondComparisonId);
  const comparisonIsCompatible =
    firstComparison !== undefined &&
    secondComparison !== undefined &&
    compatibleExperiments(firstComparison, secondComparison);

  const activeComponentCounts = useMemo(
    () => [...new Set(representations.map(({ component_count }) => component_count))],
    [representations],
  );
  const activeRowCounts = useMemo(
    () => [...new Set(representations.map(({ row_count }) => row_count))],
    [representations],
  );
  const activeFeatureShapes = useMemo(
    () => [
      ...new Set(
        representations.map(
          ({ original_feature_count, feature_count }) =>
            `${formatNumber(original_feature_count, 0)} → ${formatNumber(feature_count, 0)}`,
        ),
      ),
    ],
    [representations],
  );
  const sortedClusters = evaluation
    ? clusterDistribution(evaluation.clusters.items)
    : [];

  const compareExperiments = async () => {
    if (!firstComparison || !secondComparison || !comparisonIsCompatible) {
      return;
    }
    setComparisonLoading(true);
    setComparison(null);
    setComparisonError(null);
    try {
      const [firstMetrics, secondMetrics] = await Promise.all([
        getExperimentMetrics(firstComparison.id),
        getExperimentMetrics(secondComparison.id),
      ]);
      setComparison({
        first: firstComparison,
        firstMetrics,
        second: secondComparison,
        secondMetrics,
      });
    } catch (error: unknown) {
      setComparisonError(messageFrom(error));
    } finally {
      setComparisonLoading(false);
    }
  };

  return (
    <div className="space-y-7">
      <section
        aria-labelledby="methodology-title"
        className="rounded-2xl border border-emerald-900/70 bg-[#0b1713] p-5 sm:p-6"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-emerald-300">
              Machine-learning methodology
            </p>
            <h2
              id="methodology-title"
              className="mt-1 text-2xl font-semibold tracking-tight text-white"
            >
              How LOG - CLUSTER Works
            </h2>
          </div>
          <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-3 py-1 text-xs font-medium text-emerald-200">
            Transparent pipeline
          </span>
        </div>

        <div className="mt-5 grid gap-2 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-7">
          {pipeline.map((stage, index) => (
            <div key={stage.title} className="relative rounded-xl bg-slate-950/80 p-3">
              {index > 0 && (
                <span
                  aria-hidden="true"
                  className="absolute -left-2 top-1/2 hidden -translate-y-1/2 text-emerald-400 2xl:block"
                >
                  →
                </span>
              )}
              <p className="text-xs font-semibold text-emerald-200">
                {index + 1}. {stage.title}
              </p>
              <p className="mt-2 text-xs leading-5 text-slate-400">{stage.purpose}</p>
            </div>
          ))}
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs text-slate-500">Feature Representation</p>
            {representationsLoading ? (
              <p role="status" className="mt-1 text-sm text-slate-300">
                Loading catalog…
              </p>
            ) : representationsError ? (
              <p role="alert" className="mt-1 text-sm text-rose-300">
                {representationsError}
              </p>
            ) : (
              <p className="mt-1 text-lg font-semibold text-white">
                Approved Reduced Feature Representation
              </p>
            )}
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs text-slate-500">Representation Catalog</p>
            <p className="mt-1 text-lg font-semibold text-white">
              {representationsLoading
                ? "Loading…"
                : representationsError
                  ? "Not available"
                  : `${representations.length} approved representations`}
            </p>
            {!representationsError && !representationsLoading && (
              <p className="mt-1 text-xs text-slate-400">
                {activeComponentCounts
                  .map((count) => `${count} components`)
                  .join(", ") || "Component count unavailable"}
                {activeRowCounts.length > 0
                  ? ` · ${activeRowCounts.map((count) => formatNumber(count, 0)).join(", ")} rows`
                  : ""}
              </p>
            )}
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs text-slate-500">Feature Dimensions</p>
            <p className="mt-1 text-lg font-semibold text-white">
              {representationsLoading
                ? "Loading…"
                : representationsError
                  ? "Not available"
                  : activeFeatureShapes.join(", ") || "Not available"}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Original feature count → reduced feature count
            </p>
          </div>
        </div>

        <details className="mt-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4">
          <summary className="cursor-pointer text-sm font-medium text-emerald-200">
            Technical pipeline details
          </summary>
          <div className="mt-4 grid gap-4 text-sm leading-6 text-slate-300 md:grid-cols-2">
            <p>
              <strong className="text-white">Parsing and normalization:</strong> the ML
              input parser validates the HDFS v1 line format, preserves original line
              mapping, extracts severity/logger/message fields, and normalizes variable
              identifiers such as block and endpoint values.
            </p>
            <p>
              <strong className="text-white">TF-IDF:</strong> the fitted vectorizer uses
              the project tokenizer, word unigrams and bigrams, minimum document
              frequency 2, float32 values, L2 normalization, and sparse CSR storage.
              Available representations may also append validated categorical and
              numeric features.
            </p>
            <p>
              <strong className="text-white">Dimensionality reduction:</strong> the
              approved representation and component count above come from the backend's
              catalog, which maps a wide feature matrix into a smaller numeric
              representation.
            </p>
            <p>
              <strong className="text-white">Explainability:</strong> cluster profiles,
              representative records, and post-hoc TF-IDF terms are derived after
              fitting. They describe the saved result and do not alter its labels.
            </p>
          </div>
        </details>
      </section>

      <section aria-labelledby="algorithms-title" className="space-y-4">
        <div>
          <h2 id="algorithms-title" className="text-xl font-semibold text-white">
            Algorithm Overview
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            The engine supports five algorithms with different grouping and prediction
            capabilities.
          </p>
        </div>
        <div className="grid gap-3 xl:grid-cols-2">
          {algorithms.map((algorithm) => (
            <details
              key={algorithm.id}
              className="rounded-xl border border-slate-800 bg-slate-900/50 p-4"
            >
              <summary className="cursor-pointer list-none">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-semibold text-white">{algorithm.name}</h3>
                  <span className="rounded-full border border-emerald-400/20 bg-emerald-400/10 px-2.5 py-1 text-xs text-emerald-200">
                    {algorithm.badge}
                  </span>
                </div>
                <p className="mt-2 text-sm text-slate-400">{algorithm.overview}</p>
              </summary>
              <div className="mt-4 space-y-3 border-t border-slate-800 pt-4 text-sm leading-5 text-slate-300">
                <p>
                  <strong className="text-slate-100">How it groups:</strong>{" "}
                  {algorithm.grouping}
                </p>
                <p>
                  <strong className="text-slate-100">Strengths:</strong>{" "}
                  {algorithm.strengths}
                </p>
                <p>
                  <strong className="text-slate-100">Limitations:</strong>{" "}
                  {algorithm.limitations}
                </p>
                <p className="text-xs text-slate-500">
                  Implementation: {algorithm.configuration}
                </p>
              </div>
            </details>
          ))}
        </div>
      </section>

      <section aria-labelledby="evaluation-title" className="space-y-4">
        <div>
          <h2 id="evaluation-title" className="text-xl font-semibold text-white">
            Model Evaluation
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Values below are loaded from completed experiment results. They are internal
            clustering metrics, not classification accuracy.
          </p>
        </div>

        {experimentsError ? (
          <p
            role="alert"
            className="rounded-lg border border-rose-400/30 p-3 text-sm text-rose-200"
          >
            {experimentsError}
          </p>
        ) : experimentsLoading ? (
          <p role="status" className="text-sm text-slate-400">
            Loading completed experiment results…
          </p>
        ) : experiments.length === 0 ? (
          <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-5 text-sm text-slate-400">
            No completed experiments are available yet. Run an experiment to see its
            persisted evaluation metrics here.
          </p>
        ) : (
          <>
            <label className="block max-w-2xl space-y-1.5 text-xs font-medium text-slate-400">
              Completed experiment
              <select
                aria-label="Evaluation experiment"
                value={evaluationExperimentId}
                onChange={(event) => {
                  setEvaluation(null);
                  setEvaluationLoading(true);
                  setEvaluationError(null);
                  setEvaluationExperimentId(event.target.value);
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
              >
                {experiments.map((experiment) => (
                  <option key={experiment.id} value={experiment.id}>
                    {experiment.id} · {experiment.algorithm} ·{" "}
                    {representationDisplayLabel(experiment.representation)}
                  </option>
                ))}
              </select>
            </label>
            {experimentTotal > experiments.length && (
              <p className="text-xs text-slate-500">
                Showing the newest {experiments.length} of {experimentTotal} completed
                experiments.
              </p>
            )}

            {evaluationLoading && (
              <p role="status" className="text-sm text-slate-400">
                Loading persisted metrics and cluster sizes…
              </p>
            )}
            {evaluationError && (
              <p role="alert" className="text-sm text-rose-300">
                {evaluationError}
              </p>
            )}
            {evaluation && (
              <>
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">
                  {metricDefinitions.map((definition) => {
                    const value = evaluation.metrics[definition.scoreKey];
                    return (
                      <MetricCard
                        key={definition.id}
                        title={definition.title}
                        description={definition.description}
                        value={value}
                        detail={metricDetail(evaluation.metrics, definition.detailKey)}
                      />
                    );
                  })}
                  <article className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
                    <h4 className="text-sm font-semibold text-slate-100">
                      Noise Ratio
                    </h4>
                    <p className="mt-2 text-2xl font-semibold text-emerald-200">
                      {formatNumber(evaluation.metrics.noise_ratio * 100, 2)}%
                    </p>
                    <p className="mt-2 text-xs leading-5 text-slate-400">
                      Proportion of all fitted records assigned label -1. Noise is
                      excluded from the three internal metric scores.
                    </p>
                    <p className="mt-3 text-xs text-slate-500">
                      {evaluation.metrics.noise_count.toLocaleString()} of{" "}
                      {evaluation.metrics.sample_count.toLocaleString()} fitted records
                    </p>
                  </article>
                  <article className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
                    <h4 className="text-sm font-semibold text-slate-100">
                      Cluster Count
                    </h4>
                    <p className="mt-2 text-2xl font-semibold text-white">
                      {evaluation.metrics.cluster_count.toLocaleString()}
                    </p>
                    <p className="mt-2 text-xs leading-5 text-slate-400">
                      Number of non-noise clusters in the fitted sample.
                    </p>
                  </article>
                  <article className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
                    <h4 className="text-sm font-semibold text-slate-100">
                      Experiment Runtime
                    </h4>
                    <p className="mt-2 text-2xl font-semibold text-white">
                      {evaluation.experiment.duration_seconds === null
                        ? "Not available"
                        : `${formatNumber(evaluation.experiment.duration_seconds, 2)} s`}
                    </p>
                    <p className="mt-2 text-xs leading-5 text-slate-400">
                      Persisted end-to-end duration recorded by the experiment service.
                    </p>
                  </article>
                </div>

                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                  <h3 className="font-semibold text-white">Evaluation configuration</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-300">
                    Fitted sample: {evaluation.metrics.sample_count.toLocaleString()}{" "}
                    records · Evaluation sample:{" "}
                    {evaluation.metrics.evaluation_sample_count.toLocaleString()}{" "}
                    non-noise records · Seed: {evaluation.experiment.evaluation_seed}
                    {configuredMetricLimit(evaluation.experiment) !== null
                      ? ` · Configured evaluation limit: ${configuredMetricLimit(evaluation.experiment)?.toLocaleString()}`
                      : ""}
                  </p>
                  <p className="mt-1 text-xs leading-5 text-slate-400">
                    The engine uses a deterministic label-stratified sample when
                    eligible non-noise rows exceed its configured limit. Noise label -1
                    is excluded from Silhouette, Davies-Bouldin, Calinski-Harabasz, and
                    non-noise cluster-size statistics.
                  </p>
                </div>

                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                  <h3 className="font-semibold text-white">
                    Cluster Size Distribution
                  </h3>
                  {sortedClusters.length === 0 ? (
                    <p className="mt-2 text-sm text-slate-400">
                      Cluster-size data is not available for this experiment.
                    </p>
                  ) : (
                    <>
                      <div className="mt-3 max-h-72 overflow-auto">
                        <table className="w-full min-w-[28rem] text-left text-sm">
                          <thead className="sticky top-0 bg-slate-950 text-xs text-slate-400">
                            <tr>
                              <th className="px-3 py-2">Cluster</th>
                              <th className="px-3 py-2">Records</th>
                              <th className="px-3 py-2">Share of fitted sample</th>
                            </tr>
                          </thead>
                          <tbody>
                            {sortedClusters.map((cluster) => (
                              <tr
                                key={cluster.cluster_id}
                                className="border-t border-slate-800"
                              >
                                <td className="px-3 py-2 text-slate-200">
                                  {cluster.noise ? "Noise (-1)" : cluster.cluster_id}
                                </td>
                                <td className="px-3 py-2 text-slate-300">
                                  {cluster.record_count.toLocaleString()}
                                </td>
                                <td className="px-3 py-2 text-slate-300">
                                  {formatNumber(cluster.percentage, 2)}%
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      {evaluation.clusters.total > sortedClusters.length && (
                        <p className="mt-2 text-xs text-slate-500">
                          Showing {sortedClusters.length} of {evaluation.clusters.total}{" "}
                          cluster entries.
                        </p>
                      )}
                    </>
                  )}
                  <p className="mt-2 text-xs text-slate-500">
                    Counts and percentages are returned by the persisted cluster summary
                    endpoint; noise is shown separately.
                  </p>
                </div>
              </>
            )}
          </>
        )}
      </section>

      <section aria-labelledby="comparison-title" className="space-y-4">
        <div>
          <h2 id="comparison-title" className="text-xl font-semibold text-white">
            Experiment Comparison
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Compare two completed runs only when they use the same representation,
            component count, fitted subset and evaluation seed.
          </p>
        </div>
        {experiments.length < 2 ? (
          <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-5 text-sm text-slate-400">
            At least two completed experiments are needed for a comparison.
          </p>
        ) : (
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
            <div className="grid gap-3 md:grid-cols-2">
              <label className="space-y-1.5 text-xs text-slate-400">
                First experiment
                <select
                  aria-label="First comparison experiment"
                  value={firstComparisonId}
                  onChange={(event) => {
                    setFirstComparisonId(event.target.value);
                    setComparison(null);
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
                >
                  {experiments.map((experiment) => (
                    <option key={experiment.id} value={experiment.id}>
                      {experiment.id} · {experiment.algorithm} ·{" "}
                      {representationDisplayLabel(experiment.representation)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1.5 text-xs text-slate-400">
                Second experiment
                <select
                  aria-label="Second comparison experiment"
                  value={secondComparisonId}
                  onChange={(event) => {
                    setSecondComparisonId(event.target.value);
                    setComparison(null);
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
                >
                  {experiments.map((experiment) => (
                    <option key={experiment.id} value={experiment.id}>
                      {experiment.id} · {experiment.algorithm} ·{" "}
                      {representationDisplayLabel(experiment.representation)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <p className="mt-3 text-xs leading-5 text-slate-400">
              Compatibility requires matching input checksum, representation, component
              count, sample size, sampling seed, and evaluation seed. Compatible API
              experiments use the same deterministic shared subset.
            </p>
            <button
              type="button"
              onClick={() => void compareExperiments()}
              disabled={!comparisonIsCompatible || comparisonLoading}
              className="mt-4 rounded-lg bg-emerald-400 px-4 py-2.5 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {comparisonLoading ? "Comparing…" : "Compare experiments"}
            </button>
            {!comparisonIsCompatible && (
              <p className="mt-2 text-sm text-amber-200">
                Select two distinct experiments with matching subset and evaluation
                configuration to enable comparison.
              </p>
            )}
            {comparisonError && (
              <p role="alert" className="mt-2 text-sm text-rose-300">
                {comparisonError}
              </p>
            )}
            {comparison && (
              <>
                <div className="mt-5 overflow-auto">
                  <table className="w-full min-w-[64rem] text-left text-sm">
                    <thead className="bg-slate-950 text-xs text-slate-400">
                      <tr>
                        <th className="px-3 py-2">Experiment</th>
                        <th className="px-3 py-2">Algorithm</th>
                        <th className="px-3 py-2">Representation</th>
                        <th className="px-3 py-2">Components</th>
                        <th className="px-3 py-2">Sample scope</th>
                        <th className="px-3 py-2">Silhouette</th>
                        <th className="px-3 py-2">Davies-Bouldin</th>
                        <th className="px-3 py-2">Calinski-Harabasz</th>
                        <th className="px-3 py-2">Noise</th>
                        <th className="px-3 py-2">Clusters</th>
                        <th className="px-3 py-2">Runtime</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[comparison.first, comparison.second].map(
                        (experiment, index) => {
                          const metrics =
                            index === 0
                              ? comparison.firstMetrics
                              : comparison.secondMetrics;
                          return (
                            <tr
                              key={experiment.id}
                              className="border-t border-slate-800"
                            >
                              <td className="px-3 py-2 font-mono text-xs text-slate-300">
                                {experiment.id.slice(0, 8)}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {experiment.algorithm}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {representationDisplayLabel(experiment.representation)}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {experiment.component_count}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {sampleScope(experiment, representations)} ·{" "}
                                {experiment.sample_size.toLocaleString()} records
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {formatMetric(metrics.silhouette_score)}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {formatMetric(metrics.davies_bouldin_index)}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {formatMetric(metrics.calinski_harabasz_score)}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {formatNumber(metrics.noise_ratio * 100, 2)}%
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {metrics.cluster_count}
                              </td>
                              <td className="px-3 py-2 text-slate-200">
                                {experiment.duration_seconds === null
                                  ? "Not available"
                                  : `${formatNumber(experiment.duration_seconds, 2)} s`}
                              </td>
                            </tr>
                          );
                        },
                      )}
                    </tbody>
                  </table>
                </div>
                <p className="mt-3 text-xs leading-5 text-slate-400">
                  Internal metrics use bounded, deterministic samples and exclude noise
                  label -1. Scores are descriptive of these runs, not a universal
                  algorithm ranking. Metric sample counts may differ when cluster
                  assignments produce different non-noise sets.
                </p>
              </>
            )}
            {comparisonLoading && (
              <p role="status" className="mt-2 text-sm text-slate-400">
                Loading persisted comparison metrics…
              </p>
            )}
          </div>
        )}
      </section>

      <section
        aria-labelledby="log-intelligence-evaluation-title"
        className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5"
      >
        <h2
          id="log-intelligence-evaluation-title"
          className="text-xl font-semibold text-white"
        >
          Log Intelligence — How Findings Are Generated
        </h2>
        <p className="mt-2 max-w-4xl text-sm leading-6 text-slate-300">
          This is a separate, transparent rule-based analysis service—not a trained
          language model, not another clustering algorithm, and not a source of the ML
          evaluation scores above.
        </p>
        <div className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {[
            ["HDFS parsing", "Uses the strict HDFS v1 parser where records match."],
            [
              "Generic fallback",
              "Analyzes other lines as text when HDFS parsing does not apply.",
            ],
            [
              "Severity and timestamps",
              "Reads explicit labels and recognized timestamps; missing timestamps are allowed.",
            ],
            [
              "Recurring patterns",
              "Groups normalized messages and counts occurrences.",
            ],
            [
              "Time buckets",
              "Summarizes timestamped records by hour when timestamps are parseable.",
            ],
            [
              "Evidence rules",
              "Separates observed messages from possible causes and next checks.",
            ],
            [
              "Sanitized excerpts",
              "Masks supported sensitive patterns before representative messages are returned.",
            ],
            [
              "Advisory only",
              "Possible causes are not confirmed root causes; recommendations are never executed.",
            ],
          ].map(([title, description]) => (
            <div key={title} className="rounded-lg bg-slate-950 p-3">
              <h3 className="text-xs font-semibold text-emerald-200">{title}</h3>
              <p className="mt-1 text-xs leading-5 text-slate-400">{description}</p>
            </div>
          ))}
        </div>
        <details className="mt-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4">
          <summary className="cursor-pointer text-sm font-medium text-emerald-200">
            Validation coverage and limitations
          </summary>
          <p className="mt-3 text-sm leading-6 text-slate-300">
            Automated backend and frontend tests exercise pattern rules, recurring
            grouping, explicit and inferred severity, timestamps and missing timestamps,
            unknown patterns, sensitive-value masking, bounded uploads, and consistency
            between findings and observed text. These are software behavior tests, not
            predictive-accuracy measurements.
          </p>
          <p className="mt-2 rounded-lg border border-amber-400/20 bg-amber-400/5 p-3 text-sm font-medium text-amber-100">
            Formal predictive accuracy has not yet been established for the rule-based
            Log Intelligence engine.
          </p>
        </details>
      </section>

      <details className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5">
        <summary className="cursor-pointer text-lg font-semibold text-white">
          Historical Experiment Context
        </summary>
        <p className="mt-2 text-xs font-medium uppercase tracking-wide text-amber-200">
          Historical persisted run · not live dashboard counts
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            ["Shared-subset completed runs", HISTORICAL_RUN.sharedCompleted],
            ["Completed full-reference run", HISTORICAL_RUN.fullReferenceCompleted],
            ["Resource-gated skips", HISTORICAL_RUN.resourceSkipped],
            ["Algorithms evaluated", HISTORICAL_RUN.algorithmCount],
            [
              "Approved 100-component representations",
              HISTORICAL_RUN.representationCount,
            ],
          ].map(([label, count]) => (
            <div key={label} className="rounded-lg bg-slate-950 p-4">
              <p className="text-xs text-slate-500">{label}</p>
              <p className="mt-1 text-xl font-semibold text-white">
                {Number(count).toLocaleString()}
              </p>
            </div>
          ))}
        </div>
        <p className="mt-4 text-sm leading-6 text-slate-300">
          The shared-subset study used 2,000 common rows and 100 components across four
          representations. One separate full-reference K-Means run used{" "}
          {HISTORICAL_RUN.fullReferenceRows.toLocaleString()} rows; three additional
          full-scale runs were resource-gated and did not complete. Historical K-Means
          and MiniBatch K-Means seed comparisons measured Adjusted Rand agreement on
          those specific samples; they do not establish universal stability. Source:
          persisted run <code className="text-emerald-200">{HISTORICAL_RUN.runId}</code>{" "}
          and the Phase 7.2 experiment report.
        </p>
      </details>
    </div>
  );
}
