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
