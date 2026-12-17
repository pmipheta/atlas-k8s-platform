import unittest
from datetime import datetime, timedelta, timezone

from atlas_incident.domain import Incident, IncidentUpdate, Service, Severity, Status
from atlas_incident.store import AlreadyExistsError, IncidentResolvedError, InvalidTransitionError, MemoryStore, NotFoundError

T0 = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def sample_incident(identifier="inc_one", created=None):
    created = created or T0
    return Incident(id=identifier, service_id="api", title="Database issue", severity=Severity.SEV2, status=Status.INVESTIGATING, created_at=created, updated_at=created, updates=[IncidentUpdate(Status.INVESTIGATING, "Initial report", created)])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()

    def test_services(self):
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

    def test_incident_lifecycle_and_ordering(self):
        with self.assertRaises(NotFoundError):
            self.store.get_incident("missing")
        first = sample_incident("inc_one", T0)
        second = sample_incident("inc_two", T0 + timedelta(hours=1))
        self.store.create_incident(first)
        self.store.create_incident(second)
        with self.assertRaises(AlreadyExistsError):
            self.store.create_incident(first)
        self.assertEqual([r.id for r in self.store.list_incidents()], ["inc_two", "inc_one"])

        t1 = T0 + timedelta(minutes=5)
        updated = self.store.add_incident_update("inc_one", IncidentUpdate(Status.IDENTIFIED, "Cause found", t1))
        self.assertEqual((updated.status, updated.updated_at, len(updated.updates), updated.resolved_at), (Status.IDENTIFIED, t1, 2, None))
        with self.assertRaises(InvalidTransitionError):
            self.store.add_incident_update("inc_one", IncidentUpdate(Status.INVESTIGATING, "Backward", t1))
        with self.assertRaises(NotFoundError):
            self.store.add_incident_update("missing", IncidentUpdate(Status.RESOLVED, "Gone", t1))
        t2 = t1 + timedelta(minutes=1)
        self.store.add_incident_update("inc_one", IncidentUpdate(Status.MONITORING, "Mitigation applied", t2))
        t3 = t2 + timedelta(minutes=1)
        resolved = self.store.add_incident_update("inc_one", IncidentUpdate(Status.RESOLVED, "Recovered", t3))
        self.assertEqual(resolved.status, Status.RESOLVED)
        self.assertEqual(resolved.resolved_at, t3)
        self.assertEqual(len(resolved.updates), 4)
        with self.assertRaises(IncidentResolvedError):
            self.store.add_incident_update("inc_one", IncidentUpdate(Status.RESOLVED, "Extra", t3 + timedelta(minutes=1)))

    def test_returns_clones(self):
        record = sample_incident("inc_clone")
        self.store.create_incident(record)
        record.updates[0] = IncidentUpdate(Status.RESOLVED, "caller mutation", T0)
        got = self.store.get_incident("inc_clone")
        self.assertEqual(got.updates[0].message, "Initial report")
        got.updates[0] = IncidentUpdate(Status.RESOLVED, "return mutation", T0)
        self.assertEqual(self.store.get_incident("inc_clone").updates[0].message, "Initial report")


if __name__ == "__main__":
    unittest.main()
