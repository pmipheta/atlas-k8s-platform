# Security hardening — live verification

Verified on **2026-12-25 00:14–? +07** in ap-southeast-2 under the user's approval to finish the timed verification. This record covers generating and storing the runtime database credential, separate migration identity, restricted runtime Pod and live RDS privilege denials. Cleanup status is at the end.

## Delivery chain

- Built app **v0.6.1-local-arm64** in Docker Desktop through the user's normal PowerShell; pushed **v0.6.1-arm64** to private ECR at2026-12-25T01:12:06+07. Digest **sha256:e08bb0d5ef3b0d2f5cd24490e93b55f0f73db508d6003d07524799b28803aa4b**,69.34MiB. Earlier v0.6.0 image was superseded after exposing the RDS idempotency defect below.
- Generated runtime password never printed or committed. Random password, runtime secret/version and IAM roles produced by reviewed Terraform plan **33 adds,0 changes,0 destroys** with four workers. Temporary login expired while waiting for RDS; live database was checked available, its stale taint cleared locally without replacement, and two remaining migration IAM/association resources reconciled. State reached52 managed resources before cleanup.
- Serving Pod Identity role policy live via IAM: only secretsmanager:GetSecretValue on runtime secret ARN arn:aws:secretsmanager:ap-southeast-2:182355603973:secret:atlas-learning-postgres-runtime-9c6Weh. No master ARN in runtime policy.
- Migration role policy live via IAM: GetSecretValue on RDS master ARN and runtime ARN only. Pod Identity associations live: namespace atlas ServiceAccount atlas-db-migrator -> atlas-k8s-platform-atlas-db-migrator-role; atlas-atlas-incident-api -> atlas-k8s-platform-atlas-app-secret-role.

## Real RDS defect found and fixed

- First v0.6.0 migration worked initially, creating migrations/runtime role. A repeated hook attempt failed with InsufficientPrivilege, which blocked the Deployment.
- A short-lived diagnostic Pod with the same migration identity confirmed: credential resolution OK; migrations OK; runtime role existed; all revoke/grant/timeout statements OK. The failing statement was ALTER ROLE with NOSUPERUSER on the existing role. RDS master/rds_superuser is not PostgreSQL SUPERUSER and cannot set superuser-only attributes even when they are already false or being set to false. Local tests used a real superuser and missed this.
- Commit8dbdc60 changed idempotent existing-role handling: verify existing SUPERUSER/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS all false and fail closed if any privileged attribute is present; never attempt those ALTER clauses; rotate LOGIN/password,NOINHERIT,connection limit and reapply explicit grants. New role creation still specifies safe attributes.
- Rebuilt/pushed image v0.6.1-arm64 with fixed code. Cleared only stale failed Job/Application sync state. v0.6.1 hook ran against already-existing role, completed successfully; Kubernetes event shows v0.6.1-arm64 image pulled and Job completed. Argo Application reported **Synced / Healthy / operation Succeeded** at revision8dbdc60.
- Diagnostic Pod was deleted. It had no credentials printed and used the same hardened security context/identity.

## Runtime Deployment evidence

- Running Pod atlas-atlas-incident-api-6d7cb5fb47-nv26z1/1 Ready, image atlas-api:v0.6.1-arm64.
- ServiceAccount atlas-atlas-incident-api, automountServiceAccountToken false, Pod Identity projected token only.
- Environment contains DATABASE_SECRET_ARN=<runtime ARN above>, DATABASE_MIGRATE_ON_STARTUP=false, DB_HOST/TLS settings. It does not receive DATABASE_ADMIN_SECRET_ARN or RDS master ARN.
- Inside live Pod, boto3 through Pod Identity retrieved runtime secret keys password,username. Attempt to read RDS master ARN returned **AccessDeniedException**.

## Live PostgreSQL runtime role evidence

Connected from the serving Pod using runtime secret over TLS:

- current_user atlas_runtime, database atlas, TLS=True
- rolsuper=false, rolcreatedb=false, rolcreaterole=false, rolinherit=false, rolreplication=false, rolbypassrls=false
- statement_timeout10s, idle_in_transaction_session_timeout15s
- Privilege checks: services INSERT true/DELETE false; incidents UPDATE true/DELETE false; incident_updates INSERT true/UPDATE false; atlas_schema_migrations SELECT false.
- Each attempted statement returned PostgreSQL SQLSTATE42501 InsufficientPrivilege:
  - CREATE TABLE
  - DROP TABLE services
  - TRUNCATE services/incidents/incident_updates
  - DELETE FROM services
  - UPDATE on append-only services
  - SELECT and INSERT on atlas_schema_migrations
  - CREATE ROLE
  - ALTER ROLE atlas_runtime SUPERUSER

## Normal API flow through restricted role

Using temporary localhost-only port-forward to Atlas Service, no admin credential involved:

- GET /readyz -> ready
- POST /api/v1/services -> payments created
- POST /api/v1/incidents -> inc_e5bcb1c26fe42170 investigating
- updates identified -> monitoring -> resolved
- GET /api/v1/incidents -> one incident, four timeline entries, final resolved
- custom metrics: POST services201=1, POST incidents201=1, POST updates200=3, atlas_incidents_opened_total1, atlas_incident_updates_total3, atlas_incidents_open0.

## Cleanup completed and independently verified

- Immediate cleanup closed temporary tunnel and deleted Atlas Application (all application/hook resources removed). Kyverno and Argo CD Helm releases uninstalled successfully.
- Guarded Terraform destroy asserted state52, retained19, targets33. First pass destroyed runtime secret/version, generated random password state, both Pod Identity associations and application/migrator IAM policies and roles, RDS instance/configuration/security group, Secrets Manager endpoint, access/addon cleanup. Temporary login expired during node group polling. After refresh, live EKS list-nodegroups was[] and project active EC2 count0. State31 meant 19 protected baseline +12 remaining targets with stale entries; resumed guarded destroy removed the remaining live resources. **Terraform destroy exit0 at2026-12-25 01:34:40 +07.**
- Superseded broken v0.6.0-arm64 tag was removed from ECR with0 failures. Retained images are v0.3.0-arm64, v0.4.0-arm64, v0.5.0-arm64 and fixed **v0.6.1-arm64**.
- Independent live inventory at**2026-12-25 01:34:53 +07**:
  - EKS clusters []
  - RDS instances []
  - RDS snapshots []
  - project EC2 instances 0
  - EBS volumes []
  - nondeleted NAT gateways []
  - allocated Elastic IPs []
  - nondeleted VPC endpoints []
  - VPC security groups only default
  - project IAM roles0
  - Secrets Manager secrets matching Atlas/RDS [] (including planned deletion)
  - ECR tagged images: four listed above
- Terraform managed resources count**19**, exactly the free VPC foundation plus ECR repository/lifecycle policy.
- No paid compute, database, endpoint or generated credential secret remains. After this cleanup, the learner reported displayed credits of **US$137.54**, down **US$2.04** from the previous US$139.58 display. This is a learner-reported balance rather than a supplied screenshot, and the difference is not itemized. It covers the combined approved verification sessions rather than any single resource.

## Regression protection added

Commit a5faff8 adds RdsLikeProvisionerTests to app/tests/test_db_roles.py. CI creates a login with CREATEROLE but not SUPERUSER owning a separate disposable database, runs migrations/provisioning twice and asserts the runtime attributes/grant behavior. Old ALTER ROLE NOSUPERUSER code fails this test; fixed code passes. Another test creates a deliberately privileged CREATEDB role with the test superuser and verifies migration provisioning refuses to adopt/change it. GitHub Actions Application tests job with real postgres:17.7 **passed** these tests on run51645139575. The Helm job failure in that run was only a stale CI assertion expecting session values to keep the observability ServiceMonitor enabled; workflow corrected to validate runtime mode and ServiceMonitor fixture separately. After that correction, final documentation commit c800738 **completed all five CI jobs successfully** in run51645537060: Application tests and PostgreSQL privileges (including the non-superuser idempotency and unsafe-role rejection tests), Kyverno policy tests, Helm/Kustomize validation, Terraform validation and secret scan.
