"""Regression tests for database work blocking FastAPI's event loop."""

import asyncio
import threading
import time
import unittest

import httpx

from atlas_incident.api import create_app
from atlas_incident.store import MemoryStore


class TrackingStore(MemoryStore):
    """Record which thread executes every synchronous store operation."""

    def __init__(self):
        super().__init__()
        self.calls: dict[str, int] = {}

    def ping(self):
        self.calls["ping"] = threading.get_ident()
        return super().ping()

    def create_service(self, service):
        self.calls["create_service"] = threading.get_ident()
        return super().create_service(service)

    def get_service(self, service_id):
        self.calls["get_service"] = threading.get_ident()
        return super().get_service(service_id)

    def list_services(self):
        self.calls["list_services"] = threading.get_ident()
        return super().list_services()

    def create_incident(self, record):
        self.calls["create_incident"] = threading.get_ident()
        return super().create_incident(record)

    def get_incident(self, incident_id):
        self.calls["get_incident"] = threading.get_ident()
        return super().get_incident(incident_id)

    def list_incidents(self):
        self.calls["list_incidents"] = threading.get_ident()
        return super().list_incidents()

    def add_incident_update(self, incident_id, update):
        self.calls["add_incident_update"] = threading.get_ident()
        return super().add_incident_update(incident_id, update)


class BlockingPingStore(MemoryStore):
    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def ping(self):
        self.started.set()
        if not self.release.wait(timeout=2.0):
            raise TimeoutError("test did not release blocked database ping")
        return super().ping()


class EventLoopOffloadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.transport = httpx.ASGITransport(app=create_app(version="event-loop-test"))

    async def test_liveness_responds_while_readiness_database_ping_is_blocked(self):
        store = BlockingPingStore()
        app = create_app(version="event-loop-test", store=store)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://atlas.test") as client:
            ready_task = asyncio.create_task(client.get("/readyz"))
            try:
                await asyncio.wait_for(asyncio.to_thread(store.started.wait, 1.0), timeout=1.2)
                started = time.perf_counter()
                health = await asyncio.wait_for(client.get("/healthz"), timeout=0.4)
                elapsed = time.perf_counter() - started
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json(), {"status": "ok"})
                self.assertFalse(ready_task.done(), "readiness must still be waiting for blocked database")
                self.assertLess(elapsed, 0.25, "health check must not wait for the blocked database")
            finally:
                store.release.set()
            ready = await asyncio.wait_for(ready_task, timeout=1.0)
            self.assertEqual(ready.status_code, 200)
            self.assertEqual(ready.json(), {"status": "ready"})

    async def test_every_store_operation_runs_off_the_event_loop_thread(self):
        store = TrackingStore()
        app = create_app(version="event-loop-test", store=store)
        main_thread = threading.main_thread().ident
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://atlas.test") as client:
            self.assertEqual((await client.get("/readyz")).status_code, 200)
            created = await client.post("/api/v1/services", json={"id": "payments", "name": "Payments API"})
            self.assertEqual(created.status_code, 201)
            self.assertEqual((await client.get("/api/v1/services")).status_code, 200)
            self.assertEqual((await client.get("/api/v1/services/payments")).status_code, 200)
            opened = await client.post("/api/v1/incidents", json={"service_id": "payments", "title": "Checkout stalled", "severity": "sev2"})
            self.assertEqual(opened.status_code, 201)
            incident_id = opened.json()["id"]
            self.assertEqual((await client.get("/api/v1/incidents")).status_code, 200)
            self.assertEqual((await client.get(f"/api/v1/incidents/{incident_id}")).status_code, 200)
            updated = await client.post(f"/api/v1/incidents/{incident_id}/updates", json={"status": "identified", "message": "Queue saturated"})
            self.assertEqual(updated.status_code, 200)
        expected = {"ping", "create_service", "get_service", "list_services", "create_incident", "get_incident", "list_incidents", "add_incident_update"}
        self.assertEqual(set(store.calls), expected)
        self.assertTrue(all(thread_id != main_thread for thread_id in store.calls.values()), store.calls)


if __name__ == "__main__":
    unittest.main()
