"""Temporary database and synthetic ML artifacts for backend tests."""

from __future__ import annotations

from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from log_cluster.analytics.cluster_explainability import ExplanationRecord
from log_cluster.clustering.experiment_runner import RepresentationArtifact
from scipy.sparse import csr_matrix
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import AppError
from app.database.base import Base
from app.database.session import create_database_engine
from app.services.experiments import ExperimentService
from app.services.explanation_source import CanonicalExplanationSource, ExplanationData
from app.services.representations import RepresentationInfo, RepresentationRegistry


class SyntheticRepresentationRegistry(RepresentationRegistry):
    def __init__(self, representation: RepresentationArtifact) -> None:
        self._representation = representation

    def list(self) -> list[RepresentationInfo]:
        return [self.info(self._representation.name)]

    def info(self, representation_id: str) -> RepresentationInfo:
        representation = self.resolve(representation_id)
        return RepresentationInfo(
            representation_id=representation.name,
            source_representation_id=representation.source_representation_id,
            method=representation.method,
            component_count=representation.component_count,
            row_count=int(representation.scores.shape[0]),
            feature_count=int(representation.scores.shape[1]),
            original_feature_count=representation.original_feature_count,
            explained_variance_ratio=representation.explained_variance_ratio,
            cumulative_explained_variance_ratio=(
                representation.cumulative_explained_variance_ratio
            ),
            processing_duration_seconds=representation.processing_duration_seconds,
            matrix_checksum=representation.source_artifact_matrix_sha256,
            artifact_manifest_checksum=representation.artifact_manifest_sha256,
        )

    def resolve(
        self,
        representation_id: str,
        *,
        verify: bool = False,
    ) -> RepresentationArtifact:
        if representation_id != self._representation.name:
            raise AppError(
                "representation_not_found",
                "The requested representation is not approved.",
                404,
            )
        if verify and (
            self._representation.source_line_numbers.shape
            != (self._representation.scores.shape[0],)
        ):
            raise ValueError("Synthetic source mapping does not align with its scores.")
        return self._representation


class SyntheticExplanationSource(CanonicalExplanationSource):
    def __init__(self, *, fail: bool = False) -> None:
        self._fail = fail

    def load(
        self,
        representation: RepresentationArtifact,
        row_positions: np.ndarray,
        source_line_numbers: np.ndarray,
    ) -> ExplanationData:
        if self._fail:
            raise ValueError("synthetic explanation source failure")
        records = [
            ExplanationRecord(
                source_row_position=int(row_position),
                source_line_number=int(source_line),
                severity="INFO",
                logger="dfs.DataNode",
                event_category="data_transfer",
                operation_name="readBlock",
                normalized_message="Read block blk_123 from 10.1.2.3",
                original_message="Read block blk_123 from 10.1.2.3:50010",
                message_length=42,
            )
            for row_position, source_line in zip(
                row_positions,
                source_line_numbers,
                strict=True,
            )
        ]
        tfidf_rows = int(representation.scores.shape[0])
        tfidf_values = np.eye(3, dtype=np.float32)[
            np.arange(tfidf_rows, dtype=np.int64) % 3
        ]
        return ExplanationData(
            tfidf_matrix=csr_matrix(tfidf_values),
            tfidf_terms=["read", "block", "transfer"],
            records=records,
        )


@dataclass(slots=True)
class ExperimentTestEnvironment:
    service: ExperimentService
    session_factory: sessionmaker[Session]
    engine: Engine
    representation: RepresentationArtifact
    artifact_root: Path
    registry: SyntheticRepresentationRegistry
    explanation_source: SyntheticExplanationSource
    estimator: Callable[..., dict[str, Any]]


def _synthetic_resource_estimator(**values: Any) -> dict[str, Any]:
    return {
        "input_matrix_bytes": values["sample_count"]
        * values["feature_count"]
        * np.dtype(values["dtype"]).itemsize,
        "estimated_pairwise_bytes": 0,
        "peak_process_memory_measured": False,
    }


@pytest.fixture
def experiment_environment(
    tmp_path: Path,
) -> Generator[ExperimentTestEnvironment, None, None]:
    database_path = tmp_path / "database" / "test.db"
    database_url = URL.create("sqlite", database=str(database_path))
    engine = create_database_engine(database_url.render_as_string(hide_password=False))
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    scores = np.zeros((8, 100), dtype=np.float32)
    scores[:4, 0] = [0.0, 0.1, 0.2, 0.3]
    scores[4:, 0] = [5.0, 5.1, 5.2, 5.3]
    scores[:, 1] = [0.0, 0.1, -0.1, 0.2, 5.0, 5.1, 4.9, 5.2]
    source_lines = np.arange(1_001, 1_009, dtype=np.int64)
    representation_dir = tmp_path / "synthetic_representation"
    representation_dir.mkdir()
    np.save(
        representation_dir / "source_line_numbers.npy",
        source_lines,
        allow_pickle=False,
    )
    representation = RepresentationArtifact(
        name="tfidf_reference_pca_100",
        artifact_dir=representation_dir,
        scores=scores,
        source_line_numbers=source_lines,
        artifact_manifest_sha256="a" * 64,
        source_artifact_matrix_sha256="b" * 64,
        source_mapping_sha256="c" * 64,
        component_count=100,
        original_feature_count=14068,
        explained_variance_ratio=0.42,
        cumulative_explained_variance_ratio=0.42,
        processing_duration_seconds=12.5,
        method="PCA",
        source_representation_id="tfidf_reference",
    )

    registry = SyntheticRepresentationRegistry(representation)
    explanation_source = SyntheticExplanationSource()
    service = ExperimentService(
        session_factory,
        artifact_root=tmp_path / "api_experiments",
        registry=registry,
        explanation_source=explanation_source,
        estimator=_synthetic_resource_estimator,
        gate=lambda _: (True, "synthetic resource allowance"),
    )
    service.start()
    environment = ExperimentTestEnvironment(
        service=service,
        session_factory=session_factory,
        engine=engine,
        representation=representation,
        artifact_root=tmp_path / "api_experiments",
        registry=registry,
        explanation_source=explanation_source,
        estimator=_synthetic_resource_estimator,
    )
    yield environment
    service.shutdown()
    engine.dispose()
