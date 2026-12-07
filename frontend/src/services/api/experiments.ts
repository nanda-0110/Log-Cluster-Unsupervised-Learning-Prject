import type {
  Algorithm,
  ClusterPageResponse,
  ClusterVisualizationResponse,
  Experiment,
  ExperimentCreateRequest,
  ExperimentListResponse,
  ExperimentMetrics,
  ExperimentStatus,
  ExperimentStatusResponse,
  ExplanationPageResponse,
  Representation,
} from "../../types/api";
import type { LogIntelligenceResponse } from "../../types/logIntelligence";
import { apiGet, apiPost, apiUpload } from "./client";

export interface ExperimentListParams extends Record<
  string,
  string | number | undefined
> {
  algorithm?: Algorithm;
  representation?: string;
  status?: ExperimentStatus;
  limit?: number;
  offset?: number;
}

export interface PageParams extends Record<string, string | number | undefined> {
  limit?: number;
  offset?: number;
}

export interface VisualizationParams extends Record<string, number | undefined> {
  limit?: number;
  cluster_id?: number;
}

function withQuery(
  path: string,
  params: Record<string, string | number | undefined>,
): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      query.set(key, String(value));
    }
  }
  const suffix = query.toString();
  return suffix ? `${path}?${suffix}` : path;
}

export function listRepresentations(): Promise<Representation[]> {
  return apiGet<Representation[]>("/api/v1/representations");
}

export function getRepresentation(representationId: string): Promise<Representation> {
  return apiGet<Representation>(
    `/api/v1/representations/${encodeURIComponent(representationId)}`,
  );
}

export function createExperiment(
  request: ExperimentCreateRequest,
): Promise<Experiment> {
  return apiPost<Experiment>("/api/v1/experiments", request);
}

export function listExperiments(
  params: ExperimentListParams = {},
): Promise<ExperimentListResponse> {
  return apiGet<ExperimentListResponse>(withQuery("/api/v1/experiments", params));
}

export function getExperiment(experimentId: string): Promise<Experiment> {
  return apiGet<Experiment>(`/api/v1/experiments/${encodeURIComponent(experimentId)}`);
}

export function getExperimentStatus(
  experimentId: string,
): Promise<ExperimentStatusResponse> {
  return apiGet<ExperimentStatusResponse>(
    `/api/v1/experiments/${encodeURIComponent(experimentId)}/status`,
  );
}

export function getExperimentMetrics(experimentId: string): Promise<ExperimentMetrics> {
  return apiGet<ExperimentMetrics>(
    `/api/v1/experiments/${encodeURIComponent(experimentId)}/metrics`,
  );
}

export function getExperimentClusters(
  experimentId: string,
  params: PageParams = {},
): Promise<ClusterPageResponse> {
  return apiGet<ClusterPageResponse>(
    withQuery(
      `/api/v1/experiments/${encodeURIComponent(experimentId)}/clusters`,
      params,
    ),
  );
}

export function getExperimentVisualization(
  experimentId: string,
  params: VisualizationParams = {},
): Promise<ClusterVisualizationResponse> {
  return apiGet<ClusterVisualizationResponse>(
    withQuery(
      `/api/v1/experiments/${encodeURIComponent(experimentId)}/visualization`,
      params,
    ),
  );
}

export function getExperimentExplanations(
  experimentId: string,
  params: PageParams = {},
): Promise<ExplanationPageResponse> {
  return apiGet<ExplanationPageResponse>(
    withQuery(
      `/api/v1/experiments/${encodeURIComponent(experimentId)}/explanations`,
      params,
    ),
  );
}

export function analyzeLogFile(
  file: File,
  limit = 10_000,
): Promise<LogIntelligenceResponse> {
  return apiUpload<LogIntelligenceResponse>(
    withQuery("/api/v1/log-intelligence/analyze", { limit }),
    file,
  );
}

export function analyzeExperimentLogs(
  experimentId: string,
): Promise<LogIntelligenceResponse> {
  return apiGet<LogIntelligenceResponse>(
    `/api/v1/log-intelligence/experiments/${encodeURIComponent(experimentId)}`,
  );
}
