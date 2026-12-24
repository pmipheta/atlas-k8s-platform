"""Privileged, one-shot database migration and runtime-role provisioning CLI.

Run as `python -m atlas_incident.db_migrate` from a Kubernetes migration Job or
an operator's controlled environment. This separate process reads the RDS
master credential and the new runtime credential. The normal API server reads
only the restricted runtime credential and never receives admin credentials.

No secret, DSN, or password is logged or included in exceptions.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Mapping

from .db_roles import migrate_then_provision_runtime_role, validate_runtime_role


@dataclass(frozen=True)
class MigrationSettings:
    admin_dsn: str = field(repr=False)
    runtime_password: str = field(repr=False)
    runtime_role: str
    connect_timeout: int


def load_migration_settings(
    env: Mapping[str, str] | None = None, *, client: Any | None = None
) -> MigrationSettings:
    values = os.environ if env is None else env
    admin_url = values.get("DATABASE_ADMIN_URL", "").strip()
    admin_secret_arn = values.get("DATABASE_ADMIN_SECRET_ARN", "").strip()
    if bool(admin_url) == bool(admin_secret_arn):
        raise ValueError("set exactly one of DATABASE_ADMIN_URL or DATABASE_ADMIN_SECRET_ARN")
    timeout_text = values.get("DB_CONNECT_TIMEOUT", "5").strip() or "5"
    try:
        timeout = int(timeout_text)
    except ValueError as exc:
        raise ValueError("DB_CONNECT_TIMEOUT must be an integer from 1 to 30") from exc
    if not 1 <= timeout <= 30:
        raise ValueError("DB_CONNECT_TIMEOUT must be an integer from 1 to 30")
    runtime_secret_arn = values.get("DATABASE_RUNTIME_SECRET_ARN", "").strip()
    if not runtime_secret_arn:
        raise ValueError("DATABASE_RUNTIME_SECRET_ARN is required")
    runtime_role = validate_runtime_role(values.get("DATABASE_RUNTIME_ROLE", "atlas_runtime").strip() or "atlas_runtime")
    region = values.get("AWS_REGION", "ap-southeast-2").strip() or "ap-southeast-2"

    from .aws_secrets import credentials_from_aws_secret, database_url_from_aws_secret

    if admin_secret_arn:
        host = values.get("DB_HOST", "").strip()
        if not host:
            raise ValueError("DB_HOST is required when DATABASE_ADMIN_SECRET_ARN is set")
        port_text = values.get("DB_PORT", "5432").strip() or "5432"
        try:
            port = int(port_text)
        except ValueError as exc:
            raise ValueError("DB_PORT must be an integer from 1 to 65535") from exc
        if not 1 <= port <= 65535:
            raise ValueError("DB_PORT must be an integer from 1 to 65535")
        database = values.get("DB_NAME", "atlas").strip() or "atlas"
        sslmode = values.get("DB_SSLMODE", "require").strip().lower() or "require"
        admin_dsn = database_url_from_aws_secret(
            admin_secret_arn, host=host, port=port, database=database, sslmode=sslmode,
            connect_timeout=timeout, region=region, client=client,
        )
    else:
        admin_dsn = admin_url

    username, password = credentials_from_aws_secret(runtime_secret_arn, region=region, client=client)
    if username != runtime_role:
        raise ValueError("runtime secret username must match DATABASE_RUNTIME_ROLE")
    return MigrationSettings(admin_dsn=admin_dsn, runtime_password=password, runtime_role=runtime_role, connect_timeout=timeout)


def migrate_main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logger = logging.getLogger("atlas_incident.db_migrate")
    try:
        settings = load_migration_settings()
    except ValueError as exc:
        logger.error("migration_settings_error error=%s", str(exc))
        return 2
    except Exception as exc:
        logger.error("migration_settings_resolution_failed error_type=%s", type(exc).__name__)
        return 2
    try:
        migrate_then_provision_runtime_role(
            settings.admin_dsn,
            password=settings.runtime_password,
            role=settings.runtime_role,
            connect_timeout=settings.connect_timeout,
        )
    except Exception as exc:
        # psycopg errors may contain SQL but never the bound password literal in
        # str(exc); only the exception type is emitted for conservative hygiene.
        logger.error("database_migration_failed error_type=%s", type(exc).__name__)
        return 1
    logger.info("database_migrations_complete runtime_role=%s privileges=least-privilege", settings.runtime_role)
    return 0


if __name__ == "__main__":
    sys.exit(migrate_main())
