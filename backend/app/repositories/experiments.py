"""Short-lived database queries for experiment metadata."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Experiment


class ExperimentRepository:
    """Query helpers that leave transaction and lifecycle policy to services."""

    @staticmethod
    def get(session: Session, experiment_id: UUID) -> Experiment | None:
        statement = (
            select(Experiment)
            .options(selectinload(Experiment.metrics))
            .where(Experiment.id == experiment_id)
        )
        return session.scalar(statement)

    @staticmethod
    def by_idempotency_key(session: Session, key: str) -> Experiment | None:
        statement = (
            select(Experiment)
            .options(selectinload(Experiment.metrics))
            .where(Experiment.idempotency_key == key)
        )
        return session.scalar(statement)

    @staticmethod
    def active_count(session: Session) -> int:
        statement = select(func.count()).select_from(Experiment).where(
            Experiment.status.in_(("queued", "running"))
        )
        return int(session.scalar(statement) or 0)

    @staticmethod
    def page(
        session: Session,
        *,
        algorithm: str | None,
        representation: str | None,
        status: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Experiment], int]:
        statement = select(Experiment).options(selectinload(Experiment.metrics))
        count_statement = select(func.count()).select_from(Experiment)
        filters = []
        if algorithm is not None:
            filters.append(Experiment.algorithm == algorithm)
        if representation is not None:
            filters.append(Experiment.representation == representation)
        if status is not None:
            filters.append(Experiment.status == status)
        if filters:
            statement = statement.where(*filters)
            count_statement = count_statement.where(*filters)
        statement = (
            statement.order_by(Experiment.created_at.desc(), Experiment.id.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list(session.scalars(statement).all())
        total = int(session.scalar(count_statement) or 0)
        return items, total
