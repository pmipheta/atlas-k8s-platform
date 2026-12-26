# Atlas Incident API

Atlas Incident API is a small incident-management service written in Python with FastAPI. It provides a realistic operational workload for the Atlas Kubernetes Platform: teams register services, open incidents with severities, append timestamped updates, and move incidents through a controlled lifecycle. The service includes liveness and readiness probes, structured JSON logs, Prometheus metrics, request validation, and graceful draining.

## Status

**Current source version: 0.8.1.** Includes bounded PostgreSQL pooling, event-loop offload for outage liveness, optional HTTP Basic authentication, and a light-only operator console redesigned with a documented design system. The 0.8.1 console supports a **public read-only demo view** plus **Admin sign in** for mutations; the VPS profile enforces Basic Auth at Traefik on writes only and keeps the admin token in tab-scoped session storage. **Live failover verified on 0.8.0 (2026-12-25):** original Pods restartCount0, health200 throughout, authenticated load succeeded with transient errors and all1778 incidents persisted. See [verified live record](../docs/resilience-verified.md), [VPS deployment record](../docs/vps-deployment-verification.md), [architecture](../docs/architecture.md), [UI design](../docs/ui-design.md).

The service is covered by Python unit,HTTP and PostgreSQL integration tests using unittest and FastAPI TestClient. Latest recorded run: **64 tests discovered,48 passed and16 PostgreSQL tests skipped** (see the VPS verification). GitHub Actions runs the full suite against real postgres:17.7,including pooling,restricted-role and RDS-like non-superuser regression checks.

**Storage modes:** default ${ATLAS_STORE_BACKEND=memory} keeps data in process memory; restarting loses records and replicas do not share it. Set ${ATLAS_STORE_BACKEND=postgres} with an explicit ${DATABASE_URL} to use shared durable PostgreSQL. PostgreSQL mode requires a reachable database before startup completes. Multi-replica PostgreSQL was verified with up to four live replicas; memory mode must remain single-replica.

## Domain model

- **Service:** a registered system with a stable lowercase ID, display name, optional description, and creation time.
- **Incident:** a problem affecting one registered service, with a generated ID, title, severity, status, timestamps, optional resolution time, and ordered timeline of updates.
- **Severity:** sev1, sev2, sev3, or sev4. Parsed case-insensitively and stored in lowercase.
- **Status:** investigating, identified, monitoring, or resolved. Parsed case-insensitively and stored in lowercase.
- **Update:** a timestamped status and message appended to an incident timeline.

### Incident lifecycle

New incidents start as **investigating** with an initial timeline entry. Updates may remain at the same status or move forward; they may not move backward. **Resolved** is terminal, so further updates return HTTP 409.

| Current status | Allowed update statuses |
|---|---|
| investigating | investigating, identified, monitoring, resolved |
| identified | identified, monitoring, resolved |
| monitoring | monitoring, resolved |
| resolved | none — terminal |

Skipping stages is allowed, for example investigating straight to resolved for a brief incident. The memory store checks and applies transitions under one lock, so concurrent requests cannot bypass the rules.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | / | Service name, version, and status |
| GET | /healthz | Liveness probe: process is running |
| GET | /readyz | Readiness probe: ready for traffic; 503 while draining or if storage is unavailable |
| GET | /metrics | Prometheus text metrics |
| GET | /ui | Static operator console |
| GET | /ui/app.js | Console JavaScript |
| GET | /ui/style.css | Console styles |
| GET | /api/v1/admin/session | Tab-session capability probe; returns `{"authenticated":true}` when the request reaches the app (the VPS profile only forwards it through the authenticated admin router) |
| POST | /api/v1/services | Register a service |
| GET | /api/v1/services | List registered services sorted by ID |
| GET | /api/v1/services/{id} | Retrieve one registered service |
| POST | /api/v1/incidents | Open an incident for a registered service |
| GET | /api/v1/incidents | List incidents newest first, optionally filtered |
| GET | /api/v1/incidents/{id} | Retrieve one incident and its timeline |
| POST | /api/v1/incidents/{id}/updates | Append a status update |

FastAPI also exposes interactive documentation at /docs and the schema at /openapi.json. When `ATLAS_AUTH_REQUIRED=true`, all routes except `/healthz` and `/readyz` require HTTP Basic authentication. The custom operational endpoints above return the documented JSON shapes.

All write endpoints require **Content-Type: application/json**, reject unknown fields and multiple JSON values, and limit the request body to 8 KiB. Request and response field names use snake_case consistently.

### Register a service

POST /api/v1/services

~~~json
{"id":"payments","name":"Payments API","description":"Card payment processing"}
~~~

Success returns **201 Created**, a Location header, and the normalized service. Constraints:

- **id:** 2-32 characters, starts with a lowercase letter, then lowercase letters, digits, or hyphens. Duplicate IDs return 409.
- **name:** trimmed, 2-80 characters, single line with no control characters.
- **description:** optional, trimmed, at most 280 characters, no control characters.

### Open an incident

POST /api/v1/incidents

~~~json
{
  "service_id": "payments",
  "title": "Checkout errors elevated",
  "severity": "sev2",
  "message": "Customers are seeing HTTP 503 responses"
}
~~~

The message is optional; if omitted or blank, the initial investigating entry reads **Incident opened.** A successful creation returns **201 Created** with a Location header and the incident:

~~~json
{
  "id": "inc_0123456789abcdef",
  "service_id": "payments",
  "title": "Checkout errors elevated",
  "severity": "sev2",
  "status": "investigating",
  "created_at": "2026-12-17T00:00:00Z",
  "updated_at": "2026-12-17T00:00:00Z",
  "updates": [
    {
      "status": "investigating",
      "message": "Customers are seeing HTTP 503 responses",
      "created_at": "2026-12-17T00:00:00Z"
    }
  ]
}
~~~

A resolved incident includes **resolved_at**. Request constraints:

- **service_id:** must identify an already registered service; otherwise 422.
- **title:** trimmed, 3-120 characters, no control characters.
- **severity:** sev1, sev2, sev3, or sev4.
- **message:** optional for creation, at most 2,000 characters. Newlines, carriage returns, and tabs are allowed; other control characters are rejected.

Incident IDs are **inc_** followed by 16 hexadecimal characters from eight cryptographically random bytes (secrets.token_hex). Generation is retried if an ID exists or is blank, up to five attempts.

### Append an update

POST /api/v1/incidents/{id}/updates

~~~json
{"status":"identified","message":"Database connection pool exhausted"}
~~~

Message is required for updates and must be 1-2,000 characters after trimming. A valid transition returns **200 OK** and the complete updated incident. Invalid lifecycle transitions return **409 Conflict** with invalid incident status transition or incident is resolved and cannot be updated. Unknown incidents return **404**.

### List and filter incidents

GET /api/v1/incidents

Results are sorted by creation time newest first, with ID as a deterministic tie-breaker. The response contains incidents and count.

Supported query parameters, which may be combined:

- **status:** open (all non-resolved incidents), investigating, identified, monitoring, or resolved.
- **service_id:** a valid service ID; returns only that service's incidents. An unregistered but valid ID returns an empty list.

Unknown query parameters return 400. Invalid filter values return 422. There is no pagination yet; the in-memory demonstration store is intentionally small.

## Errors and observability

Errors use the consistent JSON shape **{"error":"message"}**. Validation failures return 422, malformed requests return 400, missing resources return 404, lifecycle/duplicate conflicts return 409, oversized bodies return 413, and wrong media types return 415. Internal failures return generic messages without backend details.

- Every response includes X-Request-ID (16 random hexadecimal characters), X-Content-Type-Options: nosniff, and Referrer-Policy: no-referrer.
- The JSON log formatter writes structured events to stdout. Startup/shutdown log messages are server_started and server_stopped. Each handled request produces an http_request event with request ID, route template, method, path, status, and duration.
- **atlas_build_info{version}** is a gauge set to 1.
- **atlas_http_requests_total{method,route,status}** counts handled requests by FastAPI route template, method, and status. Scraping /metrics does not count itself.
- **atlas_incidents_opened_total** counts incidents created successfully.
- **atlas_incident_updates_total** counts accepted updates; rejected validation/transitions are not counted.
- **atlas_incidents_open** is the current count of incidents not yet resolved.

On SIGINT or SIGTERM, Uvicorn's graceful shutdown waits up to SHUTDOWN_TIMEOUT. The custom server hook sets the draining event first, so readiness returns 503 draining while liveness remains healthy. Production Kubernetes rollouts should also use preStop delay and generous termination grace periods because a single process cannot finish draining its own final request after running its signal handler.

## Configuration

| Variable | Default | Description |
|---|---|---|
| PORT | 8080 | TCP port to listen on |
| SHUTDOWN_TIMEOUT | 10s | Positive duration no greater than 60s, using seconds such as 5s or 10s |
| ATLAS_VERSION | package version 0.8.1 | Version reported by service info and atlas_build_info. The Dockerfile maps build argument VERSION to this variable |
| ATLAS_STORE_BACKEND | memory | Storage backend: memory or postgres |
| DATABASE_URL | empty | Required when backend is postgres; libpq DSN. Supply through a secret, never commit it; hidden from config repr and application logs |
| DB_CONNECT_TIMEOUT | 5 | Integer seconds from 1 to 30 for database connection attempts |
| DATABASE_SECRET_ARN | empty | Optional Pod Identity setting: approved AWS Secrets Manager ARN containing JSON `username` and `password`. If set, DATABASE_URL must be absent; the SDK resolves credentials at startup through the workload IAM role (EKS Pod Identity). URL-encoded TLS DSN stays in memory and is not logged. |
| DATABASE_MIGRATE_ON_STARTUP | true | true or false. Set false on restricted runtime Pods so the serving process never attempts schema migrations. Helm runtime mode sets false automatically. |
| DB_HOST | empty | Private RDS hostname required when DATABASE_SECRET_ARN is set |
| DATABASE_ADMIN_URL | empty | Migration CLI only: explicit admin DSN for local/controlled use. Mutually exclusive with DATABASE_ADMIN_SECRET_ARN; never pass it to the serving deployment. |
| DATABASE_ADMIN_SECRET_ARN | empty | Migration CLI only: Secrets Manager ARN holding the RDS admin credential; requires DB_HOST and the other DB settings. |
| DATABASE_RUNTIME_SECRET_ARN | empty | Migration CLI only: Secrets Manager ARN holding JSON username/password for the restricted runtime role. Username must match DATABASE_RUNTIME_ROLE. |
| DATABASE_RUNTIME_ROLE | atlas_runtime | Migration CLI runtime role name. It is provisioned with explicit table and sequence grants only. |
| DB_PORT | 5432 | PostgreSQL port |
| DB_NAME | atlas | PostgreSQL database |
| DB_SSLMODE | require | require, verify-ca, or verify-full; disabling TLS is rejected for this credential path |
| AWS_REGION | ap-southeast-2 | Region for the Secrets Manager client; follows AWS SDK credential chain |

## Run locally

Requirements: Python 3.13 or newer. Production dependencies are pinned in requirements.txt; test dependencies are in requirements-dev.txt.

~~~powershell
cd app
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m compileall -q atlas_incident tests
$env:PORT = "8080"
$env:ATLAS_VERSION = "v0.4.0-local"
$env:ATLAS_STORE_BACKEND = "memory"
python -m atlas_incident
~~~

In another PowerShell window:

~~~powershell
$base = "http://localhost:8080"
curl.exe -i -X POST "$base/api/v1/services" -H "Content-Type: application/json" -d '{"id":"payments","name":"Payments API"}'
curl.exe -i -X POST "$base/api/v1/incidents" -H "Content-Type: application/json" -d '{"service_id":"payments","title":"Checkout errors elevated","severity":"sev2"}'
curl.exe -i -X POST "$base/api/v1/incidents/<incident-id>/updates" -H "Content-Type: application/json" -d '{"status":"identified","message":"Database pool exhausted"}'
curl.exe -i "$base/api/v1/incidents?status=open&service_id=payments"
curl.exe "$base/metrics"
~~~

Replace <incident-id> with the ID returned by the create call. Use curl.exe rather than the PowerShell curl alias for GNU-style flags.

## Container image

Build a Linux image for the local machine architecture:

~~~powershell
docker build --build-arg VERSION=v0.3.0-local -t atlas-api:v0.3.0-local app
docker run --rm -p 8080:8080 -e PORT=8080 atlas-api:v0.3.0-local
~~~

Build an ARM64 Linux image for future Graviton workers with Buildx:

~~~powershell
docker buildx build --platform linux/arm64 --build-arg VERSION=v0.3.0-local -t atlas-api:v0.3.0-local-arm64 --load app
~~~

The image uses python:3.13-slim in a multi-stage build, installs pinned dependencies into an isolated prefix, copies only the application package into the runtime, and runs as unprivileged UID 10001. The local amd64 build command was verified on 2026-12-17: Docker Desktop completed 18/18 build steps and created atlas-api:v0.3.0-local. Docker inspect while the temporary smoke container was running reported user=10001, image=atlas-api:v0.3.0-local, status=running. The smoke container was then stopped and removed with --rm.

The ARM64 Buildx command was also verified: Docker built 18/18 steps for a separate image atlas-api:v0.3.0-local-arm64, inspected as arch=arm64, os=linux, user=10001. Its temporary container ran under emulation on the amd64 host and passed the complete HTTP lifecycle smoke test. It was stopped and removed, and the published port was confirmed closed. Both images remain local to this Docker engine; neither is in ECR or another registry yet.

## Database migration and runtime role

The serving API and schema authority can use different credentials:

```powershell
# One-shot privileged migration / role operation (admin credential process)
python -m atlas_incident.db_migrate

# Serving API process (restricted credential only)
$env:ATLAS_STORE_BACKEND='postgres'
$env:DATABASE_SECRET_ARN='<runtime-secret-arn>'
$env:DATABASE_MIGRATE_ON_STARTUP='false'
# DB_HOST, DB_PORT, DB_NAME, DB_SSLMODE and AWS_REGION as usual
python -m atlas_incident
```

The migration process uses admin credentials to apply migrations, then creates or rotates `atlas_runtime` and resets its explicit least-privilege grants. The runtime role can read/write only the data operations the API needs; schema changes, role administration, TRUNCATE/DELETE and migration-ledger access are denied. See [security hardening notes](../docs/hardening-ci.md).
