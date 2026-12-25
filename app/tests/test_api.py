import logging
import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from atlas_incident.api import create_app
from atlas_incident.domain import Incident, Service, Status
from atlas_incident.metrics import Metrics
from atlas_incident.store import MemoryStore

FIXED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
FIXED_ISO = "2026-01-02T03:04:05Z"


def quiet_logger():
    logger = logging.getLogger("atlas_incident.tests")
    logger.handlers[:] = [logging.NullHandler()]
    logger.propagate = False
    logger.setLevel(logging.CRITICAL + 1)
    return logger


def make_app(**overrides):
    options = {
        "version": "test-version",
        "now": lambda: FIXED,
        "id_generator": lambda: "inc_0123456789abcdef",
        "logger": quiet_logger(),
    }
    options.update(overrides)
    return create_app(**options)


JSON = {"Content-Type": "application/json"}


def register(client, id="api", name="Public API"):
    response = client.post("/api/v1/services", json={"id": id, "name": name})
    assert response.status_code == 201, response.text


class FailingStore(MemoryStore):
    def __init__(self, fail_only=None):
        super().__init__()
        self.fail_only = fail_only

    def _fail(self, operation):
        if self.fail_only is None or operation in self.fail_only:
            raise RuntimeError("private backend detail")

    def ping(self):
        self._fail("ping")

    def create_service(self, service):
        self._fail("create_service")
        return super().create_service(service)

    def list_services(self):
        self._fail("list_services")
        return super().list_services()

    def get_service(self, service_id):
        self._fail("get_service")
        return super().get_service(service_id)

    def create_incident(self, record):
        self._fail("create_incident")
        return super().create_incident(record)

    def list_incidents(self):
        self._fail("list_incidents")
        return super().list_incidents()

    def get_incident(self, incident_id):
        self._fail("get_incident")
        return super().get_incident(incident_id)

    def add_incident_update(self, incident_id, update):
        self._fail("add_update")
        return super().add_incident_update(incident_id, update)


class CoreAndServiceTests(unittest.TestCase):
    def test_info_health_ready_and_metrics(self):
        app = make_app()
        with TestClient(app) as client:
            response = client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"service": "atlas-incident-api", "version": "test-version", "status": "ok"})
            self.assertEqual(len(response.headers["X-Request-ID"]), 16)
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
            self.assertEqual(client.get("/readyz").json(), {"status": "ready"})
            metrics = client.get("/metrics")
            self.assertEqual(metrics.status_code, 200)
            self.assertEqual(metrics.headers["content-type"], "text/plain; version=0.0.4; charset=utf-8")
            text = metrics.text
            for line in (
                'atlas_build_info{version="test-version"} 1',
                'atlas_http_requests_total{method="GET",route="/",status="200"} 1',
                'atlas_http_requests_total{method="GET",route="/healthz",status="200"} 1',
                'atlas_http_requests_total{method="GET",route="/readyz",status="200"} 1',
                "atlas_incidents_opened_total 0",
                "atlas_incident_updates_total 0",
                "atlas_incidents_open 0",
            ):
                self.assertIn(line, text)
            self.assertNotIn('route="/metrics"', text)

    def test_admin_session_probe_returns_capability(self):
        app = make_app()
        with TestClient(app) as client:
            response = client.get("/api/v1/admin/session")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"authenticated": True})

    def test_services_create_list_get_and_duplicate(self):
        app = make_app()
        with TestClient(app) as client:
            response = client.post("/api/v1/services", json={"id": "payments", "name": " Payments API ", "description": " Card payments "})
            self.assertEqual(response.status_code, 201)
            payments = response.json()
            self.assertEqual(payments, {"id": "payments", "name": "Payments API", "description": "Card payments", "created_at": FIXED_ISO})
            self.assertEqual(response.headers["location"], "/api/v1/services/payments")
            self.assertEqual(client.post("/api/v1/services", json={"id": "api", "name": "Public API"}).status_code, 201)
            duplicate = client.post("/api/v1/services", json={"id": "api", "name": "Duplicate"})
            self.assertEqual((duplicate.status_code, duplicate.json()), (409, {"error": "service already exists"}))
            listing = client.get("/api/v1/services").json()
            self.assertEqual(listing["count"], 2)
            self.assertEqual([item["id"] for item in listing["services"]], ["api", "payments"])
            self.assertEqual(client.get("/api/v1/services/payments").json(), payments)
            missing = client.get("/api/v1/services/unknown-service")
            self.assertEqual((missing.status_code, missing.json()), (404, {"error": "service not found"}))

    def test_service_validation(self):
        app = make_app()
        cases = [
            ({"content": '{"id":"api","name":"API"}', "headers": {}}, 415),
            ({"content": '{"id":"api","name":"API"}', "headers": {"Content-Type": "text/plain"}}, 415),
            ({"content": "{", "headers": JSON}, 400),
            ({"content": '{"id":"api","name":"API","extra":true}', "headers": JSON}, 400),
            ({"content": '{"id":"api","name":"API"}{"id":"web","name":"Web"}', "headers": JSON}, 400),
            ({"json": {"id": "Payments", "name": "Payments"}}, 422),
            ({"json": {"id": "a", "name": "Payments"}}, 422),
            ({"json": {"id": "1api", "name": "Payments"}}, 422),
            ({"json": {"id": "api", "name": "  "}}, 422),
            ({"json": {"id": "api", "name": "A"}}, 422),
            ({"json": {"id": "api", "name": "a" * 81}}, 422),
            ({"json": {"id": "api", "name": "API", "description": "a" * 281}}, 422),
            ({"json": {"id": 123, "name": "API"}}, 422),
        ]
        with TestClient(app) as client:
            for kwargs, status in cases:
                response = client.post("/api/v1/services", **kwargs)
                self.assertEqual(response.status_code, status, (kwargs, response.text))
                self.assertTrue(response.json().get("error"))


class IncidentTests(unittest.TestCase):
    def test_full_lifecycle_metrics_and_headers(self):
        current = [FIXED]
        app = make_app(now=lambda: current[0])
        with TestClient(app) as client:
            register(client, "payments", "Payments API")
            response = client.post("/api/v1/incidents", json={"service_id": "payments", "title": " Checkout errors elevated ", "severity": "SEV2", "message": "Customers seeing 503"})
            self.assertEqual(response.status_code, 201)
            created = response.json()
            self.assertEqual(created["id"], "inc_0123456789abcdef")
            self.assertEqual((created["title"], created["severity"], created["status"]), ("Checkout errors elevated", "sev2", "investigating"))
            self.assertEqual((created["created_at"], created["updated_at"]), (FIXED_ISO, FIXED_ISO))
            self.assertNotIn("resolved_at", created)
            self.assertEqual(created["updates"], [{"status": "investigating", "message": "Customers seeing 503", "created_at": FIXED_ISO}])
            self.assertEqual(response.headers["location"], "/api/v1/incidents/inc_0123456789abcdef")
            url = "/api/v1/incidents/inc_0123456789abcdef/updates"

            current[0] = FIXED + timedelta(minutes=5)
            identified = client.post(url, json={"status": "identified", "message": "Database connection pool exhausted"})
            self.assertEqual(identified.status_code, 200)
            self.assertEqual(identified.json()["status"], "identified")
            self.assertEqual(len(identified.json()["updates"]), 2)
            self.assertEqual(identified.json()["created_at"], FIXED_ISO)

            backward = client.post(url, json={"status": "investigating", "message": "Backwards"})
            self.assertEqual((backward.status_code, backward.json()), (409, {"error": "invalid incident status transition"}))

            current[0] = FIXED + timedelta(minutes=10)
            monitoring = client.post(url, json={"status": "MONITORING", "message": "Pool increased; error rate falling"})
            self.assertEqual((monitoring.status_code, monitoring.json()["status"], len(monitoring.json()["updates"])), (200, "monitoring", 3))

            resolved_at = FIXED + timedelta(minutes=15)
            current[0] = resolved_at
            resolved = client.post(url, json={"status": "resolved", "message": "Error rate normal"})
            self.assertEqual(resolved.status_code, 200)
            body = resolved.json()
            self.assertEqual((body["status"], body["resolved_at"], body["updated_at"], len(body["updates"])), ("resolved", resolved_at.isoformat().replace("+00:00", "Z"), resolved_at.isoformat().replace("+00:00", "Z"), 4))

            after = client.post(url, json={"status": "resolved", "message": "Extra note"})
            self.assertEqual((after.status_code, after.json()), (409, {"error": "incident is resolved and cannot be updated"}))
            self.assertEqual(client.get("/api/v1/incidents/inc_0123456789abcdef").json(), body)

            text = client.get("/metrics").text
            for line in (
                "atlas_incidents_opened_total 1",
                "atlas_incident_updates_total 3",
                "atlas_incidents_open 0",
                'atlas_http_requests_total{method="POST",route="/api/v1/incidents",status="201"} 1',
                'atlas_http_requests_total{method="POST",route="/api/v1/incidents/{incident_id}/updates",status="200"} 3',
                'atlas_http_requests_total{method="POST",route="/api/v1/incidents/{incident_id}/updates",status="409"} 2',
            ):
                self.assertIn(line, text)

    def test_default_message_same_status_and_filters(self):
        current = [FIXED]
        ids = iter(["inc_first", "inc_second", "inc_third"])
        app = make_app(now=lambda: current[0], id_generator=lambda: next(ids))
        with TestClient(app) as client:
            register(client, "payments", "Payments API")
            register(client, "api", "Public API")
            first = client.post("/api/v1/incidents", json={"service_id": "payments", "title": "Payment delays", "severity": "sev1"}).json()
            self.assertEqual(first["updates"][0]["message"], "Incident opened.")
            current[0] = FIXED + timedelta(minutes=1)
            second = client.post("/api/v1/incidents", json={"service_id": "api", "title": "Login failures", "severity": "sev2"}).json()
            current[0] = FIXED + timedelta(minutes=2)
            third = client.post("/api/v1/incidents", json={"service_id": "payments", "title": "Receipt delays", "severity": "sev3"}).json()
            current[0] = FIXED + timedelta(minutes=3)
            same = client.post("/api/v1/incidents/inc_first/updates", json={"status": "investigating", "message": "Still looking"})
            self.assertEqual((same.status_code, same.json()["status"], len(same.json()["updates"])), (200, "investigating", 2))
            self.assertEqual(client.post("/api/v1/incidents/inc_second/updates", json={"status": "resolved", "message": "Restored"}).status_code, 200)

            def ids_for(query):
                response = client.get("/api/v1/incidents" + query)
                self.assertEqual(response.status_code, 200, response.text)
                return [item["id"] for item in response.json()["incidents"]], response.json()["count"]

            self.assertEqual(ids_for(""), (["inc_third", "inc_second", "inc_first"], 3))
            self.assertEqual(ids_for("?service_id=payments"), (["inc_third", "inc_first"], 2))
            self.assertEqual(ids_for("?status=open"), (["inc_third", "inc_first"], 2))
            self.assertEqual(ids_for("?status=resolved"), (["inc_second"], 1))
            self.assertEqual(ids_for("?status=investigating&service_id=payments"), (["inc_third", "inc_first"], 2))
            self.assertEqual(ids_for("?status=resolved&service_id=payments"), ([], 0))
            for query, status, error in [
                ("?status=bogus", 422, "status filter must be open, investigating, identified, monitoring, or resolved"),
                ("?service_id=BAD", 422, "service_id filter must be 2-32 characters, start with a lowercase letter, and contain only lowercase letters, digits, or hyphens"),
                ("?limit=10", 400, "unsupported query parameter: limit"),
            ]:
                response = client.get("/api/v1/incidents" + query)
                self.assertEqual((response.status_code, response.json()), (status, {"error": error}))

            metrics = client.get("/metrics").text
            self.assertIn("atlas_incidents_opened_total 3", metrics)
            self.assertIn("atlas_incident_updates_total 2", metrics)
            self.assertIn("atlas_incidents_open 2", metrics)

    def test_incident_validation(self):
        app = make_app()
        cases = [
            ({"content": '{"service_id":"api","title":"Database issue","severity":"sev3"}', "headers": {}}, 415),
            ({"content": "{", "headers": JSON}, 400),
            ({"content": "", "headers": JSON}, 400),
            ({"content": "[]", "headers": JSON}, 400),
            ({"content": '{"service_id":"api","title":"Database issue","severity":"sev3","extra":1}', "headers": JSON}, 400),
            ({"content": '{"service_id":"api","title":"Database issue","severity":"sev3"}{"x":1}', "headers": JSON}, 400),
            ({"json": {"service_id": "", "title": "Database issue", "severity": "sev3"}}, 422),
            ({"json": {"service_id": "API", "title": "Database issue", "severity": "sev3"}}, 422),
            ({"json": {"service_id": "ghost", "title": "Database issue", "severity": "sev3"}}, 422),
            ({"json": {"service_id": "api", "title": "Hi", "severity": "sev3"}}, 422),
            ({"json": {"service_id": "api", "title": "a" * 121, "severity": "sev3"}}, 422),
            ({"json": {"service_id": "api", "title": "Database issue", "severity": "critical"}}, 422),
            ({"json": {"service_id": "api", "title": "Database issue", "severity": "sev3", "message": "a" * 2001}}, 422),
            ({"json": {"service_id": "api", "title": "Database issue", "severity": "sev3", "message": "bad\x00message"}}, 422),
            ({"content": '{"service_id":"api","title":"' + "a" * 8300 + '","severity":"sev3"}', "headers": JSON}, 413),
        ]
        with TestClient(app) as client:
            register(client)
            for kwargs, status in cases:
                response = client.post("/api/v1/incidents", **kwargs)
                self.assertEqual(response.status_code, status, (kwargs, response.text))
                self.assertTrue(response.json().get("error"))
                self.assertNotIn("private", response.text.lower())
            self.assertEqual(client.get("/api/v1/incidents").json(), {"incidents": [], "count": 0})
            metrics = client.get("/metrics").text
            self.assertIn("atlas_incidents_opened_total 0", metrics)
            self.assertIn("atlas_incidents_open 0", metrics)

    def test_update_validation_conflicts_and_unknown_ids(self):
        app = make_app()
        with TestClient(app) as client:
            register(client)
            incident = client.post("/api/v1/incidents", json={"service_id": "api", "title": "Database issue", "severity": "sev3"}).json()
            url = f"/api/v1/incidents/{incident['id']}/updates"
            cases = [
                ({"content": '{"status":"identified","message":"Found cause"}', "headers": {}}, 415),
                ({"content": "{", "headers": JSON}, 400),
                ({"json": {"status": "closed", "message": "Done"}}, 422),
                ({"json": {"status": "identified", "message": "   "}}, 422),
                ({"json": {"status": "identified", "message": "a" * 2001}}, 422),
            ]
            for kwargs, status in cases:
                response = client.post(url, **kwargs)
                self.assertEqual(response.status_code, status, (kwargs, response.text))
                self.assertTrue(response.json().get("error"))
            missing = client.post("/api/v1/incidents/missing/updates", json={"status": "identified", "message": "Found"})
            self.assertEqual((missing.status_code, missing.json()), (404, {"error": "incident not found"}))
            missing_get = client.get("/api/v1/incidents/missing")
            self.assertEqual((missing_get.status_code, missing_get.json()), (404, {"error": "incident not found"}))

    def test_id_retries_and_generation_failures(self):
        store = MemoryStore()
        store.create_service(Service("api", "Public API", "", FIXED))
        store.create_incident(Incident(id="inc_duplicate", service_id="api", title="Existing", severity="sev3", status=Status.INVESTIGATING, created_at=FIXED, updated_at=FIXED))
        codes = iter(["", "inc_duplicate", "inc_fresh"])
        app = make_app(store=store, id_generator=lambda: next(codes))
        with TestClient(app) as client:
            response = client.post("/api/v1/incidents", json={"service_id": "api", "title": "Database issue", "severity": "sev3"})
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["id"], "inc_fresh")

        def bad_generator():
            raise RuntimeError("private entropy detail")

        with TestClient(make_app(id_generator=bad_generator)) as client:
            register(client)
            response = client.post("/api/v1/incidents", json={"service_id": "api", "title": "Database issue", "severity": "sev3"})
            self.assertEqual((response.status_code, response.json()), (500, {"error": "could not allocate incident identifier"}))
            self.assertNotIn("private", response.text)

        store2 = MemoryStore()
        store2.create_service(Service("api", "Public API", "", FIXED))
        store2.create_incident(Incident(id="inc_same", service_id="api", title="Existing", severity="sev3", status=Status.INVESTIGATING, created_at=FIXED, updated_at=FIXED))
        calls = []

        def collide():
            calls.append(1)
            return "inc_same"

        with TestClient(make_app(store=store2, id_generator=collide)) as client:
            response = client.post("/api/v1/incidents", json={"service_id": "api", "title": "Database issue", "severity": "sev3"})
            self.assertEqual((response.status_code, response.json()), (500, {"error": "could not allocate incident identifier"}))
            self.assertEqual(len(calls), 5)


class ReadinessAndFailureTests(unittest.TestCase):
    def test_draining_and_ping_failure(self):
        app = make_app()
        with TestClient(app) as client:
            self.assertEqual(client.get("/readyz").status_code, 200)
            app.state.draining.set()
            draining = client.get("/readyz")
            self.assertEqual((draining.status_code, draining.json()), (503, {"status": "draining"}))
            self.assertEqual((client.get("/healthz").status_code, client.get("/healthz").json()), (200, {"status": "ok"}))
        with TestClient(make_app(store=FailingStore({"ping"}))) as client:
            response = client.get("/readyz")
            self.assertEqual((response.status_code, response.json()), (503, {"status": "not_ready"}))
            self.assertNotIn("private", response.text)

    def test_unknown_route_shape(self):
        with TestClient(make_app()) as client:
            response = client.get("/no/such/route")
            self.assertEqual((response.status_code, response.json()), (404, {"error": "route not found"}))

    def test_generic_store_errors_do_not_leak(self):
        failing = FailingStore()
        with TestClient(make_app(store=failing)) as client:
            cases = [
                ("post", "/api/v1/services", {"id": "api", "name": "Public API"}, 500, "could not register service"),
                ("get", "/api/v1/services", None, 500, "could not list services"),
                ("get", "/api/v1/services/api", None, 500, "could not retrieve service"),
                ("post", "/api/v1/incidents", {"service_id": "api", "title": "Database issue", "severity": "sev3"}, 500, "could not verify service"),
                ("get", "/api/v1/incidents", None, 500, "could not list incidents"),
                ("get", "/api/v1/incidents/inc_one", None, 500, "could not retrieve incident"),
            ]
            for method, path, payload, expected_status, error in cases:
                response = getattr(client, method)(path, json=payload) if payload is not None else getattr(client, method)(path)
                self.assertEqual((response.status_code, response.json()), (expected_status, {"error": error}), path)
                self.assertNotIn("private", response.text)

        seeded = FailingStore({"create_incident"})
        seeded.create_service(Service("api", "Public API", "", FIXED))
        with TestClient(make_app(store=seeded)) as client:
            response = client.post("/api/v1/incidents", json={"service_id": "api", "title": "Database issue", "severity": "sev3"})
            self.assertEqual((response.status_code, response.json()), (500, {"error": "could not create incident"}))
            self.assertNotIn("private", response.text)

        seeded2 = FailingStore({"add_update"})
        seeded2.create_service(Service("api", "Public API", "", FIXED))
        seeded2.create_incident(Incident(id="inc_one", service_id="api", title="Issue", severity="sev3", status=Status.INVESTIGATING, created_at=FIXED, updated_at=FIXED))
        with TestClient(make_app(store=seeded2)) as client:
            response = client.post("/api/v1/incidents/inc_one/updates", json={"status": "identified", "message": "Found"})
            self.assertEqual((response.status_code, response.json()), (500, {"error": "could not add incident update"}))
            self.assertNotIn("private", response.text)


if __name__ == "__main__":
    unittest.main()
