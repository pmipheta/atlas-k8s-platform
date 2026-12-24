"""PostgreSQL integration tests for the restricted application runtime role."""

from __future__ import annotations

import os
import unittest
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
from psycopg import errors, sql

from atlas_incident.db_roles import (
    migrate_then_provision_runtime_role,
    provision_runtime_role,
    validate_runtime_password,
    validate_runtime_role,
)
from atlas_incident.domain import Incident, IncidentUpdate, Service, Severity, Status
from atlas_incident.postgres import PostgresStore

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()
T0 = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
ROLE = "atlas_test_runtime"
PASSWORD = "AtlasTestOnlyRuntimePassword-2026-strong"


def dsn_for(username: str, password: str, database: str | None = None) -> str:
    parsed = urlsplit(TEST_DATABASE_URL)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 5432
    netloc = f"{quote(username, safe='')}:{quote(password, safe='')}@{host}:{port}"
    path = "/" + database if database else parsed.path
    return urlunsplit((parsed.scheme, netloc, path, parsed.query, ""))


class RoleValidationTests(unittest.TestCase):
    def test_rejects_administrative_and_unsafe_role_names(self):
        for value in ("", "Postgres", "atlas-app", "atlas_admin", "postgres", "rdsadmin", "pg_read_all_data", "a" * 64, 12):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_runtime_role(value)

    def test_accepts_normal_role_and_rejects_weak_or_multiline_passwords(self):
        self.assertEqual(validate_runtime_role("atlas_runtime"), "atlas_runtime")
        self.assertEqual(validate_runtime_password(PASSWORD), PASSWORD)
        for value in ("", "too-short", "x" * 129, PASSWORD + "\n", PASSWORD[:-1] + "\x00", 123):
            with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                validate_runtime_password(value)


@unittest.skipUnless(TEST_DATABASE_URL, "set TEST_DATABASE_URL to a disposable PostgreSQL test database")
class RuntimeRolePostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = urlsplit(TEST_DATABASE_URL).path.lstrip("/")
        if not database.endswith("_test"):
            raise RuntimeError("TEST_DATABASE_URL must name a disposable database ending in _test")
        cls.admin_dsn = TEST_DATABASE_URL
        cls.runtime_dsn = dsn_for(ROLE, PASSWORD)
        migrate_then_provision_runtime_role(cls.admin_dsn, password=PASSWORD, role=ROLE, connect_timeout=3)
        cls.runtime = PostgresStore(cls.runtime_dsn, connect_timeout=3)

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(cls.admin_dsn, autocommit=True, connect_timeout=3) as connection:
            connection.execute("DROP OWNED BY " + ROLE)
            connection.execute("DROP ROLE IF EXISTS " + ROLE)

    def setUp(self):
        with psycopg.connect(self.admin_dsn, connect_timeout=3) as connection:
            connection.execute("TRUNCATE incident_updates, incidents, services RESTART IDENTITY CASCADE")

    def assert_denied(self, statement: str, parameters=()):
        with psycopg.connect(self.runtime_dsn, autocommit=True, connect_timeout=3) as connection:
            with self.assertRaises(errors.InsufficientPrivilege):
                connection.execute(statement, parameters)

    def test_runtime_role_attributes_are_restricted_and_provisioning_is_idempotent(self):
        provision_runtime_role(self.admin_dsn, password=PASSWORD, role=ROLE, connect_timeout=3)
        provision_runtime_role(self.admin_dsn, password=PASSWORD, role=ROLE, connect_timeout=3)
        with psycopg.connect(self.admin_dsn, connect_timeout=3) as connection:
            row = connection.execute(
                """SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolinherit,
                          rolreplication, rolbypassrls, rolconnlimit
                   FROM pg_roles WHERE rolname = %s""",
                (ROLE,),
            ).fetchone()
        self.assertEqual(row, (True, False, False, False, False, False, False, 20))

    def test_runtime_role_can_complete_normal_application_lifecycle(self):
        self.runtime.ping()
        self.runtime.create_service(Service("payments", "Payments API", "Card processing", T0))
        self.assertEqual(self.runtime.get_service("payments").name, "Payments API")
        self.assertEqual([s.id for s in self.runtime.list_services()], ["payments"])
        incident = Incident(
            id="inc_runtime", service_id="payments", title="Checkout errors", severity=Severity.SEV1,
            status=Status.INVESTIGATING, created_at=T0, updated_at=T0,
            updates=[IncidentUpdate(Status.INVESTIGATING, "Initial report", T0)],
        )
        self.runtime.create_incident(incident)
        updated = self.runtime.add_incident_update(
            "inc_runtime", IncidentUpdate(Status.IDENTIFIED, "Gateway timeout found", T0.replace(minute=5)),
        )
        self.assertEqual(updated.status, Status.IDENTIFIED)
        self.assertEqual([item.message for item in updated.updates], ["Initial report", "Gateway timeout found"])
        self.assertEqual(self.runtime.get_incident("inc_runtime").status, Status.IDENTIFIED)
        self.assertEqual(self.runtime.list_incidents()[0].id, "inc_runtime")

    def test_runtime_role_cannot_change_schema_or_roles(self):
        statements = (
            "CREATE TABLE public.exposed (id integer)",
            "CREATE TABLE pg_temp.temp_table (id integer)",
            "CREATE SCHEMA attacker",
            "ALTER TABLE services ADD COLUMN attacker TEXT",
            "DROP TABLE services",
            "TRUNCATE services, incidents, incident_updates",
            "CREATE ROLE attacker LOGIN",
            "ALTER ROLE atlas_test_runtime SUPERUSER",
            "CREATE EXTENSION pgcrypto",
        )
        for statement in statements:
            with self.subTest(statement=statement):
                self.assert_denied(statement)

    def test_runtime_role_cannot_read_or_write_migration_ledger(self):
        self.assert_denied("SELECT * FROM atlas_schema_migrations")
        self.assert_denied("INSERT INTO atlas_schema_migrations (version, name) VALUES (99, 'tamper')")
        self.assert_denied("DELETE FROM atlas_schema_migrations")

    def test_runtime_role_cannot_delete_or_rewrite_append_only_data(self):
        self.runtime.create_service(Service("identity", "Identity", "", T0))
        self.assert_denied("UPDATE services SET name = %s WHERE id = %s", ("Changed", "identity"))
        self.assert_denied("DELETE FROM services WHERE id = %s", ("identity",))
        self.assert_denied("DELETE FROM incidents")
        self.assert_denied("UPDATE incident_updates SET message = %s", ("rewritten",))
        self.assert_denied("DELETE FROM incident_updates")
        self.assert_denied("ALTER TABLE incidents DISABLE TRIGGER ALL")

    def test_password_rotation_keeps_same_restricted_role_and_revokes_old_password(self):
        rotated = "AtlasTestOnlyRotatedPassword-2026-strong"
        try:
            provision_runtime_role(self.admin_dsn, password=rotated, role=ROLE, connect_timeout=3)
            with self.assertRaises(psycopg.OperationalError):
                psycopg.connect(self.runtime_dsn, connect_timeout=3).close()
            with psycopg.connect(dsn_for(ROLE, rotated), connect_timeout=3) as connection:
                self.assertEqual(connection.execute("SELECT current_user").fetchone()[0], ROLE)
        finally:
            provision_runtime_role(self.admin_dsn, password=PASSWORD, role=ROLE, connect_timeout=3)

@unittest.skipUnless(TEST_DATABASE_URL, "set TEST_DATABASE_URL to a disposable PostgreSQL test database")
class RdsLikeProvisionerTests(unittest.TestCase):
    """A database owner with CREATEROLE but not SUPERUSER, like RDS master.

    Regression for real RDS: retrying provision_runtime_role must not issue
    ALTER ROLE NOSUPERUSER/NOBYPASSRLS/NOREPLICATION, which only a true
    PostgreSQL superuser may set. The first call creates the role; this also
    covers a second idempotent call through a non-superuser account.
    """

    MASTER = "atlas_test_rds_owner"
    MASTER_PASSWORD = "AtlasTestOnlyRdsOwnerPassword-2026"
    RUNTIME = "atlas_test_managed_runtime"
    DATABASE = "atlas_rdspriv_test"

    @classmethod
    def setUpClass(cls):
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(cls.DATABASE)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(cls.RUNTIME)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(cls.MASTER)))
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN CREATEROLE PASSWORD {}").format(sql.Identifier(cls.MASTER), sql.Literal(cls.MASTER_PASSWORD)))
            admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(cls.DATABASE), sql.Identifier(cls.MASTER)))
        cls.provisioner_dsn = dsn_for(cls.MASTER, cls.MASTER_PASSWORD, cls.DATABASE)
        cls.runtime_dsn = dsn_for(cls.RUNTIME, PASSWORD, cls.DATABASE)
        migrate_then_provision_runtime_role(cls.provisioner_dsn, password=PASSWORD, role=cls.RUNTIME, connect_timeout=3)
        # Had this been a true superuser, the old ALTER ROLE ... NOSUPERUSER bug would pass CI.
        with psycopg.connect(cls.provisioner_dsn, connect_timeout=3) as connection:
            attrs = connection.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolreplication, rolbypassrls FROM pg_roles WHERE rolname=%s",
                (cls.RUNTIME,),
            ).fetchone()
            self_note = connection.execute("SELECT current_setting('is_superuser')").fetchone()[0]
        assert attrs == (False, False, False, False, False, False), attrs
        assert self_note == "off", "test provisioner must not be a PostgreSQL superuser"
        # Idempotent rerun through the RDS-like non-superuser account.
        migrate_then_provision_runtime_role(cls.provisioner_dsn, password=PASSWORD, role=cls.RUNTIME, connect_timeout=3)

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(cls.DATABASE)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(cls.RUNTIME)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(cls.MASTER)))

    def test_restricted_runtime_works_after_idempotent_non_superuser_provisioning(self):
        runtime = PostgresStore(self.runtime_dsn, connect_timeout=3)
        runtime.create_service(Service("orders", "Orders API", "", T0))
        incident = Incident(id="inc_orders", service_id="orders", title="Orders delayed", severity=Severity.SEV2, status=Status.INVESTIGATING, created_at=T0, updated_at=T0, updates=[IncidentUpdate(Status.INVESTIGATING, "Opened", T0)])
        runtime.create_incident(incident)
        updated = runtime.add_incident_update("inc_orders", IncidentUpdate(Status.IDENTIFIED, "Queue found", T0))
        self.assertEqual(updated.status, Status.IDENTIFIED)
        with psycopg.connect(self.runtime_dsn, autocommit=True, connect_timeout=3) as connection:
            with self.assertRaises(errors.InsufficientPrivilege):
                connection.execute("CREATE TABLE runtime_forbidden (id integer)")
            with self.assertRaises(errors.InsufficientPrivilege):
                connection.execute("TRUNCATE incidents")

    def test_existing_privileged_role_is_rejected_without_modifying_it(self):
        # Use a role carrying CREATEDB; safe provisioning must fail closed and
        # must not attempt superuser-only ALTER clauses or rotate its password.
        unsafe_role = "atlas_test_privileged_existing"
        # Only the test's real superuser fixture may create a deliberately
        # privileged role; production migrations never receive that privilege.
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3) as superuser:
            superuser.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(unsafe_role)))
            superuser.execute(sql.SQL("CREATE ROLE {} LOGIN CREATEDB PASSWORD {}").format(sql.Identifier(unsafe_role), sql.Literal("AtlasTestOnlyUnsafeRolePassword-2026")))
        try:
            with self.assertRaisesRegex(RuntimeError, "CREATEDB"):
                provision_runtime_role(self.provisioner_dsn, password=PASSWORD, role=unsafe_role, connect_timeout=3)
        finally:
            with psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=3) as superuser:
                superuser.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(unsafe_role)))
