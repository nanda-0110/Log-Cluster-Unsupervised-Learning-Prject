export type Algorithm =
  "kmeans" | "minibatch_kmeans" | "dbscan" | "agglomerative" | "hdbscan";

export type ExperimentStatus = "queued" | "running" | "completed" | "failed";
export type RepresentationMethod = "PCA" | "TruncatedSVD";
export type Metric =
  | "euclidean"
  | "manhattan"
  | "cityblock"
  | "l1"
  | "l2"
  | "cosine"
  | "minkowski"
  | "chebyshev";

export interface Representation {
  representation_id: string;
  source_representation_id: string;
  method: RepresentationMethod;
  component_count: number;
  row_count: number;
  feature_count: number;
  original_feature_count: number;
  explained_variance_ratio: number;
  cumulative_explained_variance_ratio: number;
  processing_duration_seconds: number;
  matrix_checksum: string;
  artifact_manifest_checksum: string;
}

export interface KMeansParameters {
  n_clusters: number;
  random_state: number;
  init: "k-means++" | "random";
  n_init: number;
  max_iter: number;
  tol: number;
}

export interface MiniBatchKMeansParameters {
  n_clusters: number;
  random_state: number;
  init: "k-means++" | "random";
  n_init: number;
  max_iter: number;
  batch_size: number;
  max_no_improvement: number;
  tol: number;
}

export interface DBSCANParameters {
  eps: number;
  min_samples: number;
  metric: Metric;
}

export interface AgglomerativeParameters {
  n_clusters: number;
  linkage: "ward" | "complete" | "average" | "single";
  metric: Metric;
}

export interface HDBSCANParameters {
  min_cluster_size: number;
  min_samples: number | null;
  metric: Metric;
  cluster_selection_method: "eom" | "leaf";
}

export interface AlgorithmParametersMap {
  kmeans: KMeansParameters;
  minibatch_kmeans: MiniBatchKMeansParameters;
  dbscan: DBSCANParameters;
  agglomerative: AgglomerativeParameters;
  hdbscan: HDBSCANParameters;
}

export interface ExperimentCreateFields {
  representation_id: string;
  component_count: number;
  sample_size: number;
  sampling_seed: number;
  evaluation_seed: number;
}

export type ExperimentCreateRequest = {
  [TAlgorithm in Algorithm]: ExperimentCreateFields & {
    algorithm: TAlgorithm;
    parameters: AlgorithmParametersMap[TAlgorithm];
  };
}[Algorithm];

export interface Experiment {
  id: string;
  algorithm: Algorithm;
  representation: string;
  configuration: Record<string, unknown>;
  component_count: number;
  sample_size: number;
  sample_seed: number;
  evaluation_seed: number;
  status: ExperimentStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  input_artifact_reference: string;
  input_checksum: string;
  output_artifact_reference: string | null;
  error_code: string | null;
  error_summary: string | null;
}

export interface ExperimentListResponse {
  items: Experiment[];
  total: number;
  limit: number;
  offset: number;
}

export interface ExperimentStatusResponse {
  id: string;
  status: ExperimentStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  error_code: string | null;
  error_summary: string | null;
}

export interface ExperimentMetrics {
  experiment_id: string;
  silhouette_score: number | null;
  davies_bouldin_index: number | null;
  calinski_harabasz_score: number | null;
  cluster_count: number;
  noise_ratio: number;
  noise_count: number;
  sample_count: number;
  evaluation_sample_count: number;
  minimum_cluster_size: number | null;
  maximum_cluster_size: number | null;
  average_cluster_size: number | null;
  metric_details: Record<string, unknown>;
}

export interface ClusterItem {
  cluster_id: number;
  record_count: number;
  percentage: number;
  noise: boolean;
}

export interface ClusterPageResponse {
  items: ClusterItem[];
  total: number;
  limit: number;
  offset: number;
  sample_count: number;
  cluster_count: number;
  noise_count: number;
  noise_ratio: number;
}

export interface ClusterVisualizationPoint {
  record_id: number;
  cluster_id: number;
  x: number;
  y: number;
}

export interface ClusterVisualizationResponse {
  experiment_id: string;
  method: "PCA";
  sample_count: number;
  displayed_count: number;
  cluster_filter_id: number | null;
  explained_variance_ratio: [number, number];
  points: ClusterVisualizationPoint[];
}

export interface ExplanationPageResponse {
  cluster_profiles: Record<string, unknown>[];
  cluster_text_explanations: Record<string, unknown>[];
  representative_records: Record<string, unknown>[];
  noise_summary: Record<string, unknown>;
  metadata: Record<string, unknown>;
  total: number;
  limit: number;
  offset: number;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface ApiValidationError {
  field: string;
  type: string;
}

export interface ApiErrorResponse {
  code: string;
  message: string;
  errors?: ApiValidationError[];
}
