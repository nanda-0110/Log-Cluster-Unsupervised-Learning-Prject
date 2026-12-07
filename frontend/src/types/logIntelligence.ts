export type LogSeverity = "error" | "warning" | "info" | "debug" | "unknown";
export type SeveritySource = "explicit" | "message_text" | "unknown";

export interface LogRepresentativeMessage {
  line_number: number;
  severity: LogSeverity;
  severity_source: SeveritySource;
  timestamp: string | null;
  message: string;
}

export interface RelatedLogPattern {
  finding_id: string;
  title: string;
}

export interface ClusterLogContext {
  cluster_id: number;
  record_count: number;
}

export interface LogTimeBucket {
  bucket: string;
  occurrences: number;
  error_occurrences: number;
  warning_occurrences: number;
}

export interface LogIntelligenceFinding {
  finding_id: string;
  rule_id: string;
  title: string;
  severity: LogSeverity;
  occurrences: number;
  relevant_line_numbers: number[];
  representative_messages: LogRepresentativeMessage[];
  explanation: string;
  observed_facts: string[];
  possible_causes: string[];
  recommended_steps: string[];
  evidence_level: "limited" | "moderate" | "strong";
  evidence_note: string;
  related_patterns: RelatedLogPattern[];
  related_cluster_ids: number[];
  cluster_contexts: ClusterLogContext[];
  time_concentrations: LogTimeBucket[];
}

export interface ClusterRepresentativeEvidence {
  source_line_number: number | null;
  message: string;
}

export interface ClusterInterpretation {
  cluster_id: number;
  record_count: number;
  share_of_fitted_sample: number;
  pattern_interpretation: string;
  evidence_status: "available" | "unavailable";
  representative_messages: ClusterRepresentativeEvidence[];
  frequent_tokens: string[];
  profile_evidence: string[];
  source_line_numbers: number[];
}

export interface ClusterIntelligence {
  status: "available" | "unavailable";
  fitted_sample_count: number | null;
  total_cluster_count: number | null;
  truncated: boolean;
  clusters: ClusterInterpretation[];
  unavailable_reason: string | null;
}

export interface LogIntelligenceResponse {
  analysis_status?: "available" | "unavailable";
  source_mode: "upload" | "experiment";
  source_filename: string | null;
  experiment_id: string | null;
  records_analyzed: number;
  records_available: number;
  error_count: number;
  warning_count: number;
  recurring_pattern_count: number;
  notable_finding_count: number;
  findings: LogIntelligenceFinding[];
  time_buckets: LogTimeBucket[];
  timestamps_available: boolean;
  records_truncated: boolean;
  findings_truncated: boolean;
  unstructured_record_count: number;
  format_note: string | null;
  scope_note: string;
  explanation_method: "transparent_rules";
  advisory_note: string;
  cluster_intelligence?: ClusterIntelligence | null;
}
