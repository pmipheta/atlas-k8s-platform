"""PostgreSQL-backed persistence for production-minded Atlas deployments.

Each operation uses a short transaction. Connections are never shared between
threads. Incident updates lock the incident row so concurrent writers cannot
both make conflicting lifecycle transitions. Database errors propagate to the
API layer, which returns generic 500 responses without leaking internals.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .domain import Incident, IncidentUpdate, Service, Severity, Status, can_transition
from .store import (
    AlreadyExistsError,
    IncidentResolvedError,
    InvalidTransitionError,
    NotFoundError,
)

# PostgreSQL integer advisory-lock key identifying Atlas schema migration.
MIGRATION_LOCK_KEY = 741740001

MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        1,
        "services, incidents, append-only updates, and indexes",
        """
        CREATE TABLE services (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL
        );

        CREATE TABLE incidents (
            id TEXT PRIMARY KEY,
            service_id TEXT NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
            title TEXT NOT NULL,
            severity TEXT NOT NULL CHECK (severity IN ('sev1', 'sev2', 'sev3', 'sev4')),
            status TEXT NOT NULL CHECK (status IN ('investigating', 'identified', 'monitoring', 'resolved')),
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            resolved_at TIMESTAMPTZ,
            CHECK ((status = 'resolved') = (resolved_at IS NOT NULL))
        );

        CREATE TABLE incident_updates (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('investigating', 'identified', 'monitoring', 'resolved')),
            message TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        );

        CREATE INDEX incidents_created_at_id_idx ON incidents (created_at DESC, id ASC);
        CREATE INDEX incidents_service_id_idx ON incidents (service_id);
        CREATE INDEX incidents_status_idx ON incidents (status);
        CREATE INDEX incident_updates_incident_id_id_idx ON incident_updates (incident_id, id);
        """,
    ),
)


def validate_connect_timeout(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 30:
        raise ValueError("database connect timeout must be an integer from 1 to 30 seconds")
    return value


def validate_pool_size(value: int, name: str, *, allow_zero: bool) -> int:
    low = 0 if allow_zero else 1
    if isinstance(value, bool) or not isinstance(value, int) or value < low or value > 32:
        raise ValueError(f"{name} must be an integer from {low} to 32")
    return value


def validate_pool_timeout(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.2 <= float(value) <= 30:
        raise ValueError("database pool timeout must be seconds from 0.2 to 30")
    return float(value)


class PostgresStore:
    """Durable shared incident store implemented on PostgreSQL.

    A bounded ConnectionPool reuses healthy connections across operations and
    releases each transaction back to its calling thread. Bounded checkout
    timeout prevents unbounded request pile-up if PostgreSQL is unavailable.
    The driver uses libpq's standard PG* environment only when the DSN omits a
    corresponding field; the application passes an explicit DATABASE_URL.
    """

    def __init__(
        self,
        dsn: str,
        *,
        connect_timeout: int = 5,
        pool_min_size: int = 1,
        pool_max_size: int = 10,
        pool_timeout: float = 5.0,
    ) -> None:
        if not isinstance(dsn, str) or not dsn.strip():
            raise ValueError("PostgresStore requires a non-empty database DSN")
        self._dsn = dsn.strip()
        self._connect_timeout = validate_connect_timeout(connect_timeout)
        self._pool_min_size = validate_pool_size(pool_min_size, "database pool min size", allow_zero=True)
        self._pool_max_size = validate_pool_size(pool_max_size, "database pool max size", allow_zero=False)
        if self._pool_min_size > self._pool_max_size:
            raise ValueError("database pool min size must not exceed max size")
        self._pool_timeout = validate_pool_timeout(pool_timeout)
        self._closed = False
        self._pool = ConnectionPool(
            conninfo=self._dsn,
            kwargs={"connect_timeout": self._connect_timeout, "row_factory": dict_row},
            min_size=self._pool_min_size,
            max_size=self._pool_max_size,
            timeout=self._pool_timeout,
            open=False,
        )
        # Background workers establish connections; an operation checks one out
        # with bounded timeout. Construction itself stays offline-safe so the
        # HTTP process can expose liveness while readiness reports dependency loss.
        self._pool.open(wait=False)

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection[Any]]:
        if self._closed:
            raise RuntimeError("database pool is closed")
        with self._pool.connection() as connection:
            yield connection

    def pool_stats(self) -> dict[str, int]:
        """Return non-sensitive pool counters for diagnostics and tests."""
        stats = self._pool.get_stats()
        return {key: int(stats.get(key, 0)) for key in ("pool_min", "pool_max", "pool_size", "pool_available", "requests_waiting", "requests_errors")}

    def close(self, *, timeout: float = 5.0) -> None:
        """Drain idle connections; in-flight transaction context managers still finish."""
        if self._closed:
            return
        self._closed = True
        self._pool.close(timeout=validate_pool_timeout(timeout))

    def migrate(self) -> None:
        """Apply pending schema migrations transactionally under an advisory lock."""
        with self._connection() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_KEY,))
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS atlas_schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
                )
                """
            )
            applied = {
                row["version"]
                for row in connection.execute(
                    "SELECT version FROM atlas_schema_migrations"
                ).fetchall()
            }
            for version, name, sql in MIGRATIONS:
                if version in applied:
                    continue
                connection.execute(sql)
                connection.execute(
                    "INSERT INTO atlas_schema_migrations (version, name) VALUES (%s, %s)",
                    (version, name),
                )

    def ping(self) -> None:
        with self._connection() as connection:
            connection.execute("SELECT 1").fetchone()

    def create_service(self, service: Service) -> None:
        try:
            with self._connection() as connection:
                connection.execute(
                    """
                    INSERT INTO services (id, name, description, created_at)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (service.id, service.name, service.description, service.created_at),
                )
        except errors.UniqueViolation as exc:
            raise AlreadyExistsError(service.id) from exc

    def get_service(self, service_id: str) -> Service:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, name, description, created_at FROM services WHERE id = %s",
                (service_id,),
            ).fetchone()
        if row is None:
            raise NotFoundError(service_id)
        return Service(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            created_at=row["created_at"],
        )

    def list_services(self) -> list[Service]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, name, description, created_at FROM services ORDER BY id ASC"
            ).fetchall()
        return [
            Service(id=row["id"], name=row["name"], description=row["description"], created_at=row["created_at"])
            for row in rows
        ]

    def create_incident(self, record: Incident) -> None:
        try:
            with self._connection() as connection:
                connection.execute(
                    """
                    INSERT INTO incidents
                        (id, service_id, title, severity, status, created_at, updated_at, resolved_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        record.id,
                        record.service_id,
                        record.title,
                        record.severity.value,
                        record.status.value,
                        record.created_at,
                        record.updated_at,
                        record.resolved_at,
                    ),
                )
                for update in record.updates:
                    connection.execute(
                        """
                        INSERT INTO incident_updates (incident_id, status, message, created_at)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (record.id, update.status.value, update.message, update.created_at),
                    )
        except errors.UniqueViolation as exc:
            raise AlreadyExistsError(record.id) from exc
        except errors.ForeignKeyViolation as exc:
            raise NotFoundError(record.service_id) from exc

    @staticmethod
    def _read_incident(connection: psycopg.Connection[Any], incident_id: str) -> Incident | None:
        row = connection.execute(
            """
            SELECT id, service_id, title, severity, status, created_at, updated_at, resolved_at
            FROM incidents WHERE id = %s
            """,
            (incident_id,),
        ).fetchone()
        if row is None:
            return None
        updates = connection.execute(
            """
            SELECT status, message, created_at
            FROM incident_updates WHERE incident_id = %s ORDER BY id ASC
            """,
            (incident_id,),
        ).fetchall()
        return Incident(
            id=row["id"],
            service_id=row["service_id"],
            title=row["title"],
            severity=Severity(row["severity"]),
            status=Status(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            resolved_at=row["resolved_at"],
            updates=[
                IncidentUpdate(status=Status(item["status"]), message=item["message"], created_at=item["created_at"])
                for item in updates
            ],
        )

    def get_incident(self, incident_id: str) -> Incident:
        with self._connection() as connection:
            record = self._read_incident(connection, incident_id)
        if record is None:
            raise NotFoundError(incident_id)
        return record

    def list_incidents(self) -> list[Incident]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, service_id, title, severity, status, created_at, updated_at, resolved_at
                FROM incidents ORDER BY created_at DESC, id ASC
                """
            ).fetchall()
            if not rows:
                return []
            identifiers = [row["id"] for row in rows]
            updates = connection.execute(
                """
                SELECT incident_id, status, message, created_at
                FROM incident_updates WHERE incident_id = ANY(%s) ORDER BY incident_id ASC, id ASC
                """,
                (identifiers,),
            ).fetchall()
        by_incident: dict[str, list[IncidentUpdate]] = {identifier: [] for identifier in identifiers}
        for item in updates:
            by_incident[item["incident_id"]].append(
                IncidentUpdate(status=Status(item["status"]), message=item["message"], created_at=item["created_at"])
            )
        return [
            Incident(
                id=row["id"],
                service_id=row["service_id"],
                title=row["title"],
                severity=Severity(row["severity"]),
                status=Status(row["status"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                resolved_at=row["resolved_at"],
                updates=by_incident[row["id"]],
            )
            for row in rows
        ]

    def add_incident_update(self, incident_id: str, update: IncidentUpdate) -> Incident:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT status FROM incidents WHERE id = %s FOR UPDATE",
                (incident_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(incident_id)
            current = Status(row["status"])
            if current is Status.RESOLVED:
                raise IncidentResolvedError(incident_id)
            if not can_transition(current, update.status):
                raise InvalidTransitionError(f"{current.value} -> {update.status.value}")
            connection.execute(
                """
                INSERT INTO incident_updates (incident_id, status, message, created_at)
                VALUES (%s, %s, %s, %s)
                """,
                (incident_id, update.status.value, update.message, update.created_at),
            )
            connection.execute(
                """
                UPDATE incidents
                SET status = %s, updated_at = %s,
                    resolved_at = CASE WHEN %s = 'resolved' THEN %s ELSE resolved_at END
                WHERE id = %s
                """,
                (
                    update.status.value,
                    update.created_at,
                    update.status.value,
                    update.created_at,
                    incident_id,
                ),
            )
            updated = self._read_incident(connection, incident_id)
        if updated is None:  # Row was locked in this transaction; defensive only.
            raise NotFoundError(incident_id)
        return updated
