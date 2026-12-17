"""Domain types and incident lifecycle rules for Atlas Incident API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Severity(str, Enum):
    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"
    SEV4 = "sev4"


class Status(str, Enum):
    INVESTIGATING = "investigating"
    IDENTIFIED = "identified"
    MONITORING = "monitoring"
    RESOLVED = "resolved"


_STATUS_RANK = {
    Status.INVESTIGATING: 0,
    Status.IDENTIFIED: 1,
    Status.MONITORING: 2,
    Status.RESOLVED: 3,
}


def parse_severity(raw: str) -> Severity:
    """Parse sev1-sev4 case-insensitively."""
    try:
        return Severity(str(raw).strip().lower())
    except ValueError as exc:
        raise ValueError("severity must be one of sev1, sev2, sev3, or sev4") from exc


def parse_status(raw: str) -> Status:
    """Parse an incident lifecycle status case-insensitively."""
    try:
        return Status(str(raw).strip().lower())
    except ValueError as exc:
        raise ValueError("status must be investigating, identified, monitoring, or resolved") from exc


def can_transition(current: Status, target: Status) -> bool:
    """Statuses move forward or stay equal; resolved is terminal."""
    if current not in _STATUS_RANK or target not in _STATUS_RANK:
        return False
    if current is Status.RESOLVED:
        return False
    return _STATUS_RANK[target] >= _STATUS_RANK[current]


@dataclass(frozen=True, slots=True)
class Service:
    id: str
    name: str
    description: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class IncidentUpdate:
    status: Status
    message: str
    created_at: datetime


@dataclass(slots=True)
class Incident:
    id: str
    service_id: str
    title: str
    severity: Severity
    status: Status
    created_at: datetime
    updated_at: datetime
    updates: list[IncidentUpdate] = field(default_factory=list)
    resolved_at: datetime | None = None


def clone_incident(record: Incident) -> Incident:
    return Incident(
        id=record.id,
        service_id=record.service_id,
        title=record.title,
        severity=record.severity,
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
        resolved_at=record.resolved_at,
        updates=list(record.updates),
    )
