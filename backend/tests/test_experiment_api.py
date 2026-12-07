"""API contracts and artifact-safety checks using synthetic experiments."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from app import main
from app.api.dependencies import get_experiment_service
from app.main import app
from app.services.experiments import ExperimentCommand, ExperimentSnapshot
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient, Response

from tests.conftest import ExperimentTestEnvironment


@pytest.mark.anyio
async def test_experiment_api_workflow_and_pagination(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    app.dependency_overrides[get_experiment_service] = lambda: environment.service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            representation_response = await client.get("/api/v1/representations")
            assert representation_response.status_code == 200
            assert representation_response.json()[0]["representation_id"] == (
                "tfidf_reference_pca_100"
            )
            assert representation_response.json()[0]["method"] == "PCA"
            assert representation_response.json()[0]["component_count"] == 100
            assert representation_response.json()[0]["original_feature_count"] == 14_068
            assert representation_response.json()[0]["feature_count"] == 100
            assert "artifact_path" not in json.dumps(representation_response.json())

            create_response = await client.post(
                "/api/v1/experiments",
                headers={"Idempotency-Key": "api-workflow-1"},
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "component_count": 100,
                    "sample_size": 6,
                    "sampling_seed": 42,
                    "evaluation_seed": 42,
                    "parameters": {
                        "n_clusters": 2,
                        "random_state": 42,
                        "n_init": 2,
                    },
                },
            )
            assert create_response.status_code == 202
            experiment_id = create_response.json()["id"]

            status_response = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            for _ in range(100):
                if status_response.json()["status"] not in {"queued", "running"}:
                    break
                await asyncio.sleep(0.02)
                status_response = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            assert status_response.json()["status"] == "completed"

            metric_response = await client.get(f"/api/v1/experiments/{experiment_id}/metrics")
            assert metric_response.status_code == 200
            assert metric_response.json()["cluster_count"] == 2
            assert metric_response.json()["sample_count"] == 6

            cluster_response = await client.get(
                f"/api/v1/experiments/{experiment_id}/clusters?limit=1&offset=0"
            )
            assert cluster_response.status_code == 200
            assert len(cluster_response.json()["items"]) == 1
            assert cluster_response.json()["total"] == 2

            visualization_response = await client.get(
                f"/api/v1/experiments/{experiment_id}/visualization?limit=3"
            )
            assert visualization_response.status_code == 200
            visualization = visualization_response.json()
            assert visualization["method"] == "PCA"
            assert visualization["sample_count"] == 6
            assert visualization["displayed_count"] == 3
            assert {point["cluster_id"] for point in visualization["points"]} == {0, 1}
            assert all(isinstance(point["record_id"], int) for point in visualization["points"])

            explanation_response = await client.get(
                f"/api/v1/experiments/{experiment_id}/explanations?limit=1"
            )
            assert explanation_response.status_code == 200
            explanation_json = json.dumps(explanation_response.json())
            assert "artifact_path" not in explanation_json
            assert "blk_123" not in explanation_json
            assert "10.1.2.3" not in explanation_json

            full_cluster_summary = await client.get(
                f"/api/v1/experiments/{experiment_id}/clusters?limit=100"
            )
            assert full_cluster_summary.status_code == 200
            persisted_explanations = environment.service.get_explanations(
                UUID(experiment_id),
                limit=100,
                offset=0,
            )
            cluster_intelligence_response = await client.get(
                f"/api/v1/log-intelligence/experiments/{experiment_id}"
            )
            assert cluster_intelligence_response.status_code == 200
            cluster_intelligence_body = cluster_intelligence_response.json()
            assert cluster_intelligence_body["analysis_status"] == "available"
            intelligence = cluster_intelligence_body["cluster_intelligence"]
            assert intelligence["status"] == "available"
            assert intelligence["fitted_sample_count"] == 6
            assert {cluster["cluster_id"] for cluster in intelligence["clusters"]} == {
                cluster["cluster_id"] for cluster in full_cluster_summary.json()["items"]
            }

            explanation_records = {
                group["cluster_id"]: group["records"]
                for group in persisted_explanations["representative_records"]
            }
            profiles_by_cluster = {
                profile["cluster_id"]: profile
                for profile in persisted_explanations["cluster_profiles"]
            }
            text_by_cluster = {
                explanation["cluster_id"]: explanation
                for explanation in persisted_explanations["cluster_text_explanations"]
            }
            for cluster in intelligence["clusters"]:
                persisted_profile = profiles_by_cluster[cluster["cluster_id"]]
                persisted_records = explanation_records[cluster["cluster_id"]]
                persisted_messages_by_line = {
                    record["source_line_number"]: record["masked_original_message"]
                    for record in persisted_records
                }
                assert cluster["record_count"] == persisted_profile["record_count"]
                assert cluster["source_line_numbers"] == sorted(
                    record["source_line_number"] for record in persisted_records
                )
                for representative in cluster["representative_messages"]:
                    source_line = representative["source_line_number"]
                    if source_line is None:
                        assert (
                            representative["message"]
                            in text_by_cluster[cluster["cluster_id"]][
                                "representative_normalized_messages"
                            ]
                        )
                    else:
                        assert (
                            representative["message"] == (persisted_messages_by_line[source_line])
                        )
                assert "Event category: data_transfer" in cluster["profile_evidence"]
            assert "blk_123" not in json.dumps(cluster_intelligence_body)
            assert "10.1.2.3" not in json.dumps(cluster_intelligence_body)

            listing = await client.get(
                "/api/v1/experiments",
                params={
                    "algorithm": "kmeans",
                    "representation": "tfidf_reference_pca_100",
                    "status": "completed",
                    "limit": 1,
                    "offset": 0,
                },
            )
            assert listing.status_code == 200
            assert listing.json()["total"] == 1
            assert len(listing.json()["items"]) == 1

            detail = await client.get(f"/api/v1/experiments/{experiment_id}")
            assert detail.status_code == 200
            assert "artifact_path" not in json.dumps(detail.json())

            repeated = await client.post(
                "/api/v1/experiments",
                headers={"Idempotency-Key": "api-workflow-1"},
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "component_count": 100,
                    "sample_size": 6,
                    "sampling_seed": 42,
                    "evaluation_seed": 42,
                    "parameters": {
                        "n_clusters": 2,
                        "random_state": 42,
                        "n_init": 2,
                    },
                },
            )
            assert repeated.status_code == 202
            assert repeated.json()["id"] == experiment_id

            explanation_profile_path = (
                environment.artifact_root / experiment_id / "explanation" / "cluster_profiles.json"
            )
            explanation_profile_path.unlink()
            unavailable_response = await client.get(
                f"/api/v1/log-intelligence/experiments/{experiment_id}"
            )
            assert unavailable_response.status_code == 200
            unavailable_body = unavailable_response.json()
            assert unavailable_body["analysis_status"] == "unavailable"
            assert unavailable_body["cluster_intelligence"]["status"] == "unavailable"
            assert unavailable_body["cluster_intelligence"]["clusters"] == []
    finally:
        app.dependency_overrides.pop(get_experiment_service, None)


@pytest.mark.anyio
async def test_svd_fallback_is_exposed_and_persisted_as_svd(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    legacy_representation = replace(
        environment.representation,
        name="tfidf_reference",
        method="TruncatedSVD",
        source_representation_id="tfidf_reference",
    )
    environment.representation = legacy_representation
    environment.registry._representation = legacy_representation
    app.dependency_overrides[get_experiment_service] = lambda: environment.service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            representation_response = await client.get("/api/v1/representations")
            assert representation_response.status_code == 200
            assert representation_response.json()[0]["representation_id"] == "tfidf_reference"
            assert representation_response.json()[0]["method"] == "TruncatedSVD"

            created = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference",
                    "component_count": 100,
                    "sample_size": 6,
                    "sampling_seed": 42,
                    "evaluation_seed": 42,
                    "parameters": {
                        "n_clusters": 2,
                        "random_state": 42,
                        "n_init": 2,
                    },
                },
            )
            assert created.status_code == 202
            experiment_id = created.json()["id"]
            status = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            for _ in range(100):
                if status.json()["status"] not in {"queued", "running"}:
                    break
                await asyncio.sleep(0.02)
                status = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            assert status.json()["status"] == "completed"

            detail = await client.get(f"/api/v1/experiments/{experiment_id}")
            assert detail.status_code == 200
            assert detail.json()["input_artifact_reference"] == ("svd:tfidf_reference:100")
            assert detail.json()["configuration"]["dimensionality_reduction"]["method"] == (
                "TruncatedSVD"
            )
            visualization = await client.get(f"/api/v1/experiments/{experiment_id}/visualization")
            assert visualization.status_code == 409
    finally:
        app.dependency_overrides.pop(get_experiment_service, None)


@pytest.mark.anyio
async def test_api_rejects_path_traversal_unknown_ids_and_invalid_configs(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    app.dependency_overrides[get_experiment_service] = lambda: environment.service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            path_traversal = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "../../outside",
                    "sample_size": 6,
                    "parameters": {"n_clusters": 2},
                },
            )
            assert path_traversal.status_code == 422
            assert path_traversal.json()["code"] == "invalid_request"
            assert "../../outside" not in json.dumps(path_traversal.json())

            unknown_representation = await client.get("/api/v1/representations/not_approved")
            assert unknown_representation.status_code == 404

            invalid_algorithm = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "not_a_clustering_algorithm",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 6,
                    "parameters": {},
                },
            )
            assert invalid_algorithm.status_code == 422
            assert invalid_algorithm.json()["code"] == "invalid_request"

            unknown_experiment = await client.get(f"/api/v1/experiments/{uuid4()}")
            assert unknown_experiment.status_code == 404

            unsupported_parameter = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 6,
                    "parameters": {"n_clusters": 2, "arbitrary_estimator_option": True},
                },
            )
            assert unsupported_parameter.status_code == 422

            invalid_parameter_value = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 6,
                    "parameters": {"n_clusters": 1},
                },
            )
            assert invalid_parameter_value.status_code == 422
            assert invalid_parameter_value.json()["code"] == "invalid_request"

            over_limit = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 5_001,
                    "parameters": {"n_clusters": 2},
                },
            )
            assert over_limit.status_code == 422

            agglomerative_over_limit = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "agglomerative",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 2_001,
                    "parameters": {"n_clusters": 2, "linkage": "ward"},
                },
            )
            assert agglomerative_over_limit.status_code == 422
    finally:
        app.dependency_overrides.pop(get_experiment_service, None)


@pytest.mark.anyio
async def test_corrupted_output_artifact_returns_sanitized_error(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    app.dependency_overrides[get_experiment_service] = lambda: environment.service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            created = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 6,
                    "parameters": {
                        "n_clusters": 2,
                        "random_state": 42,
                        "n_init": 2,
                    },
                },
            )
            experiment_id = created.json()["id"]
            status = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            for _ in range(100):
                if status.json()["status"] not in {"queued", "running"}:
                    break
                await asyncio.sleep(0.02)
                status = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            assert status.json()["status"] == "completed"

            profile_path = (
                environment.artifact_root / experiment_id / "explanation" / "cluster_profiles.json"
            )
            profile_path.write_text("tampered", encoding="utf-8")
            response = await client.get(f"/api/v1/experiments/{experiment_id}/explanations")

        assert response.status_code == 503
        assert response.json()["code"] == "experiment_artifact_invalid"
        assert str(environment.artifact_root) not in json.dumps(response.json())
    finally:
        app.dependency_overrides.pop(get_experiment_service, None)


@pytest.mark.anyio
async def test_missing_output_artifact_returns_sanitized_error(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    app.dependency_overrides[get_experiment_service] = lambda: environment.service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            created = await client.post(
                "/api/v1/experiments",
                json={
                    "algorithm": "kmeans",
                    "representation_id": "tfidf_reference_pca_100",
                    "sample_size": 6,
                    "parameters": {
                        "n_clusters": 2,
                        "random_state": 42,
                        "n_init": 2,
                    },
                },
            )
            assert created.status_code == 202
            experiment_id = created.json()["id"]
            status = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            for _ in range(100):
                if status.json()["status"] not in {"queued", "running"}:
                    break
                await asyncio.sleep(0.02)
                status = await client.get(f"/api/v1/experiments/{experiment_id}/status")
            assert status.json()["status"] == "completed"

            manifest = environment.artifact_root / experiment_id / "artifact_manifest.json"
            manifest.unlink()
            response = await client.get(f"/api/v1/experiments/{experiment_id}/clusters")

        assert response.status_code == 503
        assert response.json()["code"] == "experiment_artifact_invalid"
        assert str(environment.artifact_root) not in json.dumps(response.json())
    finally:
        app.dependency_overrides.pop(get_experiment_service, None)


@pytest.mark.anyio
async def test_experiment_submission_does_not_block_health_requests(
    experiment_environment: ExperimentTestEnvironment,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    environment = experiment_environment
    entered = threading.Event()
    release = threading.Event()
    release_timer = threading.Timer(4.0, release.set)
    original_submit = environment.service.submit

    def blocked_submit(command: ExperimentCommand) -> ExperimentSnapshot:
        entered.set()
        if not release.wait(timeout=5):
            raise TimeoutError("Test did not release the synthetic submission.")
        return original_submit(command)

    monkeypatch.setattr(environment.service, "submit", blocked_submit)
    app.dependency_overrides[get_experiment_service] = lambda: environment.service
    release_timer.start()
    submission: asyncio.Task[Response] | None = None
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            request_started = time.monotonic()
            submission = asyncio.create_task(
                client.post(
                    "/api/v1/experiments",
                    json={
                        "algorithm": "kmeans",
                        "representation_id": "tfidf_reference_pca_100",
                        "sample_size": 6,
                        "parameters": {"n_clusters": 2},
                    },
                )
            )
            assert await asyncio.to_thread(entered.wait, timeout=2.0)
            assert time.monotonic() - request_started < 2.5

            health = await asyncio.wait_for(
                client.get("/api/v1/health"),
                timeout=1.0,
            )
            assert health.status_code == 200

            release.set()
            response = await submission
            assert response.status_code == 202
    finally:
        release.set()
        release_timer.cancel()
        if submission is not None and not submission.done():
            await asyncio.gather(submission, return_exceptions=True)
        app.dependency_overrides.pop(get_experiment_service, None)


def test_application_lifespan_and_health_use_temporary_database(
    experiment_environment: ExperimentTestEnvironment,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(main, "SessionLocal", experiment_environment.session_factory)
    monkeypatch.setattr(
        main.settings,
        "ARTIFACTS_DIR",
        tmp_path / "lifespan_artifacts",
    )

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
