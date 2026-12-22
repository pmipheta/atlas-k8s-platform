# Phase 1 — Verified AWS PostgreSQL durability and recovery

Timed AWS verification · 2026-12-22 · Sydney `ap-southeast-2`

## Result

Atlas Incident API **0.4.0** was deployed on real Amazon EKS with **Amazon RDS for PostgreSQL 17.7** as shared durable storage. Tests proved TLS connectivity, schema migration, lifecycle persistence, unchanged incident JSON after Pod replacement, cross-node shared reads between two replicas, and restoration from an RDS manual snapshot onto a separate instance. Paid resources were then destroyed and live cleanup checked. This is a timed personal-use verification; it does not establish production latency, scale, or availability targets.

## Infrastructure and cost controls

Terraform created the reviewed **19 resources** (14 EKS resources plus five RDS resources). The first RDS creation attempt was rejected by AWS Free Plan:

```text
FreeTierRestrictionError: The specified backup retention period exceeds the maximum available to free tier customers.
```

The requested seven-day automated retention was replaced by **one day**, validated as the Free Plan maximum for this account. The correction reduced the remaining plan to **1 to add, 0 change, 0 destroy**. Another apply encountered only an expired temporary login and created no database; after refresh, the corrected apply completed. RDS managed master credentials are generated in Secrets Manager; no plaintext database password is in Terraform code, plan outputs, logs, or Git. The chart consumes `DATABASE_URL` through an existing Kubernetes Secret.

Verified live configuration:

- EKS `atlas-learning` Kubernetes 1.36, two private `t4g.small` ARM64 workers Ready on v1.36.8-eks; one NAT gateway for private egress.
- RDS `atlas-learning-postgres`: `db.t4g.micro`, PostgreSQL 17.7, private, Single-AZ, encrypted 20 GiB gp3, automated backup retention 1 day, RDS-managed active master secret.
- Dedicated RDS security group: no egress rules; TCP 5432 ingress only from the EKS cluster security group. The RDS endpoint resolved to a private VPC address.
- Custom parameter group `atlas-learning-postgres17`: `rds.force_ssl=1` (dynamic).
- Chart 0.2.0 / app 0.4.0 release `atlas` in namespace `atlas`; image tag `v0.4.0-arm64`, digest `sha256:d144a0d209137576172704267a72f5bbba2c36fbafd0ddee887135506ee55619`.
- Pod security: non-root UID/GID/fsGroup 10001, RuntimeDefault seccomp, read-only root filesystem, no privilege escalation, ALL capabilities dropped, requests 50m/64Mi and limits 250m/128Mi.

Official planning rates gathered on 2026-12-22: EKS session about US$0.21/hour including workers/NAT/EBS; RDS `db.t4g.micro` US$0.025/hour plus gp3 US$0.138/GB-month (about US$0.0038/hour for 20 GiB). Combined estimate about **US$0.24/hour**, before small data/snapshot/tax charges. A temporary restored instance added about US$0.029/hour while it existed. Actual Billing consumption must be taken from post-cleanup Billing, not inferred from list-price estimates.

## Live application and PostgreSQL verification

Helm installed app 0.4.0 and it became Ready with zero restarts. Logs showed server version 0.4.0 and HTTP 200 on readiness probes. Pod environment inspection confirmed `ATLAS_STORE_BACKEND=postgres`, `DATABASE_URL` sourced via `secretKeyRef` only, and no plaintext URL in the manifest.

Direct query from inside the application container confirmed:

```text
database=atlas user=atlas_admin tls=True version=17.7
services=1 incidents=2 incident_updates=5 atlas_schema_migrations=1
```

The application connected to the private RDS address with TLS. Schema migration version 1 had been applied by the app at startup.

Through the live EKS Service API:

- Registered service `payments` / “Payments API” with description “Production-minded durable payments edge”.
- Created incident `inc_468756cf68c6f2fd` “Checkout database connection exhaustion” (`sev1`) and advanced it through `investigating → identified → monitoring → resolved`, with four timeline updates; `resolved_at = 2026-12-22T15:21:04.425071Z`.
- Created second incident `inc_468d2450796d7449` “Delayed settlement reports” (`sev3`), left investigating.
- Post-resolution update was rejected with **HTTP 409**.
- Filter counts: resolved 1, open 1, total 2.

## Pod replacement durability

Deleted the application Pod—not the database—through Kubernetes. Old Pod `...-66q7f` had UID `d8b1fe61-b3bf-40cc-b709-c14b6e95dcc3` and IP `10.42.27.123`. ReplicaSet created replacement `...-v25mt` with different UID `340ec747-57f5-4823-95b4-b3291d9f5bac` and IP `10.42.26.207`; it became Running/Ready with zero restarts and readyz 200.

After the tunnel was restarted against the replacement Pod, the resolved incident returned by HTTP was **JSON-identical** to the saved pre-deletion response: same description, IDs, timestamps, status, resolution time and four updates. Filter counts and the second open incident also matched. Data persisted in RDS, not Pod memory.

## Multi-replica shared state

Scaled the Helm release to two replicas. Both were Ready with zero restarts, running on **different nodes** (`...-fgwsm` on the b-zone node with IP 10.42.32.140 and `...-v25mt` on the a-zone node with IP 10.42.26.207). The Service EndpointSlice contained both Pod IPs.

Using the HTTP API inside the first replica, created incident `inc_97012d62d8df969a` “Shared state across replicas” (`sev4`) with HTTP 201. The second replica on another node immediately read it with the same ID, service, status and opening update. It returned total 3 incidents, resolved 1, open 2. Both Pods reported the same private RDS host from Secret-injected configuration. This is functional shared-database consistency, not a load or performance benchmark.

## Real RDS snapshot restoration

Created manual encrypted snapshot `atlas-learning-postgres-p1-snapshot` from the primary database; it reached **available** after roughly three minutes. Restored it with AWS RDS to a **separate** instance `atlas-learning-restore`, `db.t4g.micro`, 20 GiB gp3, private, same VPC private-subnet/security-group configuration. Restore API rejected the optional managed-password flag because PostgreSQL snapshot restore does not accept it; retrying without that flag succeeded. The restored instance inherited the credentials and reached available using the custom TLS parameter group.

Connected from the EKS Pod to the restored endpoint with the source master credential and `sslmode=require`; verified:

- TLS **True**, PostgreSQL 17.7, private restored RDS IP `10.42.25.34/32`.
- Before test writes: **1 service, 3 incidents, 6 incident_updates, 1 migration**.
- Service payment name/description preserved.
- Restored incidents: `inc_97012d62d8df969a` investigating with 1 update, `inc_468d2450796d7449` investigating with 1 update, `inc_468756cf68c6f2fd` resolved with 4 updates.
- Original messages preserved in order: Customer checkout failures reported → Connection pool saturated → Pool restarted and recovery observed → Checkout recovered and incident closed. Resolution timestamp preserved.
- Attempted illegal update on restored resolved incident raised `IncidentResolvedError`, preserving terminal rule.
- Accepted post-restore writes: advanced `inc_97012d62d8df969a` to identified (2 updates), created service `restore-verification`, created incident `inc_81187d3f7cc2d581` on restored DB only.
- Final restored counts: **2 services, 4 incidents, 8 updates, 1 migration**.
- Primary counts checked at the same time remained **1 service, 3 incidents, 6 updates, 1 migration**, proving verification writes did not affect production source.

The validation script's first count-print line had a formatting error after the writes; a read-only follow-up query returned the correct counts above. Snapshot restore provides database recovery practice; it is not backup automation, a multi-GB benchmark, or a declared RTO/RPO.

## Cleanup and honest limitations

Temporary restored instance and manual snapshot were deleted immediately after validation. The reviewed targeted Terraform destroy removed the primary paid environment: **19 resources destroyed**, exit 0 at 22:55:20 +07.

Live AWS checks after cleanup:

- EKS clusters: `[]`
- RDS instances: `[]`
- RDS snapshots (manual and automated): `[]`
- Project-tagged EC2 instances: zero
- EBS volumes: `[]`
- NAT gateway: state `deleted`
- Allocated Elastic IPs: `[]`
- Security groups in project VPC: only `default` (RDS group removed)
- Project EKS IAM roles: zero; EKS instance-profile check was attempted but the temporary AWS session expired during that final read-only call, so it is not claimed as observed in the last inventory
- Retained ECR tags: both `v0.3.0-arm64` (46.2 MiB) and `v0.4.0-arm64` (51.08 MiB)
- Terraform state: back to **19 managed baseline resources** (17 free network + ECR repository/lifecycle policy)

**Post-cleanup Billing observation (learner-reported, 2026-12-22/23):** after all paid resources were deleted, the learner reported the Billing page still showed **US$119.58 credits remaining** on the Free Plan, with the prior known **US$0.00 amount due**. This is the observed displayed balance; it does not prove the session used zero credits or that final itemized usage has posted. Credits may absorb charges and reporting can lag. Small ECR storage for the two retained ARM64 images continues; the ~US$0.24/hour figure is a planning estimate, not a measured invoice.

Limitations: still one NAT gateway (zonal cost trade-off); RDS is Single-AZ with one-day backups; app uses the shared database with the RDS master account (separate least-privilege database roles and workload identity are later security work); no connection-pool tuning or high-concurrency load test; no Argo CD, Prometheus/Grafana, ingress, or autoscaling in this phase. These do not diminish the verified transactional durability and recovery evidence.
