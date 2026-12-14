"""LLM call log and shared response cache.

Revision ID: 0005_llm_usage_cache
Revises: 0004_single_school_backfill
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_llm_usage_cache"
down_revision = "0004_single_school_backfill"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "llm_calls" not in tables:
        op.create_table(
            "llm_calls",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("purpose", sa.String(40), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("model", sa.String(80)),
            sa.Column("prompt_tokens", sa.Integer()),
            sa.Column("output_tokens", sa.Integer()),
            sa.Column("thinking_tokens", sa.Integer()),
            sa.Column("latency_ms", sa.Integer()),
            sa.Column("images", sa.Integer()),
            sa.Column("created_at", sa.DateTime()),
        )
        op.create_index("ix_llm_calls_purpose", "llm_calls", ["purpose"])
        op.create_index("ix_llm_calls_created_at", "llm_calls", ["created_at"])
    if "llm_cache" not in tables:
        op.create_table(
            "llm_cache",
            sa.Column("key", sa.String(64), primary_key=True),
            sa.Column("purpose", sa.String(40), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("hits", sa.Integer()),
            sa.Column("created_at", sa.DateTime()),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_llm_cache_purpose", "llm_cache", ["purpose"])
        op.create_index("ix_llm_cache_expires_at", "llm_cache", ["expires_at"])


def downgrade() -> None:
    op.drop_table("llm_cache")
    op.drop_table("llm_calls")
