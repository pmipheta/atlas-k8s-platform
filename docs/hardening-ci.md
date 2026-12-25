# Security hardening and CI

Status: **implemented locally and in CI on branch feature/security-ci (stacked on feature/observability); live RDS verification and a new v0.6.0 application image are pending.** Database role primitives, migration CLI, Helm/Terraform wiring, tests and CI are implemented. The committed EKS values still document the prior master-credential session and must be refreshed to the new runtime-secret mode for a future approved session. No claim of live database least privilege is made yet.

## Implemented in this slice

### Separate migration authority

- app/atlas_incident/db_roles.py provisions or rotates a restricted LOGIN role (default atlas_runtime) through an admin DSN.
- migrate_then_provision_runtime_role runs pending schema migrations with the admin credential, then resets explicit grants so newly created tables are not silently exposed.
- Runtime grants:
  - services: SELECT, INSERT
  - incidents: SELECT, INSERT, UPDATE
  - incident_updates: SELECT, INSERT
  - identity sequence incident_updates_id_seq: USAGE, SELECT
  - schema public: USAGE only; database CONNECT only
- Runtime lacks DELETE, TRUNCATE, UPDATE on append-only services/updates, table/schema DDL, CREATE ROLE/ALTER ROLE administration, extension creation, migration-ledger access and temporary-table creation. Role attributes disable superuser, createdb, createrole, inherit, replication and bypassrls.
- Role statement timeout is10s and idle-in-transaction timeout15s; connection limit20.
- Password must be24-128 characters without line breaks/NUL. Password rotation alters the existing role, preserving OID, and removes old-password login.

### API runtime and migration command

- DATABASE_MIGRATE_ON_STARTUP defaults true for backward-compatible local use. Setting it false makes the serving process connect with its runtime credential without running migrations.
- python -m atlas_incident.db_migrate is the separate privileged entrypoint. It requires exactly one of DATABASE_ADMIN_URL or DATABASE_ADMIN_SECRET_ARN, plus DATABASE_RUNTIME_SECRET_ARN whose JSON username must equal DATABASE_RUNTIME_ROLE (default atlas_runtime). DB_HOST/PORT/NAME/SSLMODE and AWS_REGION resolve the RDS admin credential through boto3.
- MigrationSettings hides the admin DSN and runtime password from repr. The CLI logs only stage/outcome and exception type; it never prints DSNs or credentials.
- The same AWS SDK credential chain used by EKS Pod Identity can supply boto3 credentials to the future migration Job.

### PostgreSQL integration tests

The CI job uses official postgres:17.7 and runs the complete suite with TEST_DATABASE_URL pointing to disposable atlas_ci_test. New tests cover:

- normal service/incident/update lifecycle using only runtime credentials
- schema creation, temp-table creation, ALTER/DROP/TRUNCATE, CREATE ROLE, ALTER ROLE SUPERUSER and extension creation denied
- SELECT/INSERT/DELETE on the migration ledger denied
- UPDATE on services, DELETE on services/incidents/updates, UPDATE and DELETE on append-only updates and disabling triggers denied
- idempotent provisioning and restricted role attributes
- password rotation preserves role and rejects old password

Local Windows verification:48 tests discovered;35 passed and13 PostgreSQL tests skipped because the harness sandbox could not start initdb/postgres. Those skipped tests were then executed in Ubuntu GitHub Actions with the real database service.

### CI and dependency updates

.github/workflows/ci.yml runs on pull requests and pushes to main or feature branches with read-only repository permissions and cancelled superseded runs. Jobs:

1. Application tests and PostgreSQL privileges using postgres:17.7
2. Kyverno admission policy matrix using official CLI1.20.0
3. Helm4.3.3 strict lint/template plus Kustomize5.6.0 render
4. Terraform1.17.3 fmt, init -backend=false, validate without cloud credentials
5. Gitleaks8.28.0 history/tree scan with narrowly allowlisted disposable test fixtures

Pinned release URLs returned HTTP200. Local Gitleaks scanned42 commits and found no leaks. Dependabot weekly update configuration covers pip, GitHub Actions, Terraform and Docker.

### CI results

- Initial role/CI commit db956ba: workflow run51626331238 completed **success**, all five jobs.
- Documentation commit eadcc26: workflow run51626637561 completed **success**, all five jobs.
- Runtime-role wiring commit c2c764a: workflow run51631260641 completed **success**, all five jobs. Helm job rendered runtime mode and asserted Deployment gets only runtime ARN with migrations false, while migration hook gets separate admin/runtime ARNs and identity. Application job ran the real PostgreSQL service and role tests. Local Gitleaks8.28.0 scanned the branch history with no leaks.
- Live-hardening fix and regression commits8dbdc60/a5faff8 led to a Helm assertion failure because tracked session values had correctly moved to runtime mode without ServiceMonitor. CI was corrected to validate the ServiceMonitor-enabled fixture separately. Final commit c800738: run51645537060 **completed all five jobs successfully**, including RdsLikeProvisionerTests with a real non-superuser owner and unsafe privileged role rejection.

## Terraform and Helm wiring implemented

### Terraform

- Pins hashicorp/random~>3.7 (lock selects3.9.1) alongside AWS provider.
- random_password generates a48-character runtime password, stored only in the encrypted AWS Secrets Manager secret atlas-learning-postgres-runtime and Terraform state. The state is local/ignored and must be encrypted/access-controlled in a persistent deployment.
- Runtime application IAM role policy now allows secretsmanager:GetSecretValue only on the generated runtime secret ARN, not on the RDS-managed master ARN.
- Separate atlas_db_migrator Pod Identity role allows GetSecretValue only on the RDS master secret and runtime secret. The sole association uses namespace atlas and ServiceAccount atlas-db-migrator. The normal application role has no association for that account.
- Outputs expose only secret/role/association ARNs, never passwords.
- Runtime secret recovery window is0 for disposable timed cleanup. Terraform fmt/validate passed after downloading the pinned random provider.

### Helm chart0.5.0 / application0.6.0

- store.runtimeSecretArn is a third mutually exclusive PostgreSQL credential mode alongside legacy static Secret and combined databaseSecretArn.
- In runtime mode the serving Deployment receives only the runtime ARN, sets DATABASE_MIGRATE_ON_STARTUP=false, keeps its non-root/read-only filesystem contract, and has NetworkPolicy egress only for private Secrets Manager endpoint, DNS, Pod Identity Agent and RDS.
- Opt-in databaseMigrations.enabled creates a dedicated atlas-db-migrator ServiceAccount (hook-weight-10) and a pre-install/pre-upgrade Job (hook-weight-5). Hook Job uses image atlas-api:v0.6.0-arm64, command python -m atlas_incident.db_migrate, read-only non-root security context, bounded backoff/deadline/TTL, separate migration ServiceAccount, no token automount, and admin plus runtime ARNs only in this Job.
- Missing runtime/admin ARN or conflicting credential modes fail schema/template validation. Legacy modes retain prior behavior for backward compatibility.
- Argo AppProject now allows only namespaced batch/Job in addition to existing resources; ServiceAccount was already allowed.
- Offline: strict Helm lint passed for default, legacy EKS and runtime modes. Runtime render parsed: Deployment has runtime ARN and migrations false, no admin ARN; hook Job has admin+runtime ARNs and migration role; legacy Deployment still uses old mode and no hook.
- Migration Pod template extracted from rendered Job passed all four Kyverno policies (4 pass,0 fail). It carries the app labels, so the chart default-deny NetworkPolicy selects it and permits only the same required egress; migration Pod has no ingress requirement.

## Remaining work before hardening is complete

1. Completed above: Terraform secret, runtime-only runtime IAM policy, separate migration role and Pod Identity association.
2. Completed above: opt-in Helm migration hook, dedicated ServiceAccount, runtime-only Deployment environment, schema/NOTES and offline credential-separation checks.
3. Completed offline: rendered modes and negative validation passed; live migration Job idempotency on RDS still belongs to the approved timed test.
4. Obtain fresh explicit timed AWS approval, build/publish new image containing migration module, apply, verify migrations/admin occur separately, runtime Pod Identity cannot read master secret, runtime SQL denials hold on RDS, then cleanup/inventory/Billing.
5. Add dependency/image vulnerability scanning and configure required GitHub checks/branch protection if desired.
6. Update README/docs and mark PR #2 ready only after review and evidence. Keep main untouched until PRs are approved and merged.
