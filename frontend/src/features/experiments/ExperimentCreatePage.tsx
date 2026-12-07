import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "../../services/api/client";
import { createExperiment, listRepresentations } from "../../services/api/experiments";
import type {
  Algorithm,
  ExperimentCreateFields,
  ExperimentCreateRequest,
  Metric,
  Representation,
} from "../../types/api";
import { algorithmLabels, isAlgorithm, representationDisplayLabel } from "./format";

type ParameterField =
  | {
      key: string;
      label: string;
      kind: "number";
      min: number;
      max: number;
      step: number;
      integer?: boolean;
      exclusiveMin?: boolean;
    }
  | {
      key: string;
      label: string;
      kind: "select";
      options: readonly string[];
    };

const metrics: readonly Metric[] = [
  "euclidean",
  "manhattan",
  "cityblock",
  "l1",
  "l2",
  "cosine",
  "minkowski",
  "chebyshev",
];
const initOptions = ["k-means++", "random"] as const;
const linkageOptions = ["ward", "complete", "average", "single"] as const;
const clusterSelectionOptions = ["eom", "leaf"] as const;

function isMetric(value: string): value is Metric {
  return metrics.some((option) => option === value);
}

function isInit(value: string): value is "k-means++" | "random" {
  return initOptions.some((option) => option === value);
}

function isLinkage(value: string): value is "ward" | "complete" | "average" | "single" {
  return linkageOptions.some((option) => option === value);
}

function isClusterSelectionMethod(value: string): value is "eom" | "leaf" {
  return clusterSelectionOptions.some((option) => option === value);
}

const parameterFields: Record<Algorithm, ParameterField[]> = {
  kmeans: [
    {
      key: "n_clusters",
      label: "Clusters",
      kind: "number",
      min: 2,
      max: 5000,
      step: 1,
      integer: true,
    },
    {
      key: "random_state",
      label: "Algorithm seed",
      kind: "number",
      min: 0,
      max: 4294967295,
      step: 1,
      integer: true,
    },
    { key: "init", label: "Initialization", kind: "select", options: initOptions },
    {
      key: "n_init",
      label: "Initializations",
      kind: "number",
      min: 1,
      max: 50,
      step: 1,
      integer: true,
    },
    {
      key: "max_iter",
      label: "Maximum iterations",
      kind: "number",
      min: 1,
      max: 1000,
      step: 1,
      integer: true,
    },
    { key: "tol", label: "Tolerance", kind: "number", min: 0, max: 1, step: 0.0001 },
  ],
  minibatch_kmeans: [
    {
      key: "n_clusters",
      label: "Clusters",
      kind: "number",
      min: 2,
      max: 5000,
      step: 1,
      integer: true,
    },
    {
      key: "random_state",
      label: "Algorithm seed",
      kind: "number",
      min: 0,
      max: 4294967295,
      step: 1,
      integer: true,
    },
    { key: "init", label: "Initialization", kind: "select", options: initOptions },
    {
      key: "n_init",
      label: "Initializations",
      kind: "number",
      min: 1,
      max: 50,
      step: 1,
      integer: true,
    },
    {
      key: "max_iter",
      label: "Maximum iterations",
      kind: "number",
      min: 1,
      max: 1000,
      step: 1,
      integer: true,
    },
    {
      key: "batch_size",
      label: "Batch size",
      kind: "number",
      min: 1,
      max: 8192,
      step: 1,
      integer: true,
    },
    {
      key: "max_no_improvement",
      label: "Max no improvement",
      kind: "number",
      min: 1,
      max: 100,
      step: 1,
      integer: true,
    },
    { key: "tol", label: "Tolerance", kind: "number", min: 0, max: 1, step: 0.0001 },
  ],
  dbscan: [
    {
      key: "eps",
      label: "Epsilon",
      kind: "number",
      min: 0,
      max: 1000000,
      step: 0.01,
      exclusiveMin: true,
    },
    {
      key: "min_samples",
      label: "Minimum samples",
      kind: "number",
      min: 1,
      max: 5000,
      step: 1,
      integer: true,
    },
    { key: "metric", label: "Distance metric", kind: "select", options: metrics },
  ],
  agglomerative: [
    {
      key: "n_clusters",
      label: "Clusters",
      kind: "number",
      min: 2,
      max: 2000,
      step: 1,
      integer: true,
    },
    { key: "linkage", label: "Linkage", kind: "select", options: linkageOptions },
    { key: "metric", label: "Distance metric", kind: "select", options: metrics },
  ],
  hdbscan: [
    {
      key: "min_cluster_size",
      label: "Minimum cluster size",
      kind: "number",
      min: 2,
      max: 5000,
      step: 1,
      integer: true,
    },
    {
      key: "min_samples",
      label: "Minimum samples (optional)",
      kind: "number",
      min: 1,
      max: 5000,
      step: 1,
      integer: true,
    },
    { key: "metric", label: "Distance metric", kind: "select", options: metrics },
    {
      key: "cluster_selection_method",
      label: "Cluster selection",
      kind: "select",
      options: clusterSelectionOptions,
    },
  ],
};

const parameterDefaults: Record<Algorithm, Record<string, string>> = {
  kmeans: {
    n_clusters: "8",
    random_state: "42",
    init: "k-means++",
    n_init: "10",
    max_iter: "300",
    tol: "0.0001",
  },
  minibatch_kmeans: {
    n_clusters: "8",
    random_state: "42",
    init: "k-means++",
    n_init: "10",
    max_iter: "100",
    batch_size: "1024",
    max_no_improvement: "10",
    tol: "0",
  },
  dbscan: { eps: "0.5", min_samples: "5", metric: "euclidean" },
  agglomerative: { n_clusters: "2", linkage: "ward", metric: "euclidean" },
  hdbscan: {
    min_cluster_size: "5",
    min_samples: "",
    metric: "euclidean",
    cluster_selection_method: "eom",
  },
};

const inputClass =
  "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 focus:border-emerald-400 focus:outline-none";

function messageFrom(error: unknown): string {
  return error instanceof Error ? error.message : "The request could not be completed.";
}

function numberValue(
  key: string,
  values: Record<string, string>,
  field: Extract<ParameterField, { kind: "number" }>,
): number {
  const raw = values[key];
  if (raw === undefined || raw.trim() === "") {
    throw new Error(`${field.label} is required.`);
  }
  const value = Number(raw);
  if (
    !Number.isFinite(value) ||
    (field.integer && !Number.isInteger(value)) ||
    (field.exclusiveMin ? value <= field.min : value < field.min) ||
    value > field.max
  ) {
    throw new Error(
      `${field.label} must be ${field.exclusiveMin ? "greater than" : "at least"} ${field.min} and no more than ${field.max}.`,
    );
  }
  return value;
}

function integerSeed(value: string, label: string): number {
  const seed = Number(value);
  if (!Number.isInteger(seed) || seed < 0 || seed > 2 ** 32 - 1) {
    throw new Error(`${label} must be an integer from 0 to 4,294,967,295.`);
  }
  return seed;
}

export function ExperimentCreatePage() {
  const navigate = useNavigate();
  const [representations, setRepresentations] = useState<Representation[]>([]);
  const [selectedRepresentationId, setSelectedRepresentationId] = useState("");
  const [representationsLoading, setRepresentationsLoading] = useState(true);
  const [representationError, setRepresentationError] = useState<string | null>(null);
  const [representationRequestNumber, setRepresentationRequestNumber] = useState(0);
  const [algorithm, setAlgorithm] = useState<Algorithm>("kmeans");
  const [parameters, setParameters] = useState(parameterDefaults.kmeans);
  const [sampleSize, setSampleSize] = useState("2000");
  const [samplingSeed, setSamplingSeed] = useState("42");
  const [evaluationSeed, setEvaluationSeed] = useState("42");
  const [submitting, setSubmitting] = useState(false);
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);

  useEffect(() => {
    let active = true;
    listRepresentations()
      .then((items) => {
        if (active) {
          setRepresentations(items);
          setSelectedRepresentationId(items[0]?.representation_id ?? "");
          if (items[0]) {
            setSampleSize(String(Math.min(2000, items[0].row_count, 5000)));
          }
          setRepresentationError(null);
          setRepresentationsLoading(false);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setRepresentationError(messageFrom(error));
          setRepresentationsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [representationRequestNumber]);

  const retryRepresentations = () => {
    setRepresentationError(null);
    setRepresentationsLoading(true);
    setRepresentationRequestNumber((current) => current + 1);
  };

  const selectedRepresentation = representations.find(
    (item) => item.representation_id === selectedRepresentationId,
  );
  const sourceRepresentationOptions = Array.from(
    new Set(representations.map((item) => item.source_representation_id)),
  );
  const componentOptions = representations.filter(
    (item) =>
      item.source_representation_id ===
      (selectedRepresentation?.source_representation_id ?? ""),
  );

  const buildRequest = (): ExperimentCreateRequest => {
    if (!selectedRepresentation) {
      throw new Error("Select an available representation.");
    }
    const sample = Number(sampleSize);
    const algorithmLimit = algorithm === "agglomerative" ? 2000 : 5000;
    if (
      !Number.isInteger(sample) ||
      sample < 2 ||
      sample > selectedRepresentation.row_count ||
      sample > algorithmLimit
    ) {
      throw new Error(
        `Sample size must be an integer from 2 to ${Math.min(
          selectedRepresentation.row_count,
          algorithmLimit,
        )} for this representation and algorithm.`,
      );
    }

    const common: ExperimentCreateFields = {
      representation_id: selectedRepresentation.representation_id,
      component_count: selectedRepresentation.component_count,
      sample_size: sample,
      sampling_seed: integerSeed(samplingSeed, "Sampling seed"),
      evaluation_seed: integerSeed(evaluationSeed, "Evaluation seed"),
    };
    const field = (key: string) =>
      parameterFields[algorithm].find((item) => item.key === key);
    const value = (key: string): number => {
      const definition = field(key);
      if (!definition || definition.kind !== "number") {
        throw new Error(`Invalid parameter: ${key}.`);
      }
      return numberValue(key, parameters, definition);
    };
    const choice = (key: string): string => {
      const definition = field(key);
      const selected = parameters[key] ?? "";
      if (
        !definition ||
        definition.kind !== "select" ||
        !definition.options.includes(selected)
      ) {
        throw new Error(`Select a valid ${definition?.label.toLowerCase() ?? key}.`);
      }
      return selected;
    };

    switch (algorithm) {
      case "kmeans": {
        const n_clusters = value("n_clusters");
        const init = choice("init");
        if (n_clusters > sample) {
          throw new Error("Clusters cannot exceed the sample size.");
        }
        if (!isInit(init)) {
          throw new Error("Select a valid initialization.");
        }
        return {
          ...common,
          algorithm,
          parameters: {
            n_clusters,
            random_state: value("random_state"),
            init,
            n_init: value("n_init"),
            max_iter: value("max_iter"),
            tol: value("tol"),
          },
        };
      }
      case "minibatch_kmeans": {
        const n_clusters = value("n_clusters");
        const init = choice("init");
        if (n_clusters > sample) {
          throw new Error("Clusters cannot exceed the sample size.");
        }
        if (!isInit(init)) {
          throw new Error("Select a valid initialization.");
        }
        return {
          ...common,
          algorithm,
          parameters: {
            n_clusters,
            random_state: value("random_state"),
            init,
            n_init: value("n_init"),
            max_iter: value("max_iter"),
            batch_size: value("batch_size"),
            max_no_improvement: value("max_no_improvement"),
            tol: value("tol"),
          },
        };
      }
      case "dbscan": {
        const metric = choice("metric");
        if (!isMetric(metric)) {
          throw new Error("Select a valid distance metric.");
        }
        return {
          ...common,
          algorithm,
          parameters: {
            eps: value("eps"),
            min_samples: value("min_samples"),
            metric,
          },
        };
      }
      case "agglomerative": {
        const n_clusters = value("n_clusters");
        const linkage = choice("linkage");
        const metric = choice("metric");
        if (!isLinkage(linkage) || !isMetric(metric)) {
          throw new Error("Select valid Agglomerative parameters.");
        }
        if (n_clusters > sample) {
          throw new Error("Clusters cannot exceed the sample size.");
        }
        if (linkage === "ward" && metric !== "euclidean") {
          throw new Error("Ward linkage supports only the euclidean metric.");
        }
        return {
          ...common,
          algorithm,
          parameters: {
            n_clusters,
            linkage,
            metric,
          },
        };
      }
      case "hdbscan": {
        const min_cluster_size = value("min_cluster_size");
        const metric = choice("metric");
        const clusterSelectionMethod = choice("cluster_selection_method");
        const rawMinSamples = parameters.min_samples?.trim() ?? "";
        const min_samples = rawMinSamples ? value("min_samples") : null;
        if (!isMetric(metric) || !isClusterSelectionMethod(clusterSelectionMethod)) {
          throw new Error("Select valid HDBSCAN parameters.");
        }
        if (
          min_cluster_size > sample ||
          (min_samples !== null && min_samples > sample)
        ) {
          throw new Error(
            "HDBSCAN minimum cluster and sample sizes cannot exceed the sample size.",
          );
        }
        return {
          ...common,
          algorithm,
          parameters: {
            min_cluster_size,
            min_samples,
            metric,
            cluster_selection_method: clusterSelectionMethod,
          },
        };
      }
    }
    throw new Error("Unsupported clustering algorithm.");
  };

  const handleAlgorithmChange = (nextAlgorithm: Algorithm) => {
    setAlgorithm(nextAlgorithm);
    setParameters(parameterDefaults[nextAlgorithm]);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmissionError(null);
    setValidationErrors([]);
    let request: ExperimentCreateRequest;
    try {
      request = buildRequest();
    } catch (error: unknown) {
      setSubmissionError(messageFrom(error));
      return;
    }

    setSubmitting(true);
    try {
      const experiment = await createExperiment(request);
      navigate(`/dashboard/experiments/${experiment.id}`);
    } catch (error: unknown) {
      if (error instanceof ApiError) {
        setSubmissionError(error.message);
        setValidationErrors(
          error.validationErrors.map((item) => `${item.field}: ${item.type}`),
        );
      } else {
        setSubmissionError(messageFrom(error));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      aria-labelledby="create-experiment-title"
      className="mx-auto max-w-4xl space-y-7"
    >
      <div>
        <Link
          to="/dashboard/experiments"
          className="text-sm text-slate-400 hover:text-emerald-300"
        >
          Experiments
        </Link>
        <p className="mt-5 text-sm font-medium text-emerald-300">Clustering</p>
        <h2
          id="create-experiment-title"
          className="mt-2 text-3xl font-semibold tracking-tight text-white"
        >
          Create experiment
        </h2>
        <p className="mt-2 text-sm leading-6 text-slate-400">
          Configure a bounded run using a persisted approved representation exposed by
          the API.
        </p>
      </div>

      {representationsLoading ? (
        <div
          className="rounded-xl border border-slate-800 bg-slate-900/50 p-5 text-sm text-slate-400"
          role="status"
        >
          Loading available representations…
        </div>
      ) : representationError ? (
        <div
          className="rounded-xl border border-rose-900/70 bg-rose-950/30 p-5"
          role="alert"
        >
          <h3 className="font-semibold text-rose-200">
            Representations could not be loaded
          </h3>
          <p className="mt-2 text-sm text-rose-200/80">{representationError}</p>
          <button
            type="button"
            onClick={retryRepresentations}
            className="mt-4 rounded-lg border border-rose-800 px-3 py-2 text-sm font-medium text-rose-100 hover:bg-rose-900/50"
          >
            Try again
          </button>
        </div>
      ) : representations.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/30 p-8 text-center">
          <h3 className="font-semibold text-slate-200">
            No approved representations available
          </h3>
          <p className="mt-2 text-sm text-slate-400">
            The backend must discover a validated production artifact before an
            experiment can be started.
          </p>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-6">
          <fieldset disabled={submitting} className="space-y-6 disabled:opacity-70">
            <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/40 p-5">
              <h3 className="text-base font-semibold text-white">
                Representation and sampling
              </h3>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1.5 text-sm font-medium text-slate-300">
                  Source representation
                  <select
                    required
                    value={selectedRepresentation?.source_representation_id ?? ""}
                    onChange={(event) => {
                      const next =
                        representations.find(
                          (item) =>
                            item.source_representation_id === event.target.value &&
                            item.component_count ===
                              selectedRepresentation?.component_count,
                        ) ??
                        representations.find(
                          (item) =>
                            item.source_representation_id === event.target.value,
                        );
                      setSelectedRepresentationId(next?.representation_id ?? "");
                      if (next) {
                        setSampleSize(String(Math.min(2000, next.row_count, 5000)));
                      }
                    }}
                    className={inputClass}
                  >
                    {sourceRepresentationOptions.map((sourceId) => (
                      <option key={sourceId} value={sourceId}>
                        {representationDisplayLabel(sourceId)}
                      </option>
                    ))}
                  </select>
                </label>
                <div
                  aria-label="Dimensionality Reduction: Reduced Feature Representation"
                  className={`${inputClass} flex items-center`}
                >
                  Dimensionality Reduction: Reduced Feature Representation
                </div>
                <label className="space-y-1.5 text-sm font-medium text-slate-300">
                  Component count
                  <select
                    required
                    value={selectedRepresentation?.component_count ?? ""}
                    onChange={(event) => {
                      const next = componentOptions.find(
                        (item) => item.component_count === Number(event.target.value),
                      );
                      setSelectedRepresentationId(next?.representation_id ?? "");
                    }}
                    className={inputClass}
                  >
                    {componentOptions.map((item) => (
                      <option key={item.representation_id} value={item.component_count}>
                        {item.component_count}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1.5 text-sm font-medium text-slate-300">
                  Algorithm
                  <select
                    value={algorithm}
                    onChange={(event) => {
                      const next = event.target.value;
                      if (isAlgorithm(next)) {
                        handleAlgorithmChange(next);
                      }
                    }}
                    className={inputClass}
                  >
                    {Object.entries(algorithmLabels).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1.5 text-sm font-medium text-slate-300">
                  Sample size
                  <input
                    type="number"
                    required
                    min={2}
                    max={Math.min(
                      selectedRepresentation?.row_count ?? 5000,
                      algorithm === "agglomerative" ? 2000 : 5000,
                    )}
                    value={sampleSize}
                    onChange={(event) => setSampleSize(event.target.value)}
                    className={inputClass}
                  />
                </label>
                <label className="space-y-1.5 text-sm font-medium text-slate-300">
                  Sampling seed
                  <input
                    type="number"
                    required
                    min={0}
                    max={4294967295}
                    value={samplingSeed}
                    onChange={(event) => setSamplingSeed(event.target.value)}
                    className={inputClass}
                  />
                </label>
                <label className="space-y-1.5 text-sm font-medium text-slate-300">
                  Evaluation seed
                  <input
                    type="number"
                    required
                    min={0}
                    max={4294967295}
                    value={evaluationSeed}
                    onChange={(event) => setEvaluationSeed(event.target.value)}
                    className={inputClass}
                  />
                </label>
              </div>
              {selectedRepresentation && (
                <div
                  className="rounded-lg border border-slate-800 bg-slate-950/70 p-4 text-sm text-slate-300"
                  aria-label="Representation summary"
                >
                  <p className="font-medium text-white">
                    {selectedRepresentation.original_feature_count.toLocaleString()}{" "}
                    features
                    {" → "}
                    {selectedRepresentation.feature_count.toLocaleString()}-dimensional
                    reduced feature representation
                  </p>
                  <dl className="mt-3 grid gap-2 text-xs text-slate-400 sm:grid-cols-2">
                    <div>
                      <dt>Explained variance</dt>
                      <dd>
                        {(
                          selectedRepresentation.explained_variance_ratio * 100
                        ).toFixed(2)}
                        %
                      </dd>
                    </div>
                    <div>
                      <dt>Cumulative explained variance</dt>
                      <dd>
                        {(
                          selectedRepresentation.cumulative_explained_variance_ratio *
                          100
                        ).toFixed(2)}
                        %
                      </dd>
                    </div>
                    <div>
                      <dt>Processing duration</dt>
                      <dd>
                        {selectedRepresentation.processing_duration_seconds.toFixed(2)}{" "}
                        s
                      </dd>
                    </div>
                  </dl>
                </div>
              )}
              <p className="text-xs leading-5 text-slate-500">
                The API enforces a 5,000-row cap for DBSCAN/HDBSCAN and a 2,000-row cap
                for Agglomerative.
              </p>
            </section>

            <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/40 p-5">
              <div>
                <h3 className="text-base font-semibold text-white">
                  Algorithm parameters
                </h3>
                <p className="mt-1 text-sm text-slate-400">
                  Only parameters accepted by the selected backend algorithm are shown.
                </p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                {parameterFields[algorithm].map((field) => (
                  <label
                    key={field.key}
                    className="space-y-1.5 text-sm font-medium text-slate-300"
                  >
                    {field.label}
                    {field.kind === "number" ? (
                      <input
                        type="number"
                        required={
                          !(algorithm === "hdbscan" && field.key === "min_samples")
                        }
                        min={field.exclusiveMin ? Number.EPSILON : field.min}
                        max={field.max}
                        step={field.step}
                        value={parameters[field.key] ?? ""}
                        onChange={(event) =>
                          setParameters((current) => ({
                            ...current,
                            [field.key]: event.target.value,
                          }))
                        }
                        className={inputClass}
                      />
                    ) : (
                      <select
                        value={parameters[field.key] ?? ""}
                        onChange={(event) =>
                          setParameters((current) => ({
                            ...current,
                            [field.key]: event.target.value,
                          }))
                        }
                        className={inputClass}
                      >
                        {field.options.map((option) => (
                          <option key={option} value={option}>
                            {option}
                          </option>
                        ))}
                      </select>
                    )}
                  </label>
                ))}
              </div>
            </section>
          </fieldset>

          {submissionError && (
            <div
              className="rounded-xl border border-rose-900/70 bg-rose-950/30 p-4"
              role="alert"
            >
              <p className="text-sm font-semibold text-rose-200">{submissionError}</p>
              {validationErrors.length > 0 && (
                <ul className="mt-2 list-inside list-disc text-sm text-rose-200/80">
                  {validationErrors.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
            <Link
              to="/dashboard/experiments"
              className="rounded-lg border border-slate-700 px-4 py-2.5 text-center text-sm font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </Link>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-emerald-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-300 disabled:cursor-wait disabled:opacity-60"
            >
              {submitting ? "Submitting…" : "Start experiment"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
