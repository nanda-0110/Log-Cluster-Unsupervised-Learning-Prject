"""Bounded rule-based analysis of diagnostic logs and experiment representatives."""

from __future__ import annotations

import hashlib
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from log_cluster.analytics.cluster_explainability import mask_sensitive_text
from log_cluster.parsing.hdfs import ParsedHdfsRecord, parse_hdfs_line
from log_cluster.preprocessing.normalization import normalize_message

from app.services.privacy_scanner import (
    PRIVACY_CATEGORIES,
    redact_log_text,
    scan_log_text,
)

LogSeverity = Literal["error", "warning", "info", "debug", "unknown"]
SeveritySource = Literal["explicit", "message_text", "unknown"]
SourceMode = Literal["upload", "experiment"]

MAX_ANALYZED_RECORDS = 10_000
MAX_FINDINGS = 100
MAX_REPRESENTATIVES = 3
MAX_RELEVANT_LINES = 20
MAX_PATTERN_LENGTH = 512
MAX_MESSAGE_LENGTH = 1_000
MAX_EXPERIMENT_CLUSTERS = 100

_LEVELS = "TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|ERR|FATAL|CRITICAL"
_LEVEL_PREFIX_RE = re.compile(
    rf"^\s*(?:\[(?P<bracket>{_LEVELS})\]|(?P<bare>{_LEVELS})\b)"
    r"\s*(?::|-)?\s*(?P<body>.*)$",
    re.IGNORECASE,
)
_TIMESTAMP_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"
    r"|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\b",
    re.IGNORECASE,
)
_ERROR_TEXT_RE = re.compile(
    r"\b(?:error|exception|failed|failure|fatal|timeout|timed out|"
    r"out of memory|no space left)\b",
    re.IGNORECASE,
)
_WARNING_TEXT_RE = re.compile(r"\bwarn(?:ing)?\b", re.IGNORECASE)
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_LONG_HEX_RE = re.compile(r"\b[0-9a-f]{16,}\b", re.IGNORECASE)
_LONG_NUMBER_RE = re.compile(r"\b\d{4,}\b")
_DURATION_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:ms|msec|milliseconds?|seconds?|secs?|minutes?)\b",
    re.IGNORECASE,
)

_RULES: tuple[
    tuple[str, re.Pattern[str], str, str, tuple[str, ...], tuple[str, ...]],
    ...,
] = (
    (
        "connection_timeout",
        re.compile(
            r"\b(?:connection|connect|socket|read)\s+(?:timed?\s*out|timeout|"
            r"refused|reset)\b|\btimeout\b",
            re.IGNORECASE,
        ),
        "Repeated connection timeouts",
        (
            "The messages repeatedly describe a connection or timeout failure. "
            "The application may be having trouble communicating with a remote "
            "service, but the log alone does not establish why."
        ),
        (
            "The remote service may be unavailable or responding slowly.",
            "Network routing, firewall rules, or connection limits may be contributing.",
            "A recent configuration or workload change may have affected communication.",
        ),
        (
            "Compare the event times with the remote service's availability and logs.",
            "Check whether the same failures affect other hosts or dependent services.",
            "Review recent network, endpoint, and timeout configuration changes.",
        ),
    ),
    (
        "authentication_failure",
        re.compile(
            r"\b(?:authentication failed|failed to authenticate|"
            r"invalid credentials|login failed|authentication error|"
            r"unauthorized|access denied)\b",
            re.IGNORECASE,
        ),
        "Repeated authentication failures",
        (
            "The messages show repeated authentication or access failures. "
            "They do not identify whether the credentials, configuration, or "
            "identity service is responsible."
        ),
        (
            "Credentials may be expired or configured incorrectly.",
            "The identity provider or authentication service may be unavailable.",
            "Permissions or time synchronization may differ between systems.",
        ),
        (
            "Check the identity provider's status and corresponding authentication logs.",
            "Review recent credential rotation and authentication configuration changes.",
            "Compare timestamps and affected services without copying credential values.",
        ),
    ),
    (
        "storage_error",
        re.compile(
            r"\b(?:no space left|disk full|disk i/?o error|input/output error|"
            r"read.only file system|filesystem is full|disk quota|quota exceeded|"
            r"storage operation failed)\b",
            re.IGNORECASE,
        ),
        "Repeated disk or storage errors",
        (
            "The messages report storage-related failures. They do not establish "
            "whether capacity, permissions, a filesystem, or a storage service "
            "is the underlying cause."
        ),
        (
            "Available storage capacity or inodes may be low.",
            "A filesystem may be read-only or experiencing I/O problems.",
            "A storage quota or remote storage service may be limiting writes.",
        ),
        (
            "Review storage capacity, inode, quota, and I/O health metrics for the event times.",
            "Check mount state, filesystem alerts, and storage-service logs.",
            "Compare affected hosts and operations before changing storage settings.",
        ),
    ),
    (
        "memory_pressure",
        re.compile(
            r"\b(?:outofmemory(?:error)?|out of memory|java heap space|"
            r"cannot allocate memory|allocation failed|oomkilled|"
            r"memory pressure)\b",
            re.IGNORECASE,
        ),
        "Repeated memory or allocation errors",
        (
            "The messages report memory pressure or allocation failures. "
            "They do not prove a memory leak or identify which process or limit "
            "is responsible."
        ),
        (
            "The workload may require more memory than is currently available.",
            "A configured process or container memory limit may be restrictive.",
            "A workload change or allocation pattern may have increased demand.",
        ),
        (
            "Compare memory usage and allocation metrics with the event timestamps.",
            "Review process and container limits alongside the affected workload.",
            "Check whether the pattern is isolated to one host, service, or operation.",
        ),
    ),
)

_SEVERITY_RANK: dict[LogSeverity, int] = {
    "unknown": 0,
    "debug": 1,
    "info": 2,
    "warning": 3,
    "error": 4,
}
_LEVEL_SEVERITY: dict[str, LogSeverity] = {
    "TRACE": "debug",
    "DEBUG": "debug",
    "INFO": "info",
    "NOTICE": "info",
    "WARN": "warning",
    "WARNING": "warning",
    "ERROR": "error",
    "ERR": "error",
    "FATAL": "error",
    "CRITICAL": "error",
}


@dataclass(frozen=True, slots=True)
class _LogRecord:
    line_number: int
    severity: LogSeverity
    severity_source: SeveritySource
    timestamp: str | None
    message: str
    pattern: str
    cluster_id: int | None = None
    cluster_record_count: int | None = None


@dataclass(slots=True)
class _PatternGroup:
    pattern: str
    records: list[_LogRecord] = field(default_factory=list)


def sanitize_log_text(value: str) -> str:
    """Mask known identifiers and supported privacy patterns before returning text."""
    masked_identifiers = mask_sensitive_text(value)
    matches = scan_log_text(masked_identifiers)
    return redact_log_text(masked_identifiers, matches, set(PRIVACY_CATEGORIES))


def sanitize_cluster_explanation_data(
    explanation_data: dict[str, Any],
) -> dict[str, Any]:
    """Return a bounded cluster explanation page with sensitive text masked."""
    required_keys = (
        "cluster_profiles",
        "cluster_text_explanations",
        "representative_records",
        "noise_summary",
        "metadata",
        "total",
        "limit",
        "offset",
    )
    if any(key not in explanation_data for key in required_keys):
        raise ValueError("Cluster explanation page is missing required fields.")
    if (
        not isinstance(explanation_data["cluster_profiles"], list)
        or not isinstance(explanation_data["cluster_text_explanations"], list)
        or not isinstance(explanation_data["representative_records"], list)
        or not isinstance(explanation_data["noise_summary"], dict)
        or not isinstance(explanation_data["metadata"], dict)
    ):
        raise TypeError("Cluster explanation page has invalid section types.")
    return {key: _sanitize_cluster_artifact_value(explanation_data[key]) for key in required_keys}


def _sanitize_cluster_artifact_value(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_log_text(value)[:MAX_MESSAGE_LENGTH]
    if isinstance(value, dict):
        return {key: _sanitize_cluster_artifact_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize_cluster_artifact_value(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise TypeError("Cluster explanation artifact contains an unsupported value.")


def build_cluster_intelligence(
    cluster_data: dict[str, Any],
    explanation_data: dict[str, Any],
) -> dict[str, Any]:
    """Join verified cluster summaries with their persisted evidence by cluster ID."""
    items = cluster_data.get("items")
    sample_count = cluster_data.get("sample_count")
    total_cluster_count = cluster_data.get("total")
    if (
        not isinstance(items, list)
        or not isinstance(sample_count, int)
        or isinstance(sample_count, bool)
        or sample_count < 0
        or not isinstance(total_cluster_count, int)
        or isinstance(total_cluster_count, bool)
        or total_cluster_count < 0
    ):
        raise TypeError("Cluster summary page has invalid fields.")

    safe_explanations = sanitize_cluster_explanation_data(explanation_data)
    profiles = _explanation_entries_by_cluster(safe_explanations["cluster_profiles"])
    text_explanations = _explanation_entries_by_cluster(
        safe_explanations["cluster_text_explanations"]
    )
    representative_groups = _explanation_entries_by_cluster(
        safe_explanations["representative_records"]
    )
    noise_summary = safe_explanations["noise_summary"]
    clusters = []

    for cluster in items:
        if not isinstance(cluster, dict):
            raise TypeError("Cluster summary contains an invalid entry.")
        cluster_id = cluster.get("cluster_id")
        record_count = cluster.get("record_count")
        share = cluster.get("percentage")
        if (
            not isinstance(cluster_id, int)
            or isinstance(cluster_id, bool)
            or not isinstance(record_count, int)
            or isinstance(record_count, bool)
            or record_count < 0
            or not isinstance(share, (int, float))
            or isinstance(share, bool)
        ):
            raise TypeError("Cluster summary entry has invalid fields.")

        profile = noise_summary if cluster_id == -1 else profiles.get(cluster_id)
        text = text_explanations.get(cluster_id)
        if cluster_id == -1:
            representative_records = noise_summary.get("representative_records", [])
        else:
            representative_group = representative_groups.get(cluster_id, {})
            representative_records = representative_group.get("records", [])
        if not isinstance(representative_records, list):
            representative_records = []

        profile_evidence = _cluster_profile_evidence(profile)
        frequent_tokens = _cluster_frequent_tokens(profile, text)
        representative_messages, source_line_numbers = _cluster_representatives(
            representative_records,
            text,
        )
        description = _cluster_pattern_description(
            profile,
            text,
            profile_evidence,
            frequent_tokens,
            representative_messages,
        )
        has_evidence = bool(profile_evidence or frequent_tokens or representative_messages)
        clusters.append(
            {
                "cluster_id": cluster_id,
                "record_count": record_count,
                "share_of_fitted_sample": float(share),
                "pattern_interpretation": description,
                "evidence_status": "available" if has_evidence else "unavailable",
                "representative_messages": representative_messages,
                "frequent_tokens": frequent_tokens,
                "profile_evidence": profile_evidence,
                "source_line_numbers": source_line_numbers,
            }
        )

    return {
        "status": "available",
        "fitted_sample_count": sample_count,
        "total_cluster_count": total_cluster_count,
        "truncated": total_cluster_count > len(items),
        "clusters": clusters,
        "unavailable_reason": None,
    }


def _explanation_entries_by_cluster(entries: list[Any]) -> dict[int, dict[str, Any]]:
    return {
        entry["cluster_id"]: entry
        for entry in entries
        if isinstance(entry, dict)
        and isinstance(entry.get("cluster_id"), int)
        and not isinstance(entry.get("cluster_id"), bool)
    }


def _ranked_evidence_values(value: Any, keys: tuple[str, ...]) -> list[str]:
    if not isinstance(value, list):
        return []
    values = []
    for entry in value:
        if isinstance(entry, str):
            candidate = entry
        elif isinstance(entry, dict):
            candidate = next(
                (
                    entry[key]
                    for key in keys
                    if isinstance(entry.get(key), str) and entry[key].strip()
                ),
                None,
            )
        else:
            candidate = None
        if isinstance(candidate, str) and candidate.strip():
            values.append(candidate.strip())
    return values


def _cluster_profile_evidence(profile: Any) -> list[str]:
    if not isinstance(profile, dict):
        return []
    evidence = []
    for key, label in (
        ("dominant_event_categories", "Event category"),
        ("dominant_recognized_operations", "Operation"),
        ("dominant_severity_levels", "Severity"),
        ("dominant_loggers", "Logger"),
    ):
        evidence.extend(
            f"{label}: {value}"
            for value in _ranked_evidence_values(profile.get(key), ("value",))[:3]
        )
    return evidence


def _cluster_frequent_tokens(profile: Any, text: Any) -> list[str]:
    candidates = []
    for source in (profile, text):
        if not isinstance(source, dict):
            continue
        for key, value_key in (
            ("frequent_meaningful_tokens", "token"),
            ("important_tfidf_terms", "term"),
            ("top_terms", "term"),
        ):
            candidates.extend(_ranked_evidence_values(source.get(key), (value_key, "value")))
    return list(dict.fromkeys(candidates))[:8]


def _cluster_representatives(
    records: list[Any],
    text: Any,
) -> tuple[list[dict[str, Any]], list[int]]:
    messages = []
    source_lines = []
    seen_messages: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            continue
        source_line_number = record.get("source_line_number")
        if (
            isinstance(source_line_number, int)
            and not isinstance(source_line_number, bool)
            and source_line_number > 0
        ):
            source_lines.append(source_line_number)
        message = next(
            (
                record[key]
                for key in ("masked_original_message", "normalized_message")
                if isinstance(record.get(key), str) and record[key].strip()
            ),
            None,
        )
        if isinstance(message, str) and message not in seen_messages:
            messages.append(
                {
                    "source_line_number": (
                        source_line_number
                        if isinstance(source_line_number, int)
                        and not isinstance(source_line_number, bool)
                        and source_line_number > 0
                        else None
                    ),
                    "message": message[:MAX_MESSAGE_LENGTH],
                }
            )
            seen_messages.add(message)
        if len(messages) == MAX_REPRESENTATIVES:
            break

    if isinstance(text, dict):
        for message in _ranked_evidence_values(
            text.get("representative_normalized_messages"),
            (),
        ):
            if message not in seen_messages and len(messages) < MAX_REPRESENTATIVES:
                messages.append(
                    {"source_line_number": None, "message": message[:MAX_MESSAGE_LENGTH]}
                )
                seen_messages.add(message)

    return messages, sorted(set(source_lines))


def _cluster_pattern_description(
    profile: Any,
    text: Any,
    profile_evidence: list[str],
    frequent_tokens: list[str],
    representative_messages: list[dict[str, Any]],
) -> str:
    for source in (profile, text):
        if isinstance(source, dict):
            for key in ("summary", "profile_summary", "interpretation"):
                summary = source.get(key)
                if isinstance(summary, str) and summary.strip():
                    return summary.strip()[:500]
    if profile_evidence:
        return "Observed evidence: " + "; ".join(profile_evidence[:4]) + "."
    if frequent_tokens:
        return "Frequent terms: " + ", ".join(frequent_tokens[:5]) + "."
    if representative_messages:
        return "Representative message: " + representative_messages[0]["message"][:400]
    return "Pattern not confidently identified."


def analyze_log_text(
    text: str,
    *,
    record_limit: int = MAX_ANALYZED_RECORDS,
    source_filename: str | None = None,
) -> dict[str, Any]:
    """Analyze a bounded prefix of non-empty records without persisting input."""
    _validate_record_limit(record_limit)
    records, records_available, records_truncated, unstructured_count = _records_from_text(
        text, record_limit
    )
    return _build_analysis(
        records,
        source_mode="upload",
        source_filename=source_filename,
        records_available=records_available,
        records_truncated=records_truncated,
        unstructured_record_count=unstructured_count,
        scope_note=(f"At most {record_limit:,} non-empty log records are analyzed per upload."),
    )


def analyze_experiment_explanations(
    experiment_id: str,
    explanation_data: dict[str, Any],
    *,
    cluster_limit: int = MAX_EXPERIMENT_CLUSTERS,
) -> dict[str, Any]:
    """Explain persisted representative records while retaining cluster links."""
    records: list[_LogRecord] = []
    cluster_counts: dict[int, int] = {}
    profiles = explanation_data.get("cluster_profiles")
    if isinstance(profiles, list):
        for profile in profiles[:cluster_limit]:
            if not isinstance(profile, dict):
                continue
            cluster_id = profile.get("cluster_id")
            record_count = profile.get("record_count")
            if (
                isinstance(cluster_id, int)
                and not isinstance(cluster_id, bool)
                and isinstance(record_count, int)
                and not isinstance(record_count, bool)
                and record_count >= 0
            ):
                cluster_counts[cluster_id] = record_count

    representative_groups = explanation_data.get("representative_records")
    if isinstance(representative_groups, list):
        for group in representative_groups[:cluster_limit]:
            if not isinstance(group, dict):
                continue
            cluster_id = group.get("cluster_id")
            if not isinstance(cluster_id, int) or isinstance(cluster_id, bool):
                continue
            raw_records = group.get("records")
            if not isinstance(raw_records, list):
                continue
            records.extend(
                _experiment_record(record, cluster_id, cluster_counts.get(cluster_id))
                for record in raw_records
                if isinstance(record, dict)
            )

    noise = explanation_data.get("noise_summary")
    if isinstance(noise, dict):
        noise_count = noise.get("noise_count")
        if isinstance(noise_count, int) and not isinstance(noise_count, bool):
            cluster_counts[-1] = max(noise_count, 0)
        noise_records = noise.get("representative_records")
        if isinstance(noise_records, list):
            records.extend(
                _experiment_record(record, -1, cluster_counts.get(-1))
                for record in noise_records
                if isinstance(record, dict)
            )

    metadata = explanation_data.get("metadata")
    source_record_count = (
        metadata.get("number_of_fit_records") if isinstance(metadata, dict) else None
    )
    if (
        not isinstance(source_record_count, int)
        or isinstance(source_record_count, bool)
        or source_record_count < 0
    ):
        source_record_count = sum(cluster_counts.values())

    total_clusters = explanation_data.get("total")
    clusters_truncated = isinstance(total_clusters, int) and total_clusters > cluster_limit
    return _build_analysis(
        records,
        source_mode="experiment",
        experiment_id=experiment_id,
        records_available=source_record_count,
        records_truncated=clusters_truncated,
        unstructured_record_count=sum(record.severity_source == "unknown" for record in records),
        scope_note=(
            "Existing experiment analysis uses persisted representative records only. "
            "Occurrence counts refer to those analyzed representatives, not every "
            "record in each cluster. No clustering is rerun."
        ),
        cluster_counts=cluster_counts,
        timestamps_available=False,
    )


def _validate_record_limit(record_limit: int) -> None:
    if (
        not isinstance(record_limit, int)
        or isinstance(record_limit, bool)
        or not 1 <= record_limit <= MAX_ANALYZED_RECORDS
    ):
        raise ValueError(f"Analysis record limit must be between 1 and {MAX_ANALYZED_RECORDS}.")


def _records_from_text(
    text: str,
    record_limit: int,
) -> tuple[list[_LogRecord], int, bool, int]:
    matches = scan_log_text(text)
    sanitized_text = redact_log_text(text, matches, set(PRIVACY_CATEGORIES))
    records: list[_LogRecord] = []
    records_available = 0
    unstructured_count = 0

    for line_number, (raw_line, safe_line) in enumerate(
        zip(
            io.StringIO(text, newline=None),
            io.StringIO(sanitized_text, newline=None),
            strict=True,
        ),
        start=1,
    ):
        raw_line = raw_line.rstrip("\r\n")
        safe_line = safe_line.rstrip("\r\n")
        if not raw_line.strip():
            continue
        records_available += 1
        if len(records) >= record_limit:
            continue

        record, structured = _record_from_line(safe_line, line_number)
        records.append(record)
        if not structured:
            unstructured_count += 1
    return records, records_available, records_available > record_limit, unstructured_count


def _record_from_line(line: str, line_number: int) -> tuple[_LogRecord, bool]:
    parsed = parse_hdfs_line(line.encode("utf-8"), line_number)
    if isinstance(parsed, ParsedHdfsRecord):
        severity = _level_severity(parsed.severity)
        return (
            _make_record(
                line_number,
                severity,
                "explicit",
                parsed.timestamp_text,
                parsed.message,
            ),
            True,
        )

    timestamp, message = _strip_timestamp(line)
    level_match = _LEVEL_PREFIX_RE.match(message)
    if level_match is not None:
        level = level_match.group("bracket") or level_match.group("bare") or ""
        return (
            _make_record(
                line_number,
                _level_severity(level),
                "explicit",
                timestamp,
                level_match.group("body"),
            ),
            True,
        )

    inferred_severity, severity_source = _infer_message_severity(message)
    return (
        _make_record(
            line_number,
            inferred_severity,
            severity_source,
            timestamp,
            message,
        ),
        timestamp is not None,
    )


def _make_record(
    line_number: int,
    severity: LogSeverity,
    severity_source: SeveritySource,
    timestamp: str | None,
    message: str,
    *,
    cluster_id: int | None = None,
    cluster_record_count: int | None = None,
) -> _LogRecord:
    safe_message = sanitize_log_text(message).strip()
    normalized = normalize_message(safe_message).normalized_message
    normalized = _UUID_RE.sub("<ID>", normalized)
    normalized = _LONG_HEX_RE.sub("<ID>", normalized)
    normalized = _DURATION_RE.sub("<DURATION>", normalized)
    normalized = _LONG_NUMBER_RE.sub("<NUMBER>", normalized)
    normalized = " ".join(normalized.split())
    return _LogRecord(
        line_number=line_number,
        severity=severity,
        severity_source=severity_source,
        timestamp=timestamp,
        message=safe_message[:MAX_MESSAGE_LENGTH],
        pattern=normalized[:MAX_PATTERN_LENGTH].casefold(),
        cluster_id=cluster_id,
        cluster_record_count=cluster_record_count,
    )


def _experiment_record(
    record: dict[str, Any],
    cluster_id: int,
    cluster_record_count: int | None,
) -> _LogRecord:
    line_number = record.get("source_line_number")
    if not isinstance(line_number, int) or isinstance(line_number, bool) or line_number < 1:
        line_number = 1
    message = record.get("masked_original_message")
    if not isinstance(message, str):
        message = record.get("normalized_message")
    if not isinstance(message, str):
        message = "Representative log message unavailable."
    safe_message = sanitize_log_text(message)
    severity, source = _infer_message_severity(safe_message)
    return _make_record(
        line_number,
        severity,
        source,
        None,
        safe_message,
        cluster_id=cluster_id,
        cluster_record_count=cluster_record_count,
    )


def _strip_timestamp(line: str) -> tuple[str | None, str]:
    match = _TIMESTAMP_RE.search(line[:256])
    if match is None:
        return None, line.strip()
    timestamp = match.group(0).strip("[]")
    prefix = line[: match.start()].rstrip()
    suffix = line[match.end() :].lstrip()
    if prefix.endswith("["):
        prefix = prefix[:-1].rstrip()
    if suffix.startswith("]"):
        suffix = suffix[1:].lstrip()
    remainder = " ".join(part for part in (prefix, suffix) if part)
    return timestamp, remainder


def _level_severity(level: str) -> LogSeverity:
    return _LEVEL_SEVERITY.get(level.upper(), "unknown")


def _infer_message_severity(
    message: str,
) -> tuple[LogSeverity, SeveritySource]:
    if _ERROR_TEXT_RE.search(message):
        return "error", "message_text"
    if _WARNING_TEXT_RE.search(message):
        return "warning", "message_text"
    return "unknown", "unknown"


def _classify_pattern(
    pattern: str,
) -> tuple[str, str, str, tuple[str, ...], tuple[str, ...]]:
    for rule_id, matcher, title, explanation, causes, steps in _RULES:
        if matcher.search(pattern):
            return rule_id, title, explanation, causes, steps
    return "unknown", "", "", (), ()


def _build_analysis(
    records: list[_LogRecord],
    *,
    source_mode: SourceMode,
    records_available: int,
    records_truncated: bool,
    unstructured_record_count: int,
    scope_note: str,
    source_filename: str | None = None,
    experiment_id: str | None = None,
    cluster_counts: dict[int, int] | None = None,
    timestamps_available: bool | None = None,
) -> dict[str, Any]:
    groups: dict[str, _PatternGroup] = {}
    for record in records:
        if not record.pattern:
            continue
        group = groups.setdefault(
            record.pattern,
            _PatternGroup(pattern=record.pattern),
        )
        group.records.append(record)

    recurring_groups = [group for group in groups.values() if len(group.records) >= 2]
    notable_groups = [
        group
        for group in groups.values()
        if len(group.records) >= 2
        or any(record.severity in {"error", "warning"} for record in group.records)
    ]
    notable_groups.sort(key=_group_sort_key)
    finding_rows = [
        _finding_payload(group, cluster_counts or {}) for group in notable_groups[:MAX_FINDINGS]
    ]

    rule_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for finding in finding_rows:
        rule_groups[finding["rule_id"]].append(finding)
    for finding in finding_rows:
        finding["related_patterns"] = [
            {
                "finding_id": other["finding_id"],
                "title": other["title"],
            }
            for other in rule_groups[finding["rule_id"]]
            if other["finding_id"] != finding["finding_id"]
        ]

    time_buckets = _time_bucket_summary(records)
    has_timestamps = (
        any(record.timestamp is not None for record in records)
        if timestamps_available is None
        else timestamps_available
    )
    structured_count = len(records) - unstructured_record_count
    if structured_count == 0 and records:
        format_note = (
            "No recognized timestamps or severity labels were present. "
            "Text patterns were still analyzed."
        )
    elif unstructured_record_count:
        format_note = (
            f"{unstructured_record_count:,} analyzed record(s) had no recognized "
            "timestamp or severity label; they were treated as unstructured text."
        )
    else:
        format_note = None

    error_count = sum(record.severity == "error" for record in records)
    warning_count = sum(record.severity == "warning" for record in records)
    return {
        "source_mode": source_mode,
        "source_filename": source_filename,
        "experiment_id": experiment_id,
        "records_analyzed": len(records),
        "records_available": records_available,
        "error_count": error_count,
        "warning_count": warning_count,
        "recurring_pattern_count": len(recurring_groups),
        "notable_finding_count": len(notable_groups),
        "findings": finding_rows,
        "time_buckets": time_buckets,
        "timestamps_available": has_timestamps,
        "records_truncated": records_truncated,
        "findings_truncated": len(notable_groups) > MAX_FINDINGS,
        "unstructured_record_count": unstructured_record_count,
        "format_note": format_note,
        "scope_note": scope_note,
        "explanation_method": "transparent_rules",
        "advisory_note": (
            "Rule-based guidance is advisory, not an LLM-generated diagnosis or "
            "confirmed root cause. Review the evidence before taking action."
        ),
    }


def _group_sort_key(group: _PatternGroup) -> tuple[int, int, int]:
    severity = max(
        (record.severity for record in group.records),
        key=_SEVERITY_RANK.__getitem__,
    )
    return (-_SEVERITY_RANK[severity], -len(group.records), group.records[0].line_number)


def _finding_payload(
    group: _PatternGroup,
    cluster_counts: dict[int, int],
) -> dict[str, Any]:
    records = group.records
    severity = max(
        (record.severity for record in records),
        key=_SEVERITY_RANK.__getitem__,
    )
    rule_id, title, explanation, possible_causes, recommended_steps = _classify_pattern(
        group.pattern
    )
    if not title:
        if len(records) >= 2:
            title = "Recurring log pattern"
            explanation = (
                f"The same normalized log message pattern appeared {len(records)} "
                "times. No supported explanation rule matches this pattern, so the "
                "underlying cause is unknown."
            )
        else:
            title = "Error message observed" if severity == "error" else "Warning message observed"
            explanation = (
                "This message was classified from its explicit severity or wording. "
                "The available evidence is insufficient to identify a specific cause."
            )
        possible_causes = ()
        recommended_steps = (
            "Compare the event with nearby log records and the affected service's status.",
            "Check whether the same pattern appears on other hosts or around the same time.",
            "Review relevant service documentation and recent configuration changes.",
        )

    identifier = hashlib.sha256(group.pattern.encode("utf-8")).hexdigest()[:16]
    source_counts = Counter(record.severity_source for record in records)
    if len(records) >= 5 and source_counts["explicit"] > 0:
        evidence_level = "strong"
    elif len(records) >= 2 or source_counts["explicit"] > 0:
        evidence_level = "moderate"
    else:
        evidence_level = "limited"

    line_numbers = [record.line_number for record in records]
    observed_facts = [
        f"Observed {len(records)} occurrence(s) of the same normalized message pattern.",
        f"Severity classification for this pattern: {severity}.",
        f"Relevant source line(s): {', '.join(map(str, line_numbers[:MAX_RELEVANT_LINES]))}.",
    ]
    explicit_count = source_counts["explicit"]
    if explicit_count:
        observed_facts.append(f"{explicit_count} occurrence(s) had an explicit severity label.")
    else:
        observed_facts.append("Severity was inferred from message wording or remains unknown.")

    representative_messages: list[dict[str, Any]] = []
    seen_messages: set[tuple[str, str | None]] = set()
    for record in records:
        unique_key = (record.message, record.timestamp)
        if unique_key in seen_messages:
            continue
        seen_messages.add(unique_key)
        representative_messages.append(
            {
                "line_number": record.line_number,
                "severity": record.severity,
                "severity_source": record.severity_source,
                "timestamp": record.timestamp,
                "message": record.message,
            }
        )
        if len(representative_messages) >= MAX_REPRESENTATIVES:
            break

    cluster_contexts = [
        {
            "cluster_id": cluster_id,
            "record_count": cluster_counts.get(cluster_id, 0),
        }
        for cluster_id in sorted(
            {record.cluster_id for record in records if record.cluster_id is not None}
        )
    ]
    related_cluster_ids = [context["cluster_id"] for context in cluster_contexts]
    cluster_line = (
        " This pattern was observed among persisted representatives for the listed "
        "clusters; it is not assumed to describe every record in those clusters."
        if cluster_contexts
        else ""
    )
    time_concentrations = _time_bucket_summary(records)
    return {
        "finding_id": identifier,
        "rule_id": rule_id,
        "title": title,
        "severity": severity,
        "occurrences": len(records),
        "relevant_line_numbers": line_numbers[:MAX_RELEVANT_LINES],
        "representative_messages": representative_messages,
        "explanation": f"{explanation}{cluster_line}",
        "observed_facts": observed_facts,
        "possible_causes": list(possible_causes),
        "recommended_steps": list(recommended_steps),
        "evidence_level": evidence_level,
        "evidence_note": (
            "Evidence level reflects observed frequency and explicit labels, not "
            "confidence in a root cause."
        ),
        "related_patterns": [],
        "related_cluster_ids": related_cluster_ids,
        "cluster_contexts": cluster_contexts,
        "time_concentrations": time_concentrations,
    }


def _time_bucket_summary(records: list[_LogRecord]) -> list[dict[str, Any]]:
    buckets: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        if record.timestamp is None:
            continue
        bucket = _hour_bucket(record.timestamp)
        if bucket is None:
            continue
        buckets[bucket]["occurrences"] += 1
        if record.severity == "error":
            buckets[bucket]["errors"] += 1
        elif record.severity == "warning":
            buckets[bucket]["warnings"] += 1

    ranked = sorted(
        buckets.items(),
        key=lambda item: (
            -item[1]["errors"],
            -item[1]["occurrences"],
            item[0],
        ),
    )
    return [
        {
            "bucket": bucket,
            "occurrences": counts["occurrences"],
            "error_occurrences": counts["errors"],
            "warning_occurrences": counts["warnings"],
        }
        for bucket, counts in ranked[:10]
    ]


def _hour_bucket(timestamp: str) -> str | None:
    hdfs_match = re.fullmatch(r"(?P<date>\d{6}) (?P<time>\d{6})", timestamp)
    if hdfs_match:
        return (
            f"{hdfs_match.group('date')} {hdfs_match.group('time')[:2]}:00 "
            "(year/timezone unspecified)"
        )

    syslog_match = re.fullmatch(
        r"(?P<month>[A-Za-z]{3}) (?P<day>\d{1,2}) (?P<time>\d{2}):\d{2}:\d{2}",
        timestamp,
    )
    if syslog_match:
        return (
            f"{syslog_match.group('month')} {int(syslog_match.group('day')):02d} "
            f"{syslog_match.group('time')}:00 (year unspecified)"
        )

    normalized = timestamp.replace(",", ".")
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    bucket = parsed.strftime("%Y-%m-%dT%H:00")
    if parsed.tzinfo is None:
        return f"{bucket} (timezone unspecified)"
    return f"{bucket}{parsed.strftime('%z')[:3]}:{parsed.strftime('%z')[3:]}"
