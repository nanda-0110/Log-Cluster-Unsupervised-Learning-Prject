"""Representation-catalog fallback and integrity-validation tests."""

from pathlib import Path

import numpy as np
import pytest
from log_cluster.clustering.experiment_runner import (
    NoApprovedPCARepresentationsError,
    RepresentationArtifact,
)

import app.services.representations as representations_module
from app.core.exceptions import AppError
from app.services.representations import RepresentationRegistry


def _representation(
    name: str,
    method: str,
    *,
    source_name: str | None = None,
) -> RepresentationArtifact:
    return RepresentationArtifact(
        name=name,
        artifact_dir=Path("synthetic-artifact"),
        scores=np.zeros((4, 100), dtype=np.float32),
        source_line_numbers=np.array([10, 20, 30, 40], dtype=np.int64),
        artifact_manifest_sha256="manifest",
        source_artifact_matrix_sha256="scores",
        source_mapping_sha256="source-lines",
        component_count=100,
        original_feature_count=14_068,
        explained_variance_ratio=0.8,
        cumulative_explained_variance_ratio=0.8,
        processing_duration_seconds=12.0,
        method=method,
        source_representation_id=source_name or name,
    )


def test_registry_falls_back_to_verified_svd_when_pca_catalog_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy = _representation("tfidf_reference", "TruncatedSVD")

    def missing_pca_catalog(
        component_count: int | None,
    ) -> dict[str, RepresentationArtifact]:
        assert component_count == 100
        raise NoApprovedPCARepresentationsError()

    monkeypatch.setattr(
        representations_module,
        "load_selected_pca_representations",
        missing_pca_catalog,
    )
    monkeypatch.setattr(
        representations_module,
        "load_selected_representations",
        lambda: {legacy.name: legacy},
    )

    representation = RepresentationRegistry().list()[0]

    assert representation.representation_id == "tfidf_reference"
    assert representation.method == "TruncatedSVD"
    assert representation.explained_variance_ratio == pytest.approx(0.8)


def test_registry_does_not_approve_a_partial_pca_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    partial_pca = _representation(
        "tfidf_reference_pca_100",
        "PCA",
        source_name="tfidf_reference",
    )
    legacy = _representation("tfidf_reference", "TruncatedSVD")

    def partial_pca_catalog(
        component_count: int | None,
    ) -> dict[str, RepresentationArtifact]:
        assert component_count == 100
        return {partial_pca.name: partial_pca}

    monkeypatch.setattr(
        representations_module,
        "load_selected_pca_representations",
        partial_pca_catalog,
    )
    monkeypatch.setattr(
        representations_module,
        "load_selected_representations",
        lambda: {legacy.name: legacy},
    )

    representation = RepresentationRegistry().list()[0]

    assert representation.method == "TruncatedSVD"


def test_registry_does_not_fall_back_when_pca_artifacts_are_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy_loader_called = False

    def invalid_pca_catalog(component_count: int | None) -> dict[str, RepresentationArtifact]:
        assert component_count == 100
        raise ValueError("PCA manifest checksum mismatch")

    def legacy_loader() -> dict[str, RepresentationArtifact]:
        nonlocal legacy_loader_called
        legacy_loader_called = True
        return {"tfidf_reference": _representation("tfidf_reference", "TruncatedSVD")}

    monkeypatch.setattr(
        representations_module,
        "load_selected_pca_representations",
        invalid_pca_catalog,
    )
    monkeypatch.setattr(
        representations_module,
        "load_selected_representations",
        legacy_loader,
    )

    with pytest.raises(AppError) as error:
        RepresentationRegistry().list()

    assert error.value.status_code == 503
    assert legacy_loader_called is False


def test_registry_does_not_treat_missing_pca_artifact_files_as_absence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy_loader_called = False

    def incomplete_pca_catalog(component_count: int | None) -> dict[str, RepresentationArtifact]:
        assert component_count == 100
        raise FileNotFoundError("PCA manifest or matrix file is missing")

    def legacy_loader() -> dict[str, RepresentationArtifact]:
        nonlocal legacy_loader_called
        legacy_loader_called = True
        return {"tfidf_reference": _representation("tfidf_reference", "TruncatedSVD")}

    monkeypatch.setattr(
        representations_module,
        "load_selected_pca_representations",
        incomplete_pca_catalog,
    )
    monkeypatch.setattr(
        representations_module,
        "load_selected_representations",
        legacy_loader,
    )

    with pytest.raises(AppError) as error:
        RepresentationRegistry().list()

    assert error.value.status_code == 503
    assert legacy_loader_called is False
