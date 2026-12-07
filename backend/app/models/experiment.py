"""Metadata-only persistence models for clustering experiments."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Experiment(Base):
    """One bounded clustering job and references to its external artifacts."""

    __tablename__ = "experiments"
    __table_args__ = (
        CheckConstraint(
            "algorithm IN ('kmeans', 'minibatch_kmeans', 'dbscan', "
            "'agglomerative', 'hdbscan')",
            name="ck_experiments_algorithm",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_experiments_status",
        ),
        CheckConstraint("component_count > 0", name="ck_experiments_components"),
        CheckConstraint("sample_size >= 2", name="ck_experiments_sample_size"),
        Index("ix_experiments_status_created_at", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    algorithm: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    representation: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    component_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_seed: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluation_seed: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="queued", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    input_artifact_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    input_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    output_artifact_reference: Mapped[str | None] = mapped_column(String(128))
    request_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_summary: Mapped[str | None] = mapped_column(Text)

    metrics: Mapped[ExperimentMetric | None] = relationship(
        back_populates="experiment",
        cascade="all, delete-orphan",
        uselist=False,
        passive_deletes=True,
    )


class ExperimentMetric(Base):
    """Bounded evaluation values; labels and numerical arrays remain artifacts."""

    __tablename__ = "experiment_metrics"

    experiment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("experiments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    silhouette_score: Mapped[float | None] = mapped_column(Float)
    davies_bouldin_index: Mapped[float | None] = mapped_column(Float)
    calinski_harabasz_score: Mapped[float | None] = mapped_column(Float)
    cluster_count: Mapped[int] = mapped_column(Integer, nullable=False)
    noise_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    noise_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluation_sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    minimum_cluster_size: Mapped[int | None] = mapped_column(Integer)
    maximum_cluster_size: Mapped[int | None] = mapped_column(Integer)
    average_cluster_size: Mapped[float | None] = mapped_column(Float)
    metric_details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    experiment: Mapped[Experiment] = relationship(back_populates="metrics")
