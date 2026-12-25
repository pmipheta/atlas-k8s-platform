"""PostgreSQL role provisioning for least-privilege Atlas runtimes.

The migration/admin connection owns schema changes. The application runtime
gets a separate LOGIN role with only the table and sequence privileges its
normal API operations need. No admin credentials are given to that role.
"""

from __future__ import annotations

import re

import psycopg
from psycopg import sql

RUNTIME_ROLE = "atlas_runtime"
_RUNTIME_ROLE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_MIN_PASSWORD_LENGTH = 24
_MAX_PASSWORD_LENGTH = 128


def validate_runtime_role(role: str) -> str:
    if not isinstance(role, str) or not _RUNTIME_ROLE_PATTERN.fullmatch(role):
        raise ValueError("runtime role must be a lowercase PostgreSQL identifier")
    if role in {"postgres", "rdsadmin", "atlas_admin"} or role.startswith("pg_"):
        raise ValueError("runtime role must not be a reserved or administrative account")
    return role


def validate_runtime_password(password: str) -> str:
    if (
        not isinstance(password, str)
        or not _MIN_PASSWORD_LENGTH <= len(password) <= _MAX_PASSWORD_LENGTH
        or "\x00" in password
        or "\n" in password
        or "\r" in password
    ):
        raise ValueError("runtime password must be 24-128 characters without line breaks or NUL")
    return password


def _apply_runtime_privileges(
    connection: psycopg.Connection[object],
    *,
    role: str,
) -> None:
    """Restrict a role using explicit grants after each migration set."""
    role_ident = sql.Identifier(role)
    schema_ident = sql.Identifier("public")
    database_ident = sql.Identifier(connection.info.dbname)

    # PostgreSQL's PUBLIC defaults must not grant runtime schema or temp rights.
    connection.execute(sql.SQL("REVOKE CREATE ON SCHEMA {} FROM PUBLIC").format(schema_ident))
    connection.execute(sql.SQL("REVOKE CREATE, TEMPORARY ON DATABASE {} FROM PUBLIC").format(database_ident))
    connection.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(database_ident, role_ident))
    connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database_ident, role_ident))
    connection.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(schema_ident, role_ident))
    connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema_ident, role_ident))

    # Remove any previous direct grants, including on future tables whose names
    # were granted during an earlier migration, then grant only current needs.
    for table in ("services", "incidents", "incident_updates", "atlas_schema_migrations"):
        connection.execute(sql.SQL("REVOKE ALL PRIVILEGES ON TABLE {} FROM {}").format(sql.Identifier(table), role_ident))
    connection.execute(sql.SQL("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA {} FROM {}").format(schema_ident, role_ident))
    connection.execute(sql.SQL("GRANT SELECT, INSERT ON TABLE {} TO {}").format(sql.Identifier("services"), role_ident))
    connection.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON TABLE {} TO {}").format(sql.Identifier("incidents"), role_ident))
    connection.execute(sql.SQL("GRANT SELECT, INSERT ON TABLE {} TO {}").format(sql.Identifier("incident_updates"), role_ident))

    connection.execute(sql.SQL("REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA {} FROM {}").format(schema_ident, role_ident))
    connection.execute(sql.SQL("GRANT USAGE, SELECT ON SEQUENCE {} TO {}").format(sql.Identifier("incident_updates_id_seq"), role_ident))
    connection.execute(
        sql.SQL("ALTER ROLE {} SET statement_timeout = '10s'").format(role_ident)
    )
    connection.execute(
        sql.SQL("ALTER ROLE {} SET idle_in_transaction_session_timeout = '15s'").format(role_ident)
    )


def provision_runtime_role(
    admin_dsn: str,
    *,
    password: str,
    role: str = RUNTIME_ROLE,
    connect_timeout: int = 5,
) -> None:
    """Create or rotate the restricted LOGIN role using an admin DSN.

    The caller supplies a random high-entropy password from an approved secret
    store. Passwords are sent as SQL literals, never interpolated into errors.
    This function is safe to rerun and does not drop the role, preserving OID
    ownership references while resetting attributes and grants.
    """
    role = validate_runtime_role(role)
    validate_runtime_password(password)
    connect_timeout = 1 if not isinstance(connect_timeout, int) or isinstance(connect_timeout, bool) or connect_timeout < 1 else min(connect_timeout, 30)
    role_ident = sql.Identifier(role)
    secret_literal = sql.Literal(password)

    with psycopg.connect(admin_dsn, connect_timeout=connect_timeout) as connection:
        existing = connection.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = %s",
            (role,),
        ).fetchone()
        if existing is None:
            connection.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 20"
                ).format(role_ident, secret_literal)
            )
        else:
            # RDS master/rds_superuser is not a true SUPERUSER. PostgreSQL
            # rejects ALTER ROLE NOSUPERUSER even when the role is already
            # non-superuser; NOBYPASSRLS/NOREPLICATION are likewise managed by
            # superusers. Verify those attributes fail-closed and never try to
            # adopt an existing privileged role. Password, LOGIN and NOINHERIT
            # rotation are permitted for a role administered by this account.
            unsafe = [name for name, value in zip(
                ("SUPERUSER", "CREATEDB", "CREATEROLE", "REPLICATION", "BYPASSRLS"), existing
            ) if value]
            if unsafe:
                raise RuntimeError("existing runtime role has unsafe attributes: " + ", ".join(unsafe))
            connection.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN PASSWORD {} NOINHERIT CONNECTION LIMIT 20"
                ).format(role_ident, secret_literal)
            )
        _apply_runtime_privileges(connection, role=role)


def migrate_then_provision_runtime_role(
    admin_dsn: str,
    *,
    password: str,
    role: str = RUNTIME_ROLE,
    connect_timeout: int = 5,
) -> None:
    """Run pending migrations with admin credentials, then reset runtime grants.

    This is the only operation that needs the administrative credentials or
    schema privileges. Reapplying the grants after migrations means newly
    added tables are not silently exposed to the runtime role.
    """
    from .postgres import PostgresStore

    store = PostgresStore(admin_dsn, connect_timeout=connect_timeout, pool_max_size=2)
    try:
        store.migrate()
    finally:
        store.close()
    provision_runtime_role(admin_dsn, password=password, role=role, connect_timeout=connect_timeout)
