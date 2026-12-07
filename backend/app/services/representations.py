"""Trusted registry for validated, versioned dimensionality-reduced representations."""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from log_cluster.clustering.experiment_runner import (
    NoApprovedPCARepresentationsError,
    RepresentationArtifact,
    load_selected_pca_representations,
    load_selected_representations,
)
from log_cluster.reduction.dimensionality_reduction import (
    verify_svd_artifact_directory,
)
from log_cluster.reduction.pca import (
    verify_pca_artifact_directory,
)

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)
_REQUIRED_PCA_100_REPRESENTATIONS = frozenset(
    {
        "tfidf_reference_pca_100",
        "tfidf_plus_categorical_pca_100",
        "tfidf_plus_numeric_pca_100",
        "tfidf_plus_combined_pca_100",
    }
)


@dataclass(frozen=True, slots=True)
class RepresentationInfo:
    """Public-safe representation metadata; no filesystem path is included."""

    representation_id: str
    source_representation_id: str
    method: str
    component_count: int
    row_count: int
    feature_count: int
    original_feature_count: int
    explained_variance_ratio: float
    cumulative_explained_variance_ratio: float
    processing_duration_seconds: float
    matrix_checksum: str
    artifact_manifest_checksum: str


class RepresentationRegistry:
    """Load only the approved representation IDs and verify their provenance."""

    def __init__(self) -> None:
        self._representations: dict[str, RepresentationArtifact] | None = None
        self._lock = threading.Lock()

    def list(self) -> list[RepresentationInfo]:
        representations = self._load()
        return [
            self._info(name, representations[name])
            for name in sorted(representations)
        ]

    def info(self, representation_id: str) -> RepresentationInfo:
        representation = self.resolve(representation_id)
        return self._info(representation_id, representation)

    def resolve(
        self,
        representation_id: str,
        *,
        verify: bool = False,
    ) -> RepresentationArtifact:
        representations = self._load()
        if representation_id not in representations:
            raise AppError(
                "representation_not_found",
                "The requested representation is not approved.",
                404,
            )
        representation = representations[representation_id]
        if verify:
            self._verify(representation)
        return representation

    def _load(self) -> dict[str, RepresentationArtifact]:
        if self._representations is not None:
            return self._representations
        with self._lock:
            if self._representations is None:
                try:
                    try:
                        pca_representations = load_selected_pca_representations(
                            component_count=100
                        )
                    except NoApprovedPCARepresentationsError:
                        pca_representations = {}
                    if _REQUIRED_PCA_100_REPRESENTATIONS.issubset(
                        pca_representations
                    ):
                        representations = pca_representations
                    else:
                        if pca_representations:
                            logger.warning(
                                "Only %d of %d required 100-component PCA "
                                "representations are available; using the verified "
                                "legacy SVD catalog.",
                                len(
                                    _REQUIRED_PCA_100_REPRESENTATIONS.intersection(
                                        pca_representations
                                    )
                                ),
                                len(_REQUIRED_PCA_100_REPRESENTATIONS),
                            )
                        else:
                            logger.warning(
                                "No complete production PCA catalog is available; "
                                "using the verified legacy SVD catalog."
                            )
                        representations = load_selected_representations()
                except Exception as error:
                    logger.exception("Approved representation artifacts could not be loaded.")
                    raise AppError(
                        "representation_artifacts_unavailable",
                        "Approved representation artifacts are missing or invalid.",
                        503,
                    ) from error
                if not representations:
                    raise AppError(
                        "representation_artifacts_unavailable",
                        "No approved representation artifacts are available.",
                        503,
                    )
                self._representations = representations
        return self._representations

    def _verify(self, representation: RepresentationArtifact) -> None:
        try:
            if representation.method == "PCA":
                metadata = verify_pca_artifact_directory(representation.artifact_dir)
            elif representation.method == "TruncatedSVD":
                metadata = verify_svd_artifact_directory(representation.artifact_dir)
            else:
                raise ValueError(
                    f"Unsupported representation method: {representation.method}."
                )
            output = metadata.get("output")
            source = metadata.get("source_line_numbers")
            if (
                not isinstance(output, dict)
                or not isinstance(source, dict)
                or output.get("sha256") != representation.source_artifact_matrix_sha256
                or source.get("array_sha256") != representation.source_mapping_sha256
                or self._file_sha256(
                    representation.artifact_dir / "artifact_manifest.json"
                )
                != representation.artifact_manifest_sha256
            ):
                raise ValueError("Representation metadata changed after catalog loading.")
        except Exception as error:
            logger.exception(
                "Representation artifact failed integrity validation: %s",
                representation.name,
            )
            raise AppError(
                "representation_artifact_invalid",
                "The requested representation failed integrity validation.",
                503,
            ) from error

    @staticmethod
    def _info(
        representation_id: str,
        representation: RepresentationArtifact,
    ) -> RepresentationInfo:
        return RepresentationInfo(
            representation_id=representation_id,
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

    @staticmethod
    def _file_sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
