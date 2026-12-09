"""structured extraction records and durable parse progress

Revision ID: 9f29c8b12025
Revises: bab62e0e6dae
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "9f29c8b12025"
down_revision: str | None = "bab62e0e6dae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("processing_jobs", sa.Column("stage", sa.String(length=48), nullable=True))
    op.add_column("processing_jobs", sa.Column("progress_percent", sa.Integer(), server_default="0", nullable=False))
    op.add_column("processing_jobs", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("processing_jobs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("ck_processing_jobs_kind"), "processing_jobs", type_="check")
    op.create_check_constraint(op.f("ck_processing_jobs_kind"), "processing_jobs", "kind IN ('parse', 'structured_parse', 'audit', 'export')")
    op.create_check_constraint(op.f("ck_processing_jobs_progress_percent"), "processing_jobs", "progress_percent BETWEEN 0 AND 100")
    op.create_table(
        "document_extractions",
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("parser_name", sa.String(length=80), nullable=False),
        sa.Column("parser_version", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["document_version_id"], ["document_versions.id"], name=op.f("fk_document_extractions_document_version_id_document_versions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_extractions")),
        sa.UniqueConstraint("document_version_id", name=op.f("uq_document_extractions_document_version_id")),
    )


def downgrade() -> None:
    op.drop_table("document_extractions")
    op.drop_constraint(op.f("ck_processing_jobs_progress_percent"), "processing_jobs", type_="check")
    op.drop_constraint(op.f("ck_processing_jobs_kind"), "processing_jobs", type_="check")
    op.create_check_constraint(op.f("ck_processing_jobs_kind"), "processing_jobs", "kind IN ('parse', 'audit', 'export')")
    op.drop_column("processing_jobs", "heartbeat_at")
    op.drop_column("processing_jobs", "started_at")
    op.drop_column("processing_jobs", "progress_percent")
    op.drop_column("processing_jobs", "stage")
