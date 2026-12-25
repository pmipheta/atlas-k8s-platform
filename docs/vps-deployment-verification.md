# VPS demo deployment — verified 2026-12-26 02:02 +07

This records the persistent portfolio demo deployed on the user's existing Linux VPS. It is separate from the AWS reference architecture and its failover evidence.

## Deployed endpoint

- **Console:** <https://atlas.srv1971066.hstgr.cloud/ui>
- **Hostname:** `atlas.srv1971066.hstgr.cloud` → `187.53.138.41`
- **Runtime host:** `srv1971066`, x86_64 Linux 6.8, Docker 29 with Compose
- **Source branch before merge:** `feat/vps-demo-architecture`
- **Image:** local `atlas-api:vps-demo`, built natively from `app/` on the VPS, architecture `amd64`
- **Compose project:** `atlas`, isolated networks `atlas_backend` (internal) and `atlas_edge`, volume `atlas_pgdata`
- **Traefik:** existing host-mode instance discovers the app labels; no Traefik restart or config-file edit
- **TLS:** Let's Encrypt, certificate subject/SAN `atlas.srv1971066.hstgr.cloud`, TLSv1.3, notAfter 2027-03-25
- **HTTP:** plain HTTP → 301 → `https://atlas.srv1971066.hstgr.cloud/ui`

Credentials and the private environment file are intentionally not included here or in Git. The operator password is shared privately with the owner.

## Verification results

| Check | Result |
|---|---|
| Unauthenticated public `/ui` | **401** at Traefik Basic Auth |
| Authenticated public `/ui` | **200**, HTML contains `color-scheme: light` and console title |
| Authenticated `/healthz` | **200** ok |
| App container | healthy, UID 10001 image default, read-only rootfs, dropped capabilities, no published host port |
| PostgreSQL container | healthy, port 5432 internal only, persistent named volume |
| Migration one-shot | exit 0; `database_migrations_complete runtime_role=atlas_runtime privileges=least-privilege` |
| Runtime role flags | `rolsuper=false`, `rolcreatedb=false`, `rolcreaterole=false`, `rolbypassrls=false` |
| Runtime grants | `services: INSERT,SELECT`; `incidents: INSERT,SELECT,UPDATE`; `incident_updates: INSERT,SELECT`; no DELETE/DDL/ledger |
| Seed via public HTTPS API | **5 services**, **7 incidents**, **19 timeline entries**; 19 includes opening messages plus appended updates |
| Backup | `/home/deployer/atlas-backups/atlas-initial.dump`, logical custom format, mode 0600 |
| Persistence | stopped/recreated the isolated Atlas Compose stack without removing volumes; public API still returned **5 / 7 / 19** |
| Scope isolation | only `atlas_*` project resources changed; existing Traefik remains the shared ingress and the other VPS projects were not modified |

## Deployment issues found and fixes

1. **Migration could not import the package.** The first compose run started PostgreSQL healthy, but the migration container exited 1 with `ModuleNotFoundError`. The app package lives in the image working/Python path `/app`, while the script was mounted at `/deploy`. Fixed by mounting it at `/app/bootstrap_runtime.py` (commit `3cc04eb`); migration then applied the schema and provisioned the restricted runtime role.
2. **Secret scanner false positive.** Gitleaks flagged the earlier descriptive local image tag (a version-plus-architecture suffix) as a high-entropy generic API key. No credential was present; renamed the local deployment tag to `atlas-api:vps-demo` (commit `f57e9e3`). CI secret scan passed.

## Operational notes

The VPS profile is a single-host portfolio demo, not a claim of RDS-level availability. Keep the logical backups off-host; the initial backup is on the same host only. The AWS Terraform still represents the verified secure/reliable reference architecture; its paid resources remain destroyed after evidence collection.

## Public read-only + admin-write update — verified 2026-12-26 02:26 +07

The initial deployment above protected **every** route with Basic Auth. At owner request, the console was changed to allow anonymous viewing while keeping all mutations behind an administrator password.

### Implementation

- App/chart source is **0.8.1**; VPS image was rebuilt on the VPS as `atlas-api:vps-demo` with `VERSION=0.8.1-vps`.
- Traefik now has two HTTPS routers sharing the same Let's Encrypt resolver and Atlas service:
  - `atlas-vps-public`: `Host(atlas.srv1971066.hstgr.cloud)` plus GET/HEAD/OPTIONS and an explicit allowlist of read paths (`/`, `/ui`, `/api/v1/services`, `/api/v1/incidents`, `/healthz`, `/readyz`). It has no Basic Auth middleware.
  - `atlas-vps-admin`: POST/PUT/PATCH/DELETE or `/api/v1/admin/session`, protected by bcrypt Basic Auth.
- `GET /api/v1/admin/session` is the tab-session capability probe. It returns `{"authenticated":true}` only when the request reaches the backend through an allowed path. In the VPS profile Traefik only forwards that path through the authenticated admin router.
- The UI starts as **Read-only demo**, hides Register/Open controls, omits the timeline update form, and shows **Admin sign in**. After a successful probe, the credential token is kept only in the browser tab's `sessionStorage`; Sign out clears it and restores read-only mode. The token is never placed in the URL or logs.
- Application auth is still disabled in the VPS Compose profile; **Traefik's write/admin router is the enforcement boundary**, not CSS or hidden buttons.

### Live public checks

| Check | Result |
|---|---|
| Anonymous HTTPS `GET /ui` | **200**; includes Read-only demo label, `admin-dialog`, and write buttons rendered with `hidden` |
| Anonymous `GET /ui/app.js` | **200**; contains admin-session probe and sessionStorage; still no `innerHTML` |
| Anonymous `GET /api/v1/services` | **200**, count **5** |
| Anonymous `GET /api/v1/incidents` | **200**, count **7** |
| Anonymous `GET /api/v1/admin/session` | **401** |
| Anonymous `POST /api/v1/services` | **401**; service count stayed **5** |
| Anonymous `DELETE /api/v1/incidents/whatever` | **401** |
| Wrong-password admin probe | **401** |
| Correct-password admin probe | **200**, `{"authenticated": true}` |
| Correct-password `POST /api/v1/services` | **201** for temporary `auth-smoke-test`; list count became **6** |
| Cleanup of smoke-test row | Deleted through admin PostgreSQL session; service count restored to **5** |
| Data retained | Existing 5 services, 7 incidents, 19 updates remain; Postgres and app healthy; migration exited 0 |

Unit validation: Python suite **64 tests discovered, 48 passed, 16 local PostgreSQL tests skipped**; JavaScript syntax check passed; CI runs full PostgreSQL tests. The credential itself is managed privately and is not present in Git, logs, HTML input defaults, or this evidence.
