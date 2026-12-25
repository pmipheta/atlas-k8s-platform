"""One-shot database bootstrap for the VPS Compose demo.

The admin DSN and runtime password are supplied only to this short-lived
container. Reuses the same tested migrations and restricted-role provisioning
as the Kubernetes migration Job, without adding any AWS dependency to VPS mode.
Never prints DSNs or passwords.
"""
from __future__ import annotations

import logging
import os
import sys


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required")
    return value


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logger = logging.getLogger("atlas_vps_bootstrap")
    try:
        admin_dsn = _required("DATABASE_ADMIN_URL")
        runtime_password = _required("DATABASE_RUNTIME_PASSWORD")
        role = _required("DATABASE_RUNTIME_ROLE")
        raw_timeout = os.environ.get("DB_CONNECT_TIMEOUT", "5").strip() or "5"
        try:
            timeout = int(raw_timeout)
        except ValueError:
            raise ValueError("DB_CONNECT_TIMEOUT must be an integer") from None
        if not 1 <= timeout <= 30:
            raise ValueError("DB_CONNECT_TIMEOUT must be from 1 to 30 seconds")

        from atlas_incident.db_roles import migrate_then_provision_runtime_role

        migrate_then_provision_runtime_role(
            admin_dsn,
            password=runtime_password,
            role=role,
            connect_timeout=timeout,
        )
    except Exception as exc:
        # Only emit the exception type: driver/runtime messages may include
        # connection details, and configuration errors may include field names.
        logger.error("vps_database_bootstrap_failed error_type=%s", type(exc).__name__)
        return 1
    logger.info("database_migrations_complete runtime_role=%s privileges=least-privilege", role)
    return 0


if __name__ == "__main__":
    sys.exit(main())
