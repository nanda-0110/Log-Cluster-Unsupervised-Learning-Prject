"""Response models for advisory, rule-based log analysis."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LogSeverity = Literal["error", "warning", "info", "debug", "unknown"]
SeveritySource = Literal["explicit", "message_text", "unknown"]
EvidenceLevel = Literal["limited", "moderate", "strong"]
SourceMode = Literal["upload", "experiment"]


class LogRepresentativeMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_number: int = Field(ge=1)
    severity: LogSeverity
    severity_source: SeveritySource
    timestamp: str | None = None
    message: str = Field(max_length=1_000)


class RelatedLogPattern(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1, max_length=16)
    title: str = Field(min_length=1, max_length=200)


class ClusterLogContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cluster_id: int
    record_count: int = Field(ge=0)


class LogTimeBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bucket: str = Field(min_length=1, max_length=100)
    occurrences: int = Field(ge=0)
    error_occurrences: int = Field(ge=0)
    warning_occurrences: int = Field(ge=0)


class ClusterRepresentativeMessage(BaseModel):
    source_line_number: int | None = Field(default=None, ge=1)
    message: str = Field(max_length=1_000)


class ClusterInterpretationItem(BaseModel):
    cluster_id: int
    record_count: int = Field(ge=0)
    share_of_fitted_sample: float = Field(ge=0.0, le=100.0)
    pattern_interpretation: str = Field(min_length=1, max_length=500)
    evidence_status: Literal["available", "unavailable"]
    representative_messages: list[ClusterRepresentativeMessage]
    frequent_tokens: list[str]
    profile_evidence: list[str]
    source_line_numbers: list[int]


class ClusterIntelligenceResponse(BaseModel):
    status: Literal["available", "unavailable"]
    fitted_sample_count: int | None = Field(default=None, ge=0)
    total_cluster_count: int | None = Field(default=None, ge=0)
    truncated: bool = False
    clusters: list[ClusterInterpretationItem]
    unavailable_reason: str | None = Field(default=None, max_length=200)


class LogIntelligenceFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1, max_length=16)
    rule_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    severity: LogSeverity
    occurrences: int = Field(ge=1)
    relevant_line_numbers: list[int] = Field(max_length=20)
    representative_messages: list[LogRepresentativeMessage] = Field(max_length=3)
    explanation: str = Field(min_length=1, max_length=10_000)
    observed_facts: list[str] = Field(max_length=10)
    possible_causes: list[str] = Field(max_length=10)
    recommended_steps: list[str] = Field(max_length=10)
    evidence_level: EvidenceLevel
    evidence_note: str = Field(min_length=1, max_length=500)
    related_patterns: list[RelatedLogPattern]
    related_cluster_ids: list[int]
    cluster_contexts: list[ClusterLogContext]
    time_concentrations: list[LogTimeBucket]


class LogIntelligenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_status: Literal["available", "unavailable"] = "available"
    source_mode: SourceMode
    source_filename: str | None = Field(default=None, max_length=255)
    experiment_id: str | None = Field(default=None, max_length=36)
    records_analyzed: int = Field(ge=0)
    records_available: int = Field(ge=0)
    error_count: int = Field(ge=0)
    warning_count: int = Field(ge=0)
    recurring_pattern_count: int = Field(ge=0)
    notable_finding_count: int = Field(ge=0)
    findings: list[LogIntelligenceFinding] = Field(max_length=100)
    time_buckets: list[LogTimeBucket] = Field(max_length=10)
    timestamps_available: bool
    records_truncated: bool
    findings_truncated: bool
    unstructured_record_count: int = Field(ge=0)
    format_note: str | None = Field(default=None, max_length=500)
    scope_note: str = Field(min_length=1, max_length=1_000)
    explanation_method: Literal["transparent_rules"]
    advisory_note: str = Field(min_length=1, max_length=500)
    cluster_intelligence: ClusterIntelligenceResponse | None = None
