"""Focused tests for rule-based analysis and its bounded API surface."""

import json

import pytest
from app.api.dependencies import get_experiment_service
from app.main import app
from app.schemas.log_intelligence import LogIntelligenceResponse
from app.services.log_intelligence import (
    MAX_ANALYZED_RECORDS,
    analyze_experiment_explanations,
    analyze_log_text,
    build_cluster_intelligence,
)
from httpx import ASGITransport, AsyncClient

_ANALYZE_URL = "/api/v1/log-intelligence/analyze"
_TIMED_OUT_LOG = (
    "2025-03-01T10:01:02Z ERROR gateway: Connection timed out after 24 ms "
    "for user@example.com API_KEY=private-token\n"
    "2025-03-01T10:02:03Z ERROR gateway: Connection timed out after 31 ms "
    "for user@example.com API_KEY=private-token\n"
    "2025-03-01T10:03:04Z WARN gateway: retry scheduled\n"
)


def test_repeated_timeout_finding_has_cautious_explanation_and_time_buckets() -> None:
    result = LogIntelligenceResponse.model_validate(analyze_log_text(_TIMED_OUT_LOG))

    timeout = next(
        finding for finding in result.findings if finding.rule_id == "connection_timeout"
    )
    assert result.records_analyzed == 3
    assert result.error_count == 2
    assert result.warning_count == 1
    assert result.recurring_pattern_count == 1
    assert timeout.occurrences == 2
    assert timeout.relevant_line_numbers == [1, 2]
    assert "may be having trouble communicating" in timeout.explanation
    assert "root cause" not in timeout.explanation.lower()
    assert result.timestamps_available is True
    assert result.time_buckets[0].error_occurrences == 2
    assert result.time_buckets[0].warning_occurrences == 1


@pytest.mark.parametrize(
    ("text", "rule_id", "cause_fragment"),
    [
        (
            "ERROR Authentication failed for account alice\n" * 2,
            "authentication_failure",
            "Credentials may be expired",
        ),
        (
            "ERROR No space left on device\n" * 2,
            "storage_error",
            "storage capacity",
        ),
        (
            "ERROR Java heap space\n" * 2,
            "memory_pressure",
            "workload may require more memory",
        ),
    ],
)
def test_common_rules_match_the_observed_log_evidence(
    text: str,
    rule_id: str,
    cause_fragment: str,
) -> None:
    result = analyze_log_text(text)
    finding = next(finding for finding in result["findings"] if finding["rule_id"] == rule_id)
    assert finding["occurrences"] == 2
    assert any(cause_fragment in cause for cause in finding["possible_causes"])
    assert finding["evidence_level"] in {"moderate", "strong"}


def test_unknown_patterns_are_described_without_inventing_causes() -> None:
    result = analyze_log_text(
        "ERROR Unrecognized subsystem code XQ-99\nERROR Unrecognized subsystem code XQ-99\n"
    )
    finding = result["findings"][0]

    assert finding["rule_id"] == "unknown"
    assert finding["possible_causes"] == []
    assert "No supported explanation rule" in finding["explanation"]
    assert result["explanation_method"] == "transparent_rules"


def test_hdfs_records_preserve_line_order_and_timestamp_provenance() -> None:
    result = analyze_log_text(
        "250301 100102 17 ERROR dfs.Client: Connection timed out to "
        "10.1.2.3:50010\n"
        "250301 100203 18 ERROR dfs.Client: Connection timed out to "
        "10.1.2.4:50010\n"
    )
    finding = result["findings"][0]

    assert result["records_analyzed"] == 2
    assert finding["relevant_line_numbers"] == [1, 2]
    assert [message["line_number"] for message in finding["representative_messages"]] == [1, 2]
    assert result["timestamps_available"] is True
    assert "250301 10:00" in result["time_buckets"][0]["bucket"]


def test_sensitive_values_are_redacted_from_findings_and_representatives() -> None:
    result = analyze_log_text(
        "ERROR Connection timed out contacting 192.168.10.2 "
        "for user@example.com password=hunter2 API_KEY=private-token\n"
        "ERROR Connection timed out contacting 192.168.10.3 "
        "for user@example.com password=hunter2 API_KEY=private-token\n"
    )
    serialized = json.dumps(result)

    for secret in ("192.168.10.2", "user@example.com", "hunter2", "private-token"):
        assert secret not in serialized
    assert "[EMAIL_REDACTED]" in serialized
    assert "[SECRET_REDACTED]" in serialized


def test_unstructured_logs_are_analyzed_without_a_timestamp() -> None:
    result = analyze_log_text("The scheduler reported a warning about queue depth.")

    assert result["records_analyzed"] == 1
    assert result["warning_count"] == 1
    assert result["timestamps_available"] is False
    assert result["unstructured_record_count"] == 1
    assert result["format_note"] is not None


def test_bracketed_timestamp_and_severity_are_parsed_explicitly() -> None:
    result = analyze_log_text("[2025-03-01T10:01:02Z] [ERROR] gateway: Connection refused\n")
    finding = result["findings"][0]

    assert result["error_count"] == 1
    assert finding["rule_id"] == "connection_timeout"
    assert finding["representative_messages"][0]["severity_source"] == "explicit"
    assert finding["representative_messages"][0]["timestamp"] == "2025-03-01T10:01:02Z"


def test_record_limit_is_bounded_and_reports_truncation() -> None:
    result = analyze_log_text(
        "\n".join(f"INFO event number {index}" for index in range(5)),
        record_limit=2,
    )

    assert result["records_analyzed"] == 2
    assert result["records_available"] == 5
    assert result["records_truncated"] is True
    with pytest.raises(ValueError):
        analyze_log_text("INFO test", record_limit=MAX_ANALYZED_RECORDS + 1)


def test_persisted_experiment_representatives_retain_cluster_context() -> None:
    result = analyze_experiment_explanations(
        "9f3c8d58-a8d1-4eab-86ae-3f5ef1aaf9ad",
        {
            "cluster_profiles": [
                {"cluster_id": 2, "record_count": 250},
                {"cluster_id": 3, "record_count": 100},
            ],
            "representative_records": [
                {
                    "cluster_id": 2,
                    "records": [
                        {
                            "source_line_number": 12,
                            "masked_original_message": "ERROR Authentication failed",
                            "normalized_message": "Authentication failed",
                        },
                        {
                            "source_line_number": 19,
                            "masked_original_message": "ERROR Authentication failed",
                            "normalized_message": "Authentication failed",
                        },
                    ],
                },
                {
                    "cluster_id": 3,
                    "records": [
                        {
                            "source_line_number": 43,
                            "masked_original_message": "ERROR Authentication failed",
                            "normalized_message": "Authentication failed",
                        }
                    ],
                },
            ],
            "noise_summary": {
                "noise_count": 0,
                "representative_records": [],
            },
            "metadata": {"number_of_fit_records": 350},
            "total": 2,
        },
    )
    validated = LogIntelligenceResponse.model_validate(result)
    finding = validated.findings[0]

    assert validated.source_mode == "experiment"
    assert validated.records_analyzed == 3
    assert validated.records_available == 350
    assert finding.occurrences == 3
    assert finding.related_cluster_ids == [2, 3]
    assert "representative records only" in validated.scope_note


@pytest.mark.anyio
async def test_upload_api_rejects_empty_and_unsupported_log_files() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        empty_response = await client.post(
            _ANALYZE_URL,
            content=b"",
            headers={"X-File-Name": "empty.log", "Content-Type": "text/plain"},
        )
        whitespace_response = await client.post(
            _ANALYZE_URL,
            content=b" \r\n",
            headers={"X-File-Name": "empty.log", "Content-Type": "text/plain"},
        )
        invalid_type_response = await client.post(
            _ANALYZE_URL,
            content=b"not an executable",
            headers={"X-File-Name": "payload.exe", "Content-Type": "text/plain"},
        )

    assert empty_response.status_code == 422
    assert empty_response.json()["code"] == "empty_upload"
    assert whitespace_response.status_code == 422
    assert whitespace_response.json()["code"] == "empty_log_file"
    assert invalid_type_response.status_code == 415
    assert invalid_type_response.json()["code"] == "unsupported_log_file_type"


@pytest.mark.anyio
async def test_upload_api_returns_sanitized_bounded_results_and_safe_errors() -> None:
    content = _TIMED_OUT_LOG.encode("utf-8")
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            f"{_ANALYZE_URL}?limit=2",
            content=content,
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "X-File-Name": "diagnostic.log",
            },
        )

    assert response.status_code == 200
    body = response.json()
    serialized = json.dumps(body)
    assert body["source_filename"] == "diagnostic.log"
    assert body["records_analyzed"] == 2
    assert body["records_available"] == 3
    assert body["records_truncated"] is True
    assert "user@example.com" not in serialized
    assert "private-token" not in serialized


@pytest.mark.anyio
async def test_experiment_endpoint_uses_persisted_explanation_data_only(
    experiment_environment,
) -> None:
    explanation_data = {
        "cluster_profiles": [
            {
                "cluster_id": 1,
                "record_count": 40,
                "dominant_event_categories": [{"value": "connection"}],
            }
        ],
        "cluster_text_explanations": [],
        "representative_records": [
            {
                "cluster_id": 1,
                "records": [
                    {
                        "source_line_number": 7,
                        "masked_original_message": "ERROR Connection timed out",
                        "normalized_message": "Connection timed out",
                    },
                    {
                        "source_line_number": 11,
                        "masked_original_message": "ERROR Connection timed out",
                        "normalized_message": "Connection timed out",
                    },
                ],
            }
        ],
        "noise_summary": {"noise_count": 0, "representative_records": []},
        "metadata": {"number_of_fit_records": 40},
        "total": 1,
        "limit": 100,
        "offset": 0,
    }
    service = experiment_environment.service
    experiment_id = "9f3c8d58-a8d1-4eab-86ae-3f5ef1aaf9ad"

    def get_persisted_explanations(requested_id, *, limit, offset):
        assert str(requested_id) == experiment_id
        assert (limit, offset) == (100, 0)
        return explanation_data

    service.get_explanations = get_persisted_explanations

    def get_cluster_summaries(requested_id, *, limit, offset):
        assert str(requested_id) == experiment_id
        assert (limit, offset) == (100, 0)
        return {
            "items": [
                {
                    "cluster_id": 1,
                    "record_count": 40,
                    "percentage": 100.0,
                    "noise": False,
                }
            ],
            "total": 1,
            "sample_count": 40,
        }

    service.get_clusters = get_cluster_summaries
    app.dependency_overrides[get_experiment_service] = lambda: service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get(f"/api/v1/log-intelligence/experiments/{experiment_id}")
    finally:
        app.dependency_overrides.pop(get_experiment_service, None)

    assert response.status_code == 200
    assert response.json()["source_mode"] == "experiment"
    assert response.json()["findings"][0]["related_cluster_ids"] == [1]
    assert response.json()["records_analyzed"] == 2
    cluster = response.json()["cluster_intelligence"]["clusters"][0]
    assert cluster["cluster_id"] == 1
    assert cluster["record_count"] == 40
    assert cluster["share_of_fitted_sample"] == 100
    assert cluster["source_line_numbers"] == [7, 11]
    assert cluster["profile_evidence"] == ["Event category: connection"]


def test_cluster_intelligence_joins_real_evidence_by_cluster_id() -> None:
    cluster_data = {
        "items": [
            {
                "cluster_id": -1,
                "record_count": 1,
                "percentage": 25.0,
                "noise": True,
            },
            {
                "cluster_id": 4,
                "record_count": 3,
                "percentage": 75.0,
                "noise": False,
            },
        ],
        "total": 2,
        "sample_count": 4,
    }
    explanation_data = {
        "cluster_profiles": [
            {
                "cluster_id": 4,
                "record_count": 3,
                "dominant_event_categories": [{"value": "data_transfer"}],
            }
        ],
        "cluster_text_explanations": [
            {
                "cluster_id": 4,
                "frequent_meaningful_tokens": [{"token": "transfer"}],
            }
        ],
        "representative_records": [
            {
                "cluster_id": 4,
                "records": [
                    {
                        "source_line_number": 19,
                        "masked_original_message": "Read block [BLOCK_ID_REDACTED]",
                    }
                ],
            }
        ],
        "noise_summary": {
            "noise_count": 1,
            "dominant_event_categories": [{"value": "warning"}],
            "representative_records": [
                {
                    "source_line_number": 31,
                    "masked_original_message": "WARN retry",
                }
            ],
        },
        "metadata": {"number_of_fit_records": 4},
        "total": 1,
        "limit": 100,
        "offset": 0,
    }

    result = build_cluster_intelligence(cluster_data, explanation_data)

    assert result["status"] == "available"
    assert result["fitted_sample_count"] == 4
    assert [item["cluster_id"] for item in result["clusters"]] == [-1, 4]
    noise, data_transfer = result["clusters"]
    assert (noise["record_count"], noise["share_of_fitted_sample"]) == (1, 25.0)
    assert noise["source_line_numbers"] == [31]
    assert data_transfer["source_line_numbers"] == [19]
    assert data_transfer["profile_evidence"] == ["Event category: data_transfer"]
    assert data_transfer["frequent_tokens"] == ["transfer"]
    assert data_transfer["pattern_interpretation"] == (
        "Observed evidence: Event category: data_transfer."
    )
    assert data_transfer["representative_messages"][0]["message"] == (
        "Read block [BLOCK_ID_REDACTED]"
    )


def test_cluster_intelligence_marks_clusters_without_evidence_unavailable() -> None:
    result = build_cluster_intelligence(
        {
            "items": [
                {
                    "cluster_id": 2,
                    "record_count": 10,
                    "percentage": 100.0,
                    "noise": False,
                }
            ],
            "total": 1,
            "sample_count": 10,
        },
        {
            "cluster_profiles": [{"cluster_id": 2, "record_count": 10}],
            "cluster_text_explanations": [],
            "representative_records": [{"cluster_id": 2, "records": []}],
            "noise_summary": {},
            "metadata": {},
            "total": 1,
            "limit": 100,
            "offset": 0,
        },
    )

    item = result["clusters"][0]
    assert item["evidence_status"] == "unavailable"
    assert item["pattern_interpretation"] == "Pattern not confidently identified."


@pytest.mark.anyio
async def test_upload_api_enforces_the_shared_10_mib_upload_limit() -> None:
    oversized = b"x" * (10 * 1024 * 1024 + 1)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            _ANALYZE_URL,
            content=oversized,
            headers={
                "Content-Type": "text/plain",
                "X-File-Name": "large.log",
            },
        )

    assert response.status_code == 413
    assert response.json()["code"] == "upload_too_large"
