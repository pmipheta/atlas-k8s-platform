# Resilience implementation and verification plan

Status: **live verification on2026-12-25 was partial and exposed an unresolved-then defect.** HTTPS/auth passed,Pod replacement recovered,RDS Multi-AZ failover completed with observed outage; both app containers restarted after liveness timed out because synchronous DB work blocked the event loop. **Local fix implemented on0.7.1** moving all store calls to worker threads with regressions; live failover retest with new image still requires fresh approval. All paid resources are cleaned up and independently verified. See [live record](resilience-verification.md).

## Implemented controls

- Bounded psycopg connection pool per Pod in PostgresStore, backed by official psycopg-pool3.3.4. Defaults min1,max10,timeout5s, configurable by DB_POOL_MIN_SIZE,DB_POOL_MAX_SIZE,DB_POOL_TIMEOUT and chart databasePool. Sequential operations reuse connections; concurrent checkout capped; unavailable database fails checkout/readiness without unbounded pile-up. Pool closes during application lifespan shutdown and short-lived migration pool closes explicitly.
- RollingUpdate already maxUnavailable0,maxSurge1; bounded terminationGracePeriodSeconds remains.
- Opt-in Deployment topologySpreadConstraints across topology.kubernetes.io/zone,maxSkew1,DoNotSchedule. Default off.
- Opt-in PodDisruptionBudget policy/v1 minAvailable1,selector exact application Pods. Default off; Argo AppProject permits namespaced PDB only.
- Opt-in RDS multi_az variable default false; timed live run sets true. Keeps single-AZ default cost profile. Free Plan backup retention remains1day; deletion protection staysfalse for disposable verification.
- Existing default-deny NetworkPolicy, probes, shared PostgreSQL durability and graceful draining are preserved.

## Local validation

- Auth/UI/pool/unit tests:61 discovered,45 passed,16 PostgreSQL tests skipped locally because Windows sandbox cannot start PostgreSQL. New auth/UI tests cover401 without credentials,401 password rejection,public health/readiness,401 metrics protection,strict CSP,static assets,textContent-only DOM and authenticated API lifecycle.
- Pool config tests reject bad min/max/timeout, parse overrides and ensure auth config requires an ARN when enabled.
- Terraform format and validation passed with multi_az variable, generated UI login secret and optional AWS LBC identity.
- Helm strict lint and full fixture render passed with pool env,zone spread,PDB,autoscaling,auth secret and ingress. Render has no inline script and app auth is mandatory when ingress enabled.
- CI runs real PostgreSQL pool integration: same backend pid reused sequentially with max1,two distinct pids under concurrent checkouts with max2,pool size<=configured max,close idempotent and closed checkout rejected. GitHub Actions pull_request run51659092248 for commit0191cd9 completed **all five jobs successfully**,including these tests and Helm ingress/resilience assertions.
- Local `atlas-api:v0.7.0-local-arm64` image built successfully with pinned psycopg-pool3.3.4 installed from requirements; not pushed to ECR and no AWS resources created for this branch.

## Proposed live resilience verification — fresh approval required

Expected plan includes all34 prior approved resources plus generated UI password/secret/version3 and optional AWS LBC IAM policy/role/PodIdentity3 = about40 additions,four existing workers. RDS Multi-AZ uses a synchronous standby and roughly doubles the small database component. With ALB hours/LCU, provide fresh estimate before asking approval rather than assuming earlier autoscaling approval covers this broader run.

Test sequence once approved:

1. Generate temporary self-signed TLS cert locally (ignored, never commit), import into ACM; create short-lived K8s secret holding the UI login only for loadtest Job env; no credentials in Git/commands output.
2. Apply Terraform with rds_multi_az=true,enable_ingress_controller=true,four workers. Verify RDS multi_az enabled/standby AZ available and healthy. Install pinned Argo,Kyverno,AWS LBC v3.8.0 using Pod Identity. Deploy chart0.7.0/app0.7.0 image through Argo with minReplicas2,max4,HPA,target70,zone spread,PDB min1,auth enabled and ingress.
3. Verify two runtime Pods Ready,placed in different AZs where scheduler permits; PDB disruptionsAllowed1; pool settings effective; normal authenticated API traffic and HTTPS ingress work.
4. Pod fault: with modest authenticated load, delete one runtime Pod (chaos). Observe replacement becomes Ready; original undisturbed replica continues; PDB is present and controller never scales below configured availability. Record any request errors honestly; graceful drain/Endpoint propagation may cause transient connection failures.
5. Database failure: capture an incident id and readiness/API state, then request RDS forced failover on Multi-AZ instance. Sample readiness/API responses during failover; expect temporary503/transport/database errors. After DNS/failover, verify app recovers without restart (pool discards broken connections and reconnects), previously created data persists and normal incident updates work. Do not hide downtime or claim zero RPO/RTO beyond observed.
6. Ingress/frontend: validate HTTPS cert with pinned CA file and --resolve atlas.local to ALB IP; HTTP80 redirects toHTTPS; unauthenticated returns401; authenticated /ui,JS,CSS and API lifecycle succeed; source IP outside allowlist should be blocked by ALB (optional control if testable without extra environment).
7. Destroy resources regardless of outcome; verify no RDS snapshots,ALB/NLB/EIP/secrets/roles/controllers left and state19 baseline; record fresh Billing.

## Known limits

- Single NAT gateway remains one zonal cost trade-off; RDS failover time depends on AWS; Single-AZ default stays cheaper.
- Pool max10 per Pod means up to40 connections at max4 replicas; RDS connection budget/CPU not benchmarked beyond this bounded test.
- PodDisruptionBudget protects voluntary evictions, not direct Pod deletion/node failure. No multi-region DR or backup retention beyond1day in this account.
- Metrics-server resource metric only; no queue latency autoscaling.
