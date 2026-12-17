"""Concurrency-safe Prometheus text metrics."""

from __future__ import annotations

import json
import threading
from collections import defaultdict


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._incidents_opened = 0
        self._incident_updates = 0
        self._open_incidents = 0

    def observe(self, route: str, method: str, status: int) -> None:
        with self._lock:
            self._requests[(route, method, status)] += 1

    def record_incident_opened(self) -> None:
        with self._lock:
            self._incidents_opened += 1
            self._open_incidents += 1

    def record_incident_update(self, resolved: bool) -> None:
        with self._lock:
            self._incident_updates += 1
            if resolved and self._open_incidents > 0:
                self._open_incidents -= 1

    def render(self, version: str) -> str:
        with self._lock:
            requests = sorted(self._requests.items())
            opened = self._incidents_opened
            updates = self._incident_updates
            open_count = self._open_incidents

        lines = [
            "# HELP atlas_build_info Build information for the running Atlas Incident API.",
            "# TYPE atlas_build_info gauge",
            f"atlas_build_info{{version={json.dumps(version)}}} 1",
            "# HELP atlas_http_requests_total Total HTTP requests handled, grouped by route, method, and status.",
            "# TYPE atlas_http_requests_total counter",
        ]
        for (route, method, status), count in requests:
            lines.append(
                "atlas_http_requests_total{method=%s,route=%s,status=%s} %d"
                % (json.dumps(method), json.dumps(route), json.dumps(str(status)), count)
            )
        lines.extend(
            [
                "# HELP atlas_incidents_opened_total Total incidents created successfully.",
                "# TYPE atlas_incidents_opened_total counter",
                f"atlas_incidents_opened_total {opened}",
                "# HELP atlas_incident_updates_total Total accepted incident status updates.",
                "# TYPE atlas_incident_updates_total counter",
                f"atlas_incident_updates_total {updates}",
                "# HELP atlas_incidents_open Incidents that have not reached the resolved status.",
                "# TYPE atlas_incidents_open gauge",
                f"atlas_incidents_open {open_count}",
            ]
        )
        return "\n".join(lines) + "\n"
