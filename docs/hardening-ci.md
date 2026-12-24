# Security hardening and CI

Status: **in progress on branch feature/security-ci (stacked on feature/observability).** Database role primitives, migration CLI, tests and CI are implemented and CI passed. Helm/Terraform wiring for the separate runtime secret and migration Job is not implemented yet; the current platform chart still uses the RDS-managed master credential. No claim of live database least privilege is made yet.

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

### CI result

Push/PR run for commit db956ba: workflow run51626331238 completed **success**. All five jobs succeeded: Application tests and PostgreSQL privileges, Kyverno admission policy tests, Helm and Kustomize validation, Terraform formatting and validation, and Secret scan. The application job ran the real PostgreSQL service and the new role tests; no Windows sandbox limitation applied on Ubuntu.

## Remaining work before hardening is complete

1. Terraform: create runtime credential secret (high-entropy generated password) and scoped IAM policy for runtime only; separate migration Pod Identity role/service account permission allowing master plus runtime secrets; association for atlas-db-migrator.
2. Helm: opt-in Helm pre-install/pre-upgrade migration hook Job using the app image, migration ServiceAccount and migration env; runtime Deployment consumes only runtimeSecretArn and sets DATABASE_MIGRATE_ON_STARTUP=false. Update schema/NOTES/tests. Preserve existing modes for backward compatibility until tested.
3. Test rendered chart modes, migration Job idempotency, and wrong-credentials fail safely.
4. Obtain fresh explicit timed AWS approval, build/publish new image containing migration module, apply, verify migrations/admin occur separately, runtime Pod Identity cannot read master secret, runtime SQL denials hold on RDS, then cleanup/inventory/Billing.
5. Add dependency/image vulnerability scanning and configure required GitHub checks/branch protection if desired.
6. Update README/docs and mark PR #2 ready only after review and evidence. Keep main untouched until PRs are approved and merged.
