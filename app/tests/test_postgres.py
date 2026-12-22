"""PostgreSQL integration tests.

These destructive tests run only when TEST_DATABASE_URL points to a disposable
database whose name ends in _test. Ordinary unit runs skip them.
"""

from __future__ import annotations

import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import psycopg
from fastapi.testclient import TestClient

from atlas_incident.api import create_app
from atlas_incident.domain import Incident, IncidentUpdate, Service, Severity, Status
from atlas_incident.postgres import PostgresStore
from atlas_incident.store import (
    AlreadyExistsError,
    IncidentResolvedError,
    InvalidTransitionError,
    MemoryStore,
    NotFoundError,
)

T0 = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()


def sample_incident(identifier="inc_one", created=None):
    created = created or T0
    return Incident(
        id=identifier,
        service_id="api",
        title="Database issue",
        severity=Severity.SEV2,
        status=Status.INVESTIGATING,
        created_at=created,
        updated_at=created,
        updates=[IncidentUpdate(Status.INVESTIGATING, "Initial report", created)],
    )


@unittest.skipUnless(TEST_DATABASE_URL, "set TEST_DATABASE_URL to a disposable PostgreSQL test database")
class PostgresStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = urlparse(TEST_DATABASE_URL).path.lstrip("/")
        if not database.endswith("_test"):
            raise RuntimeError("TEST_DATABASE_URL must name a disposable database ending in _test")
        cls.dsn = TEST_DATABASE_URL
        cls.store = PostgresStore(cls.dsn, connect_timeout=3)
        cls.store.migrate()
        cls.store.migrate()

    def setUp(self):
        with psycopg.connect(self.dsn, connect_timeout=3) as connection:
            connection.execute("TRUNCATE incident_updates, incidents, services RESTART IDENTITY CASCADE")
        self.store = PostgresStore(self.dsn, connect_timeout=3)

    def count(self, table):
        with psycopg.connect(self.dsn, connect_timeout=3) as connection:
            return connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def seed_incident(self):
        self.store.create_service(Service("api", "Public API", "Core API", T0))
        self.store.create_incident(sample_incident())
        return "inc_one"

    def test_migrations_are_idempotent_and_ping_checks_connection(self):
        self.assertIsNone(self.store.ping())
        with psycopg.connect(self.dsn, connect_timeout=3) as connection:
            migrations = connection.execute("SELECT version FROM atlas_schema_migrations ORDER BY version").fetchall()
        self.assertEqual(migrations, [(1,)])

    def test_services_and_incident_order_match_store_contract(self):
        self.assertIsNone(self.store.ping())
        with self.assertRaises(NotFoundError):
            self.store.get_service("missing")
        web = Service("web", "Website", "", T0)
        api = Service("api", "Public API", "Core API", T0)
        self.store.create_service(web)
        self.store.create_service(api)
        with self.assertRaises(AlreadyExistsError):
            self.store.create_service(api)
        self.assertEqual(self.store.get_service("api"), api)
        self.assertEqual([s.id for s in self.store.list_services()], ["api", "web"])
        with self.assertRaises(NotFoundError):
            self.store.get_incident("missing")
        first = sample_incident("inc_first", T0)
        second = sample_incident("inc_second", T0 + timedelta(hours=1))
        self.store.create_incident(first)
        self.store.create_incident(second)
        with self.assertRaises(AlreadyExistsError):
            self.store.create_incident(first)
        orphan = sample_incident("inc_orphan")
        orphan.service_id = "missing_service"
        with self.assertRaises(NotFoundError):
            self.store.create_incident(orphan)
        self.assertEqual([r.id for r in self.store.list_incidents()], ["inc_second", "inc_first"])
        self.assertEqual(self.store.get_incident("inc_first"), first)
        self.assertEqual(self.count("incident_updates"), 2)

    def test_full_lifecycle_persists_updates_and_rejects_invalid_changes_without_writes(self):
        self.seed_incident()
        t1 = T0 + timedelta(minutes=5)
        updated = self.store.add_incident_update("inc_one", IncidentUpdate(Status.IDENTIFIED, "Cause found", t1))
        self.assertEqual((updated.status, updated.updated_at, len(updated.updates)), (Status.IDENTIFIED, t1, 2))
        with self.assertRaises(InvalidTransitionError):
            self.store.add_incident_update("inc_one", IncidentUpdate(Status.INVESTIGATING, "Backward", t1))
        self.assertEqual(self.count("incident_updates"), 2)
        self.assertEqual(self.store.get_incident("inc_one").status, Status.IDENTIFIED)
        t2 = t1 + timedelta(minutes=1)
        self.store.add_incident_update("inc_one", IncidentUpdate(Status.MONITORING, "Mitigation applied", t2))
        same = self.store.add_incident_update("inc_one", IncidentUpdate(Status.MONITORING, "Still watching", t2))
        self.assertEqual(same.status, Status.MONITORING)
        self.assertEqual(len(same.updates), 4)
        t3 = t2 + timedelta(minutes=1)
        resolved = self.store.add_incident_update("inc_one", IncidentUpdate(Status.RESOLVED, "Recovered", t3))
        self.assertEqual((resolved.status, resolved.resolved_at, len(resolved.updates)), (Status.RESOLVED, t3, 5))
        with self.assertRaises(IncidentResolvedError):
            self.store.add_incident_update("inc_one", IncidentUpdate(Status.RESOLVED, "Extra", t3 + timedelta(minutes=1)))
        with self.assertRaises(NotFoundError):
            self.store.add_incident_update("missing", IncidentUpdate(Status.RESOLVED, "Gone", t3))
        self.assertEqual(self.count("incident_updates"), 5)
        self.assertEqual(self.store.get_incident("inc_one").resolved_at, t3)

    def test_data_is_shared_across_independent_store_instances(self):
        self.seed_incident()
        t1 = T0 + timedelta(minutes=5)
        self.store.add_incident_update("inc_one", IncidentUpdate(Status.IDENTIFIED, "Written through first instance", t1))
        restarted = PostgresStore(self.dsn, connect_timeout=3)
        record = restarted.get_incident("inc_one")
        self.assertEqual(record.status, Status.IDENTIFIED)
        self.assertEqual([item.message for item in record.updates], ["Initial report", "Written through first instance"])
        self.assertEqual(restarted.get_service("api").name, "Public API")

    def test_concurrent_resolutions_allow_exactly_one_winner(self):
        incident_id = self.seed_incident()
        barrier = threading.Barrier(2)

        def resolve(n):
            barrier.wait(timeout=5)
            try:
                result = PostgresStore(self.dsn, connect_timeout=3).add_incident_update(
                    incident_id,
                    IncidentUpdate(Status.RESOLVED, f"Resolver {n}", T0 + timedelta(minutes=5, seconds=n)),
                )
                return ("ok", result)
            except IncidentResolvedError:
                return ("conflict", None)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(resolve, (1, 2)))
        self.assertEqual(sorted(outcome for outcome, _ in results), ["conflict", "ok"])
        winner = next(record for outcome, record in results if outcome == "ok")
        self.assertEqual((winner.status, len(winner.updates)), (Status.RESOLVED, 2))
        final = self.store.get_incident(incident_id)
        self.assertEqual((final.status, len(final.updates)), (Status.RESOLVED, 2))
        self.assertEqual(self.count("incident_updates"), 2)

    def test_readiness_fails_closed_when_postgres_is_unreachable_and_hides_password(self):
        sentinel = "never-log-this-test-password"
        unavailable = PostgresStore(
            f"postgresql://atlas:{sentinel}@127.0.0.1:1/atlas_test?connect_timeout=1",
            connect_timeout=1,
        )
        with TestClient(create_app(version="0.4.0-outage-test", store=unavailable)) as client:
            self.assertEqual(client.get("/healthz").status_code, 200)
            with self.assertLogs("atlas_incident.api", level="WARNING") as captured:
                response = client.get("/readyz")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"status": "not_ready"})
            rendered_logs = " ".join(str(record.__dict__) for record in captured.records)
            self.assertNotIn(sentinel, rendered_logs)
            # Liveness must not depend on the database; recovery restores readiness.
            self.assertEqual(client.get("/healthz").status_code, 200)
            self.assertEqual(client.get("/readyz").status_code, 503)

    def test_http_data_survives_new_application_and_store(self):
        first_app = create_app(version="0.4.0-test", store=self.store)
        with TestClient(first_app) as client:
            self.assertEqual(client.get("/readyz").status_code, 200)
            self.assertEqual(client.post("/api/v1/services", json={"id": "payments", "name": "Payments API"}).status_code, 201)
            opened = client.post(
                "/api/v1/incidents",
                json={"service_id": "payments", "title": "Checkout errors", "severity": "sev2"},
            )
            self.assertEqual(opened.status_code, 201)
            incident_id = opened.json()["id"]
            self.assertTrue(incident_id.startswith("inc_"))
            changed = client.post(
                f"/api/v1/incidents/{incident_id}/updates",
                json={"status": "identified", "message": "Stored in PostgreSQL"},
            )
            self.assertEqual(changed.status_code, 200)

        second_app = create_app(version="0.4.0-test", store=PostgresStore(self.dsn, connect_timeout=3))
        with TestClient(second_app) as client:
            fetched = client.get(f"/api/v1/incidents/{incident_id}")
            self.assertEqual(fetched.status_code, 200)
            body = fetched.json()
            self.assertEqual((body["status"], len(body["updates"])), ("identified", 2))
            self.assertEqual(body["updates"][1]["message"], "Stored in PostgreSQL")
            self.assertEqual(client.get("/api/v1/services/payments").json()["name"], "Payments API")


if __name__ == "__main__":
    unittest.main()
