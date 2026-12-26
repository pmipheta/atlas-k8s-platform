# Durable PostgreSQL storage

Local engineering evidence · 2026-12-22

## Scope and status

Atlas Incident API now supports a PostgreSQL persistence backend for shared, durable data. Verification happened in two stages: (1) this local engineering record, including real portable PostgreSQL tests and logical backup/restore without AWS resources; then (2) an approved timed AWS session on EKS and RDS with TLS, Pod replacement, multi-replica sharing, RDS snapshot restoration to a separate instance, and verified cleanup. See [AWS durability verification](durability-verification.md). This page preserves the local design and evidence; the cleaned-up earlier application v0.3.0 / chart 0.1.0 EKS record remains in [the EKS deployment record](eks-verification.md).

| Component | Local durability state |
|---|---|
| Application | Version 0.4.0 source; memory remains default for fast local tests |
| PostgreSQL backend | Implemented using psycopg 3.3.10 binary / PostgreSQL 17.7 local test clusters |
| Helm chart | Version 0.2.0, appVersion 0.4.0; strict lint and rendering passed |
| Automated tests | **28 passed, zero skipped**: 21 unit/config/memory/HTTP + 7 live PostgreSQL integration tests |
| Logical backup/restore | **Verified locally** by applying a custom-format dump to a separate fresh cluster after the original server stopped |
| Container image | Not rebuilt or pushed for 0.4.0 yet; existing ECR image remains verified v0.3.0-arm64 |
| Amazon RDS | **Verified on AWS then retired:** PostgreSQL 17.7 db.t4g.micro private TLS, persistence, Pod replacement, multi-replica sharing and snapshot restore to a separate instance; paid resources deleted. See [AWS durability evidence](durability-verification.md) |

## Storage design

PostgreSQL schema migration version 1 creates four tables:

- **services:** primary key, display name, description, creation timestamp
- **incidents:** primary key, foreign key to registered service, title, constrained severity/status, creation/update timestamps, optional resolution timestamp
- **incident_updates:** identity primary key, incident foreign key, constrained status, message, creation timestamp; append-only through the API
- **atlas_schema_migrations:** applied migration version/name/time

Constraints enforce valid severities/statuses and require `resolved_at` exactly when status is resolved. Services with incidents cannot be deleted accidentally because the foreign key uses `ON DELETE RESTRICT`. Deleting an incident would cascade to its updates, but the API exposes no delete operation.

Indexes cover incident listing order `(created_at DESC, id ASC)`, service/status filters, and ordered timeline lookups.

## Transaction and concurrency behavior

- Each store method opens a short explicit transaction; no database connection is shared between threads.
- Creating an incident and its opening update is atomic. A duplicate or unknown service rolls back without orphan rows.
- Updating an incident locks its row with `SELECT … FOR UPDATE`. The current status is checked inside that transaction before appending and changing the parent record.
- Two concurrent requests that both attempt to resolve the same incident produce **one accepted update and one 409 conflict**. No duplicate terminal event is committed.
- Validation/domain conflicts are mapped to existing API behavior; unexpected database details stay internal and the API returns a generic error.

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `ATLAS_STORE_BACKEND` | `memory` | `memory` or `postgres` |
| `DATABASE_URL` | empty | Required for Postgres; libpq DSN such as `postgresql://USER:PASSWORD@HOST:5432/atlas?sslmode=require` |
| `DB_CONNECT_TIMEOUT` | `5` | Integer 1–30 seconds |
| `ATLAS_VERSION` | package 0.4.0 | Displayed build version |

The DSN is excluded from dataclass repr and is never logged by the application. Misconfiguration returns a safe startup failure with error type only; it does not echo the connection string. Database credentials are to be supplied through a Secret, not values files, source code, Terraform state or Git.

On startup with Postgres selected, the app runs pending migrations transactionally under a PostgreSQL advisory lock before accepting traffic. Repeating migrations is harmless. A running process opens per-operation connections, so connection errors surface as generic 500 responses for writes/reads and 503 for `/readyz`; `/healthz` remains a liveness signal. This simple connection strategy is not a tuned production pool and no connection pool load test has been performed.

## Helm configuration

Chart 0.2.0 adds:

```yaml
store:
  backend: postgres
  existingSecret: atlas-db-credentials
  databaseUrlKey: DATABASE_URL
```

The chart references the existing Secret through `valueFrom.secretKeyRef`; it does **not** create or print that Secret. The Secret must be created separately through the deployment secret workflow. Default `store.backend=memory` renders no database URL variable. Schema validation requires a non-empty `existingSecret` when `postgres` is selected. Keep `replicaCount=1` until a real multi-replica load test is completed, even though Postgres enables shared consistency.

The ServiceAccount still does not mount a Kubernetes API token. Workload identity for AWS services is now implemented through EKS Pod Identity and documented in the security design notes; no workload IAM permissions or database secret manager integration are claimed here.

## Local functional test evidence

Run unit tests from `app`:

```powershell
python -m compileall -q atlas_incident tests
python -m unittest discover -s tests -v
```

Without a database URL, PostgreSQL integration tests are skipped. For the verified local run, a disposable PostgreSQL 17.7 cluster listened only on localhost; `atlas_test` was created, and tests ran with:

```powershell
$env:TEST_DATABASE_URL = "postgresql://atlas@127.0.0.1:55432/atlas_test"
python -m unittest discover -s tests -v
```

The integration tests **truncate tables** and refuse any database name not ending in `_test`. Use only throwaway local infrastructure; never point `TEST_DATABASE_URL` at RDS or another database with data you care about.

Final observed result on 2026-12-22:

```text
Ran 28 tests in 6.667s
OK
```

The seven live PostgreSQL tests cover:

1. Idempotent migrations and connection ping
2. Service and incident roundtrip, ordering, duplicate and unknown-service constraints
3. Full lifecycle persistence including two same-status notes, terminal resolved timestamp, and rejected transitions leaving row counts unchanged
4. Data shared across independent store objects
5. Two concurrent resolutions: exactly one wins, one gets `IncidentResolvedError`, final timeline has one closure
6. HTTP API writes read back through a new application and new store instance
7. Real PostgreSQL driver failure: `/readyz` returned 503 not_ready and `/healthz` stayed 200 while a password sentinel did not appear in captured logs

The four new configuration tests and all 17 existing tests also pass. During local test development, an orphan-incident fixture initially used a valid service; the fixture was corrected to a genuinely missing service and the full suite then passed. No application defect was concealed.

## Backup and restore exercise

Only disposable local clusters were used. The procedure:

1. Created application schema via migration and added one service and two incidents through the real HTTP API. Incident `inc_backup_one` moved investigating → identified → monitoring → resolved with four timeline entries; `inc_backup_two` remained investigating with one opening entry.
2. Captured a custom-format logical backup with `pg_dump --format=custom --no-owner --no-privileges`.
3. Stopped the original PostgreSQL server on port **55432** and confirmed no portable PostgreSQL processes or listeners remained.
4. Initialized a completely separate empty PostgreSQL 17.7 cluster on port **55433**.
5. Restored with `pg_restore --exit-on-error --no-owner --no-privileges --single-transaction` into empty database `atlas_restore`.

Observed recovery evidence:

| Check | Verified result |
|---|---|
| Backup type | PostgreSQL custom-format dump |
| Backup size | **8,559 bytes** (small smoke dataset) |
| Backup SHA-256 | `18b42e44a6f425c5bb19b74d2554a7335ba71e7022345be0a360aa9ee71b9400` |
| Original server | Stopped; ports 55432 and 55433 confirmed closed after exercise |
| Restore target | Separate newly initialized local cluster on 127.0.0.1:55433 |
| pg_restore exit | **0** |
| Local restore elapsed | **0.204 seconds** |
| Restored tables | `services`, `incidents`, `incident_updates`, `atlas_schema_migrations` |
| Restored rows before validation writes | services 1, incidents 2, updates 5, migrations 1 |
| API readiness on restored DB | `/readyz` returned `ready` |
| Service | `payments` / “Payments API” / original description preserved |
| Resolved incident | `inc_backup_one`, status `resolved`, four original updates, `resolved_at = 2026-12-22T14:26:15.586045Z` |
| Original message timeline | Checkout failures reported → Pool exhausted → Pool restarted → Checkout healthy |
| Open incident | `inc_backup_two`, status `investigating`, one opening update |
| Filters after restore | resolved count 1; open count 1 |
| Terminal rule after restore | Resolving already-resolved incident returned HTTP **409** |
| New update after restore | Accepted on `inc_backup_two`: status identified, second timeline entry persisted |
| New incident after restore | Created `inc_84d3e8d9b2f19973` with status investigating and default opening update |
| Counts after new writes | services 1, incidents 3, incident_updates 7, migrations 1 |
| Restored identity sequence | Highest update id 7; next identity generated 8 without collision |
| Idempotent migration rerun on restored DB | Completed without error; migration count remained 1 |

The first harness attempt used `DROP DATABASE … WITH (FORCE)` on the same server, which was denied by the sandbox’s process-signalling restriction. The recovery proof was therefore strengthened: stop the original server and restore into an independently initialized cluster. The first server’s ignored data directory was not erased by the sandbox, but its port/processes were stopped and the restore target was separate and empty. No original database was contacted to validate restored rows.

**Interpretation:** this proves the logical dump restores schema, data, timestamps, constraints and identity sequences for the small smoke dataset under local conditions. It is **not** an RDS automated-backup or point-in-time-recovery test, not a multi-GB restore benchmark, and its 0.204 seconds is not a production recovery-time objective.

## Operational backup guidance for later RDS work

- Enable RDS automated backups and retain a documented retention window; choose the recovery target time/point deliberately.
- For database disaster recovery, restore a snapshot/point in time into a **new** DB instance and validate readiness, record counts, constraints and writes before redirecting clients. Do not restore over the only live production database.
- For logical migration copies, `pg_dump`/`pg_restore` can complement snapshots; database-level logical backup requires enough privileges and is not a substitute for infrastructure automation.
- Protect backups as sensitive data: they contain incident text and possibly other secrets. Use IAM/encryption and never commit dumps or credentials.
- Measure actual restore time and data-loss window during a real RDS exercise; keep estimates distinct from observed results.

## Next steps at time of writing (subsequently completed; see AWS durability verification)

1. RDS research complete: PostgreSQL 17.7 orderable; official Sydney db.t4g.micro Single-AZ US$0.025/hour and gp3 US$0.138/GB-month. Free Plan eligibility for RDS still must be tested only in an approved session.
2. RDS Terraform was then validated and merely planned: 19 additions (14 returning EKS resources +5 RDS resources), zero changes/destructions. Added resources are private subnet group, dedicated RDS security group with no egress and TCP5432 ingress only from EKS cluster SG, postgres17 TLS-required parameter group, and db.t4g.micro RDS with 20GiB gp3, one-day backups (Free Plan limit), RDS-managed master password, no final snapshot for timed disposal. No RDS resource had been created yet at the time of this note.
3. Build/push app 0.4.0 images, deploy via Helm with Secret-provided URL, verify readiness and data across Pod replacement.
4. Verify RDS backup/snapshot restore into a separate instance on a timed session.
5. Destroy paid resources, verify live cleanup and record Billing + evidence in Git.
