"""Container entrypoint for Atlas Incident API."""

from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass, field

import uvicorn

from . import __version__
from .api import configure_logging, create_app
from .store import IncidentStore, MemoryStore


@dataclass(frozen=True)
class Config:
    port: int
    shutdown_timeout: int
    store_backend: str = "memory"
    database_url: str = field(default="", repr=False)
    db_connect_timeout: int = 5
    database_secret_arn: str = field(default="", repr=False)
    database_migrate_on_startup: bool = True
    database_host: str = ""
    database_port: int = 5432
    database_name: str = "atlas"
    database_sslmode: str = "require"
    aws_region: str = "ap-southeast-2"


def load_config() -> Config:
    raw_port = os.getenv("PORT", "8080").strip() or "8080"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError("PORT must be an integer from 1 to 65535") from exc
    if port < 1 or port > 65535:
        raise ValueError("PORT must be an integer from 1 to 65535")

    raw_timeout = os.getenv("SHUTDOWN_TIMEOUT", "10s").strip() or "10s"
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)s", raw_timeout)
    if not match:
        raise ValueError("SHUTDOWN_TIMEOUT must be a positive duration no greater than 60s")
    seconds = float(match.group(1))
    if seconds <= 0 or seconds > 60:
        raise ValueError("SHUTDOWN_TIMEOUT must be a positive duration no greater than 60s")
    backend = os.getenv("ATLAS_STORE_BACKEND", "memory").strip().lower() or "memory"
    if backend not in ("memory", "postgres"):
        raise ValueError("ATLAS_STORE_BACKEND must be memory or postgres")
    database_url = os.getenv("DATABASE_URL", "").strip()
    database_secret_arn = os.getenv("DATABASE_SECRET_ARN", "").strip()
    raw_migrate = os.getenv("DATABASE_MIGRATE_ON_STARTUP", "true").strip().lower()
    if raw_migrate not in ("true", "false"):
        raise ValueError("DATABASE_MIGRATE_ON_STARTUP must be true or false")
    database_migrate_on_startup = raw_migrate == "true"
    database_host = os.getenv("DB_HOST", "").strip()
    database_name = os.getenv("DB_NAME", "atlas").strip() or "atlas"
    database_sslmode = os.getenv("DB_SSLMODE", "require").strip().lower() or "require"
    aws_region = os.getenv("AWS_REGION", "ap-southeast-2").strip() or "ap-southeast-2"
    if backend == "postgres" and not database_url and not database_secret_arn:
        raise ValueError("DATABASE_URL is required when ATLAS_STORE_BACKEND is postgres unless DATABASE_SECRET_ARN is provided")
    if backend == "postgres" and database_url and database_secret_arn:
        raise ValueError("set exactly one of DATABASE_URL or DATABASE_SECRET_ARN")
    if database_secret_arn and not database_host:
        raise ValueError("DB_HOST is required when DATABASE_SECRET_ARN is used")
    raw_db_port = os.getenv("DB_PORT", "5432").strip() or "5432"
    try:
        db_port = int(raw_db_port)
    except ValueError as exc:
        raise ValueError("DB_PORT must be an integer from 1 to 65535") from exc
    if db_port < 1 or db_port > 65535:
        raise ValueError("DB_PORT must be an integer from 1 to 65535")
    if database_sslmode not in ("require", "verify-ca", "verify-full"):
        raise ValueError("DB_SSLMODE must be require, verify-ca, or verify-full")
    raw_db_timeout = os.getenv("DB_CONNECT_TIMEOUT", "5").strip() or "5"
    try:
        db_timeout = int(raw_db_timeout)
    except ValueError as exc:
        raise ValueError("DB_CONNECT_TIMEOUT must be an integer from 1 to 30 seconds") from exc
    if db_timeout < 1 or db_timeout > 30:
        raise ValueError("DB_CONNECT_TIMEOUT must be an integer from 1 to 30 seconds")
    return Config(
        port=port,
        shutdown_timeout=max(1, math.ceil(seconds)),
        store_backend=backend,
        database_url=database_url,
        db_connect_timeout=db_timeout,
        database_secret_arn=database_secret_arn,
        database_migrate_on_startup=database_migrate_on_startup,
        database_host=database_host,
        database_port=db_port,
        database_name=database_name,
        database_sslmode=database_sslmode,
        aws_region=aws_region,
    )


def build_store(config: Config) -> IncidentStore:
    """Create the configured store; PostgreSQL migrations run before traffic."""
    if config.store_backend == "memory":
        return MemoryStore()
    from .postgres import PostgresStore

    dsn = config.database_url
    if not dsn:
        from .aws_secrets import database_url_from_aws_secret

        dsn = database_url_from_aws_secret(
            config.database_secret_arn,
            host=config.database_host,
            port=config.database_port,
            database=config.database_name,
            sslmode=config.database_sslmode,
            connect_timeout=config.db_connect_timeout,
            region=config.aws_region,
        )
    store = PostgresStore(dsn, connect_timeout=config.db_connect_timeout)
    if config.database_migrate_on_startup:
        store.migrate()
    return store


class AtlasServer(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, draining: object) -> None:
        super().__init__(config)
        self._draining = draining

    def handle_exit(self, sig: int, frame: object) -> None:
        if hasattr(self._draining, "set"):
            self._draining.set()
        super().handle_exit(sig, frame)


def main() -> None:
    configure_logging()
    logger = logging.getLogger("atlas_incident.main")
    try:
        cfg = load_config()
    except ValueError as exc:
        logger.error("configuration_error", extra={"fields": {"error": str(exc)}})
        raise SystemExit(2) from exc
    version = os.getenv("ATLAS_VERSION", __version__)
    try:
        store = build_store(cfg)
    except Exception as exc:
        logger.error(
            "store_startup_failed",
            extra={"fields": {"backend": cfg.store_backend, "error_type": type(exc).__name__}},
        )
        raise SystemExit(1) from None
    app = create_app(version=version, store=store)
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=cfg.port,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=cfg.shutdown_timeout,
    )
    server = AtlasServer(config, app.state.draining)
    server.run()


if __name__ == "__main__":
    main()
