#!/usr/bin/env python3
"""Idempotently seed realistic demo records through the public authenticated API.

Run from a trusted terminal with ATLAS_DEMO_PASSWORD in the environment. The
password is sent only in the HTTPS Basic Authorization header and is never
printed. No direct database access is used.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

SERVICES = [
    {"id": "payments", "name": "Payments API", "description": "Card authorization, capture and refund processing."},
    {"id": "storefront", "name": "Storefront Web", "description": "Customer checkout and account pages."},
    {"id": "identity", "name": "Identity Service", "description": "SSO, sessions and access token issuance."},
    {"id": "search", "name": "Search Service", "description": "Product discovery, filters and recommendations."},
    {"id": "notifications", "name": "Notification Service", "description": "Email and push delivery for critical account events."},
]
EXAMPLES = [
    ("payments", "Card authorization latency above SLO", "sev1",
     "Alert: p95 authorization latency exceeded 1.8 seconds for five minutes. Investigating gateway and database timings.",
     [("investigating", "Dashboards show elevated database CPU and connection waits; checkout requests are still completing.")]),
    ("storefront", "Checkout confirmation retries elevated", "sev2",
     "Confirmation workers are retrying downstream timeouts after orders complete. Checking queue depth and error rate.",
     [("identified", "Downstream notification worker timeouts identified as the main cause."),
      ("monitoring", "Retry queue drained after workers recovered; error rate is falling and we are monitoring.")]),
    ("identity", "Intermittent token refresh failures", "sev2",
     "Storefront clients reported intermittent token refresh failures. Some sessions expired unexpectedly.",
     [("identified", "An invalid signing key on one identity replica was identified."),
      ("monitoring", "Key rotation completed; no new refresh failures during the observation window."),
      ("resolved", "Token refresh success rate returned to baseline and stayed stable.")]),
    ("search", "Product search results missing recent updates", "sev3",
     "Newly changed product names and prices are not appearing consistently in search results.",
     [("investigating", "Initial checks point to a delayed search index update; current index lag is being measured.")]),
    ("notifications", "Duplicate password reset emails", "sev4",
     "Some customers received the same password reset email twice after the recent mail worker deployment.",
     [("identified", "A retry configuration change was identified in the notification delivery worker."),
      ("resolved", "Previously duplicated jobs were drained and delivery now reports exactly one message per request.")]),
    ("payments", "Refund status page delayed", "sev2",
     "The customer refund status page is showing older states than the payment ledger for some transactions.",
     [("identified", "A delayed read replica is serving refund status queries; failover to the primary is being prepared.")]),
    ("identity", "Elevated login latency for SSO users", "sev3",
     "SSO login latency increased after a regional network path change. Password logins are unaffected.",
     [("identified", "Network path to the identity provider showed packet loss on one route."),
      ("monitoring", "Traffic moved to the healthy route; login latency is improving, watching for recurrence.")]),
]


def main() -> int:
    base = os.environ.get("ATLAS_DEMO_URL", "https://atlas.srv1971066.hstgr.cloud").rstrip("/")
    username = os.environ.get("ATLAS_DEMO_USER", "atlas")
    password = os.environ.get("ATLAS_DEMO_PASSWORD", "")
    if not password:
        print("ATLAS_DEMO_PASSWORD is required", file=sys.stderr)
        return 2
    authorization = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()

    def request(method: str, path: str, body: dict | None = None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Authorization": authorization}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{method} {path} returned HTTP {exc.code}") from None

    for service in SERVICES:
        _, listing = request("GET", "/api/v1/services")
        if not any(row["id"] == service["id"] for row in listing["services"]):
            status, _ = request("POST", "/api/v1/services", service)
            if status != 201:
                raise RuntimeError("service creation did not return 201")

    for service_id, title, severity, message, updates in EXAMPLES:
        query = urllib.parse.urlencode({"service_id": service_id})
        _, listing = request("GET", "/api/v1/incidents?" + query)
        existing = next((row for row in listing["incidents"] if row["title"] == title), None)
        if existing is None:
            request("POST", "/api/v1/incidents", {
                "service_id": service_id, "title": title, "severity": severity, "message": message,
            })
            _, listing = request("GET", "/api/v1/incidents?" + query)
            existing = next(row for row in listing["incidents"] if row["title"] == title)
        seen = {row["message"] for row in existing["updates"]}
        resume = 0
        for index, (_, update_message) in enumerate(updates):
            if update_message in seen:
                resume = index + 1
        for new_status, update_message in updates[resume:]:
            request("POST", f"/api/v1/incidents/{existing['id']}/updates", {
                "status": new_status, "message": update_message,
            })

    _, services = request("GET", "/api/v1/services")
    _, incidents = request("GET", "/api/v1/incidents")
    print(f"services={services['count']} incidents={incidents['count']}")
    for row in incidents["incidents"]:
        print(f"{row['severity']} {row['status']} updates={len(row['updates'])} {row['id']} {row['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
