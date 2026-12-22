"""Thread-safe in-memory persistence for the demonstration service."""

from __future__ import annotations

import threading
from typing import Protocol

from .domain import (
    Incident,
    IncidentUpdate,
    Service,
    Status,
    can_transition,
    clone_incident,
)


class StoreError(Exception):
    """Base class for storage/domain errors."""


class NotFoundError(StoreError):
    pass


class AlreadyExistsError(StoreError):
    pass


class IncidentResolvedError(StoreError):
    pass


class InvalidTransitionError(StoreError):
    pass


class IncidentStore(Protocol):
    """Storage contract shared by in-memory tests and durable PostgreSQL deployments."""

    def ping(self) -> None: ...

    def create_service(self, service: Service) -> None: ...

    def get_service(self, service_id: str) -> Service: ...

    def list_services(self) -> list[Service]: ...

    def create_incident(self, record: Incident) -> None: ...

    def get_incident(self, incident_id: str) -> Incident: ...

    def list_incidents(self) -> list[Incident]: ...

    def add_incident_update(self, incident_id: str, update: IncidentUpdate) -> Incident: ...


class MemoryStore:
    """Process-local state. Lost on restart, never shared between replicas."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._services: dict[str, Service] = {}
        self._incidents: dict[str, Incident] = {}

    def ping(self) -> None:
        return None

    def create_service(self, service: Service) -> None:
        with self._lock:
            if service.id in self._services:
                raise AlreadyExistsError(service.id)
            self._services[service.id] = service

    def get_service(self, service_id: str) -> Service:
        with self._lock:
            try:
                return self._services[service_id]
            except KeyError as exc:
                raise NotFoundError(service_id) from exc

    def list_services(self) -> list[Service]:
        with self._lock:
            return [self._services[key] for key in sorted(self._services)]

    def create_incident(self, record: Incident) -> None:
        with self._lock:
            if record.id in self._incidents:
                raise AlreadyExistsError(record.id)
            self._incidents[record.id] = clone_incident(record)

    def get_incident(self, incident_id: str) -> Incident:
        with self._lock:
            try:
                return clone_incident(self._incidents[incident_id])
            except KeyError as exc:
                raise NotFoundError(incident_id) from exc

    def list_incidents(self) -> list[Incident]:
        with self._lock:
            records = [clone_incident(record) for record in self._incidents.values()]
        records.sort(key=lambda record: (-record.created_at.timestamp(), record.id))
        return records

    def add_incident_update(self, incident_id: str, update: IncidentUpdate) -> Incident:
        with self._lock:
            try:
                current = self._incidents[incident_id]
            except KeyError as exc:
                raise NotFoundError(incident_id) from exc
            if current.status is Status.RESOLVED:
                raise IncidentResolvedError(incident_id)
            if not can_transition(current.status, update.status):
                raise InvalidTransitionError(f"{current.status.value} -> {update.status.value}")
            updated = clone_incident(current)
            updated.updates.append(update)
            updated.status = update.status
            updated.updated_at = update.created_at
            if update.status is Status.RESOLVED:
                updated.resolved_at = update.created_at
            self._incidents[incident_id] = clone_incident(updated)
            return clone_incident(updated)
