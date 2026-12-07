import type { Algorithm, ExperimentStatus } from "../../types/api";

export const algorithmLabels: Record<Algorithm, string> = {
  kmeans: "K-Means",
  minibatch_kmeans: "MiniBatch K-Means",
  dbscan: "DBSCAN",
  agglomerative: "Agglomerative",
  hdbscan: "HDBSCAN",
};

export function isAlgorithm(value: string): value is Algorithm {
  return Object.hasOwn(algorithmLabels, value);
}

export function isExperimentStatus(value: string): value is ExperimentStatus {
  return ["queued", "running", "completed", "failed"].some(
    (status) => status === value,
  );
}

export function representationDisplayLabel(value: string): string {
  return value.replace(
    /(^|[^a-z0-9])(?:truncated[-_ ]?svd|svd|pca)(?=$|[^a-z0-9])/gi,
    "$1reduced",
  );
}

export function formatTimestamp(value: string | null): string {
  if (!value) {
    return "Not started";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null) {
    return "—";
  }
  if (seconds < 60) {
    return `${seconds.toFixed(1)} s`;
  }
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${(seconds % 60).toFixed(0)}s`;
}

export function formatNumber(value: number | null, digits = 3): string {
  return value === null ? "—" : value.toFixed(digits);
}
