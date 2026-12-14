"""Runs Alembic migrations programmatically (used at startup when AUTO_MIGRATE is enabled)."""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.database import engine

logger = logging.getLogger("predictara.migrate")

ROOT = Path(__file__).resolve().parent.parent.parent
BASELINE_REVISION = "0001_baseline"


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    # Keep the application's logging configuration when migrating from inside the app.
    cfg.attributes["configure_logger"] = False
    return cfg


def run_migrations() -> None:
    cfg = alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "alembic_version" not in tables and "users" in tables:
        # Database created before Alembic was introduced (via create_all): adopt it at the baseline.
        logger.info("Existing database without migration history; stamping baseline %s", BASELINE_REVISION)
        command.stamp(cfg, BASELINE_REVISION)
    command.upgrade(cfg, "head")
