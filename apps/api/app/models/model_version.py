"""The ModelVersion entity — one AI component, by provider, name and version.

A row exists for every component that has ever produced a prediction. It is
created by the analysis service the first time a component runs, from the name
and version the component itself declares, so a model that has been swapped
cannot be recorded under the old one's identity by a forgotten manual step.

**One row per component, not per pipeline.** A prediction is made by three
components and carries a foreign key to each. Binding it to a single "pipeline"
row would make the distress classifier and the explainer impossible to tell
apart in Semester 2's evaluation, which is precisely where they need comparing.

**``provider`` is text, not an enum.** The provider set is open (ADR-005, and
``app/ai/registry.py``): a provider registered there must be recordable here
without a migration, or the swap would reach outside ``app/ai/`` after all.

**``is_active``** marks the component the running configuration serves, at most
one per kind (a partial unique index). It is maintained by the analysis service
when a component first runs, and is what the Model Information page in M9 reads.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Boolean, Enum, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ModelKind
from app.models.base import Base, TimestampMixin, UUIDPkMixin


class ModelVersion(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("kind", "provider", "name", "version", name="uq_model_versions_identity"),
        Index(
            "uq_model_versions_active_kind",
            "kind",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    kind: Mapped[ModelKind] = mapped_column(
        Enum(ModelKind, name="model_kind", native_enum=True, validate_strings=True),
        nullable=False,
    )

    #: The registry key the component was built under (``AI_PROVIDER``).
    provider: Mapped[str] = mapped_column(String(32), nullable=False)

    #: What the component calls itself — e.g. ``salience-mock-distress``.
    name: Mapped[str] = mapped_column(String(128), nullable=False)

    #: Changes whenever the component's behaviour can change. The mock derives
    #: it from a hash of its lexicon, so an edit cannot reuse an old version.
    version: Mapped[str] = mapped_column(String(64), nullable=False)

    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    #: Evaluation results — F1, accuracy, the dataset — once there are any.
    #: Empty for the mock, which has none and claims none.
    metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
