import type {
  ClusterPageResponse,
  ClusterVisualizationResponse,
  Experiment,
  ExperimentListResponse,
  ExperimentMetrics,
  ExplanationPageResponse,
  Representation,
} from "../types/api";

export const testRepresentation: Representation = {
  representation_id: "tfidf_reference_pca_100",
  source_representation_id: "tfidf_reference",
  method: "PCA",
  component_count: 100,
  row_count: 10_000,
  feature_count: 100,
  original_feature_count: 14_068,
  explained_variance_ratio: 0.42,
  cumulative_explained_variance_ratio: 0.42,
  processing_duration_seconds: 24.7,
  matrix_checksum: "a".repeat(64),
  artifact_manifest_checksum: "b".repeat(64),
};

export const testExperiment: Experiment = {
  id: "c99a3f77-203a-4f82-b443-69c84ccab911",
  algorithm: "kmeans",
  representation: "tfidf_reference_pca_100",
  configuration: {
    parameters: { n_clusters: 3 },
    dimensionality_reduction: { method: "PCA" },
    sample_size: 100,
  },
  component_count: 100,
  sample_size: 100,
  sample_seed: 42,
  evaluation_seed: 42,
  status: "completed",
  created_at: "2025-01-01T10:00:00Z",
  started_at: "2025-01-01T10:00:01Z",
  completed_at: "2025-01-01T10:00:03Z",
  duration_seconds: 2,
  input_artifact_reference: "pca:tfidf_reference_pca_100:100",
  input_checksum: "c".repeat(64),
  output_artifact_reference: "api_experiments/output",
  error_code: null,
  error_summary: null,
};

export function experimentList(
  items: Experiment[] = [testExperiment],
  total = items.length,
  limit = 20,
  offset = 0,
): ExperimentListResponse {
  return { items, total, limit, offset };
}

export const testMetrics: ExperimentMetrics = {
  experiment_id: testExperiment.id,
  silhouette_score: 0.41,
  davies_bouldin_index: 0.72,
  calinski_harabasz_score: 25.3,
  cluster_count: 2,
  noise_ratio: 0.05,
  noise_count: 5,
  sample_count: 100,
  evaluation_sample_count: 100,
  minimum_cluster_size: 25,
  maximum_cluster_size: 70,
  average_cluster_size: 47.5,
  metric_details: {},
};

export const testClusters: ClusterPageResponse = {
  items: [
    { cluster_id: 0, record_count: 70, percentage: 70, noise: false },
    { cluster_id: -1, record_count: 5, percentage: 5, noise: true },
  ],
  total: 3,
  limit: 20,
  offset: 0,
  sample_count: 100,
  cluster_count: 2,
  noise_count: 5,
  noise_ratio: 0.05,
};

export const testVisualization: ClusterVisualizationResponse = {
  experiment_id: testExperiment.id,
  method: "PCA",
  sample_count: 100,
  displayed_count: 2,
  cluster_filter_id: null,
  explained_variance_ratio: [0.21, 0.12],
  points: [
    { record_id: 1_001, cluster_id: 0, x: -1.2, y: 0.3 },
    { record_id: 1_002, cluster_id: -1, x: 1.4, y: -0.5 },
  ],
};

export const testExplanations: ExplanationPageResponse = {
  cluster_profiles: [{ cluster_id: 0, top_terms: ["disk", "block"] }],
  cluster_text_explanations: [
    {
      cluster_id: 0,
      summary: "Synthetic profile summary.",
      representative_normalized_messages: ["synthetic normalized message"],
    },
  ],
  representative_records: [{ block_id: "BLOCK_SYNTHETIC_1" }],
  noise_summary: {
    record_count: 5,
    representative_records: [{ block_id: "BLOCK_NOISE_SYNTHETIC_2" }],
  },
  metadata: {},
  total: 1,
  limit: 20,
  offset: 0,
};
