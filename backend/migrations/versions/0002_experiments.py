"""Add metadata tables for clustering experiments."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_experiments"
down_revision: str | None = "0001_scaffold"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "experiments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("algorithm", sa.String(length=32), nullable=False),
        sa.Column("representation", sa.String(length=64), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("component_count", sa.Integer(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("sample_seed", sa.Integer(), nullable=False),
        sa.Column("evaluation_seed", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("input_artifact_reference", sa.String(length=128), nullable=False),
        sa.Column("input_checksum", sa.String(length=64), nullable=False),
        sa.Column("output_artifact_reference", sa.String(length=128), nullable=True),
        sa.Column("request_sha256", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "algorithm IN ('kmeans', 'minibatch_kmeans', 'dbscan', "
            "'agglomerative', 'hdbscan')",
            name="ck_experiments_algorithm",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_experiments_status",
        ),
        sa.CheckConstraint("component_count > 0", name="ck_experiments_components"),
        sa.CheckConstraint("sample_size >= 2", name="ck_experiments_sample_size"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_experiments_idempotency_key"),
    )
    op.create_index("ix_experiments_algorithm", "experiments", ["algorithm"])
    op.create_index("ix_experiments_representation", "experiments", ["representation"])
    op.create_index("ix_experiments_status", "experiments", ["status"])
    op.create_index("ix_experiments_created_at", "experiments", ["created_at"])
    op.create_index(
        "ix_experiments_status_created_at",
        "experiments",
        ["status", "created_at"],
    )
    op.create_table(
        "experiment_metrics",
        sa.Column("experiment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("silhouette_score", sa.Float(), nullable=True),
        sa.Column("davies_bouldin_index", sa.Float(), nullable=True),
        sa.Column("calinski_harabasz_score", sa.Float(), nullable=True),
        sa.Column("cluster_count", sa.Integer(), nullable=False),
        sa.Column("noise_ratio", sa.Float(), nullable=False),
        sa.Column("noise_count", sa.Integer(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("evaluation_sample_count", sa.Integer(), nullable=False),
        sa.Column("minimum_cluster_size", sa.Integer(), nullable=True),
        sa.Column("maximum_cluster_size", sa.Integer(), nullable=True),
        sa.Column("average_cluster_size", sa.Float(), nullable=True),
        sa.Column("metric_details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["experiment_id"],
            ["experiments.id"],
            name="fk_experiment_metrics_experiment_id_experiments",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("experiment_id"),
    )


def downgrade() -> None:
    op.drop_table("experiment_metrics")
    op.drop_index("ix_experiments_status_created_at", table_name="experiments")
    op.drop_index("ix_experiments_created_at", table_name="experiments")
    op.drop_index("ix_experiments_status", table_name="experiments")
    op.drop_index("ix_experiments_representation", table_name="experiments")
    op.drop_index("ix_experiments_algorithm", table_name="experiments")
    op.drop_table("experiments")
