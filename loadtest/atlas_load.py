#!/usr/bin/env python3
"""Small dependency-free load generator for Atlas verification runs.

Designed to run from the approved application image inside namespace atlas.
It creates one uniquely named service, then mixes reads and real incident
inserts through the public HTTP API. It never connects directly to PostgreSQL.
"""

from __future__ import annotations

import argparse
import base64
import collections
import json
import os
import random
import secrets
import threading
import time
import urllib.error
import urllib.request
from typing import Any


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction))))
    return ordered[index]


class LoadRun:
    def __init__(self, base_url: str, workers: int, duration: float, timeout: float, username: str = "", password: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.auth_header = "Basic " + base64.b64encode((username + ":" + password).encode("utf-8")).decode("ascii") if username else ""
        self.workers = workers
        self.duration = duration
        self.timeout = timeout
        self.run_id = time.strftime("%m%d%H%M%S", time.gmtime()) + secrets.token_hex(2)
        self.service_id = "load-" + self.run_id
        self.lock = threading.Lock()
        self.incident_ids: collections.deque[str] = collections.deque(maxlen=64)
        self.created_total = 0

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers=headers,
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None

    def setup(self) -> None:
        status, _ = self.request("POST", "/api/v1/services", {"id": self.service_id, "name": "Atlas load verification " + self.run_id})
        if status != 201:
            raise RuntimeError(f"setup service failed with HTTP {status}")

    def worker(self, number: int, deadline: float, stats: list[dict[str, Any]]) -> None:
        rng = random.Random(1000 + number)
        local: dict[str, Any] = {"ok": 0, "http_errors": collections.Counter(), "transport": collections.Counter(), "latencies": [], "created": 0}
        while time.monotonic() < deadline:
            started = time.perf_counter()
            try:
                choice = rng.random()
                with self.lock:
                    incident_id = rng.choice(self.incident_ids) if self.incident_ids else None
                if choice < 0.15:
                    status, _ = self.request("GET", "/api/v1/services")
                elif choice < 0.45 or incident_id is None:
                    status, created = self.request(
                        "POST",
                        "/api/v1/incidents",
                        {"service_id": self.service_id, "title": "Load verification incident %d-%d" % (number, time.monotonic_ns()), "severity": "sev3", "message": "Disposable autoscaling verification traffic"},
                    )
                    if status == 201 and isinstance(created, dict) and isinstance(created.get("id"), str):
                        with self.lock:
                            self.incident_ids.append(created["id"])
                            self.created_total += 1
                        local["created"] += 1
                elif choice < 0.72:
                    status, _ = self.request("GET", "/api/v1/incidents/" + incident_id)
                else:
                    status, _ = self.request("GET", "/api/v1/incidents?service_id=" + self.service_id)
                elapsed_ms = (time.perf_counter() - started) * 1000
                if 200 <= status < 300:
                    local["ok"] += 1
                    local["latencies"].append(elapsed_ms)
                else:
                    local["http_errors"][str(status)] += 1
            except urllib.error.HTTPError as exc:
                local["http_errors"][str(exc.code)] += 1
                exc.close()
            except Exception as exc:
                local["transport"][type(exc).__name__] += 1
        stats.append(local)

    def run(self) -> dict[str, Any]:
        self.setup()
        deadline = time.monotonic() + self.duration
        started = time.monotonic()
        stats: list[dict[str, Any]] = []
        threads = [threading.Thread(target=self.worker, args=(i, deadline, stats), daemon=True) for i in range(self.workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        elapsed = time.monotonic() - started
        latencies: list[float] = []
        status_errors: collections.Counter[str] = collections.Counter()
        transport: collections.Counter[str] = collections.Counter()
        ok = 0
        for local in stats:
            ok += local["ok"]
            latencies.extend(local["latencies"])
            status_errors.update(local["http_errors"])
            transport.update(local["transport"])
        total = ok + sum(status_errors.values()) + sum(transport.values())
        return {
            "run_id": self.run_id,
            "service_id": self.service_id,
            "base_url": self.base_url,
            "workers": self.workers,
            "basic_auth_enabled": bool(self.auth_header),
            "duration_requested_seconds": self.duration,
            "duration_actual_seconds": round(elapsed, 3),
            "requests_total": total,
            "successful_2xx": ok,
            "http_errors_total": sum(status_errors.values()),
            "http_errors_by_status": dict(status_errors),
            "transport_errors_total": sum(transport.values()),
            "transport_errors_by_type": dict(transport),
            "requests_per_second": round(total / elapsed, 2) if elapsed > 0 else 0.0,
            "incidents_created": self.created_total,
            "latency_ms": {
                "p50": round(percentile(latencies, 0.50), 2),
                "p95": round(percentile(latencies, 0.95), 2),
                "p99": round(percentile(latencies, 0.99), 2),
                "max": round(max(latencies), 2) if latencies else 0.0,
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://atlas-atlas-incident-api")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--duration", type=float, default=180.0, help="Load duration in seconds")
    parser.add_argument("--timeout", type=float, default=5.0, help="Per-request timeout seconds")
    parser.add_argument("--basic-username", default=os.getenv("ATLAS_LOAD_USERNAME", ""), help="Optional Basic auth user; prefer env ATLAS_LOAD_USERNAME")
    parser.add_argument("--basic-password", default=os.getenv("ATLAS_LOAD_PASSWORD", ""), help="Optional Basic auth secret; prefer env ATLAS_LOAD_PASSWORD")
    args = parser.parse_args()
    if bool(args.basic_username) != bool(args.basic_password):
        parser.error("both username and password must be supplied for Basic auth")
    if not 1 <= args.workers <= 128 or not 1 <= args.duration <= 1800 or not 0.2 <= args.timeout <= 60:
        parser.error("workers 1-128, duration 1-1800 seconds, timeout 0.2-60 seconds")
    result = LoadRun(args.base_url, args.workers, args.duration, args.timeout, args.basic_username, args.basic_password).run()
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
