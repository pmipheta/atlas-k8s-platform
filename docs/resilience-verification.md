# Resilience and HTTPS ingress — live verification record

Date:2026-12-25 local+07. Branch feature/resilience-ui at live configuration b310e0a (with session values commit594941c and later corrected admin ARN b310e0a). Approval: "I approve the resilience and HTTPS ingress test at up to about US$0.40/hour, capped at60 minutes." Fresh Terraform plan41 additions. Start apply03:16:33. At time of writing cleanup is running; final cleanup/inventory/Billing appended separately.
> **Superseded outcome:** the later v0.8.0 retest passed real failover with zero Pod restarts. See [verified live record](resilience-verified.md). This file preserves the earlier partial verification/defect history.

## Result summary

| Area | Result |
|---|---|
| Authenticated HTTPS ingress and operator UI/API | **Passed live** through active internet-facing ALB with verified temporary certificate,401 unauth,200 auth UI/assets,201 API service+incident creation |
| Multi-AZ RDS capability | **Observed live**: AWS reports MultiAZ=true, primary ap-southeast-2b, standby ap-southeast-2c; forced failover events start03:58:09,instance restarted03:58:30,complete03:58:59 |
| Pod disruption replacement | **Partially passed**: replaced Pod Ready about26s after direct delete; original stayed Ready; PDB healthy. Load attempts failed401, so no valid availability-under-load evidence |
| Database failover without application restart | **Failed/unmet**: both app containers exited137 after kubelet liveness /healthz timed out during blocked DB outage; Kubernetes restarted them. Readiness recovered via ALB at03:59:10. Recovery-with-restart observed, clean in-process recovery not observed |
| Post-failover authenticated API persistence recheck | **Not completed**: temporary login expired during checks; no claim it failed or passed beyond readiness recovered |

## HTTPS ingress/frontend live evidence

- Created profile post migration hook with new app image v0.7.0-arm64 digest sha256:3ad2361beef2eb29f4b58735595319ad7231a47bec9dae92d7ae65bd8c782c4a. App built/installed official psycopg-pool3.3.4. Earlier v0.6.1 lacked pool/auth/UI.
- Migrator initially failed SecretResolutionError because enabling Multi-AZ rotated RDS-managed master secret ARN. Terraform live IAM policy already contained new ARN rds!db-f0b65254-...-JGJdGg; session values had old pre-conversion ARN. Updated admin ARN only in values commitb310e0a, discarded stale Argo operation that kept old rendered manifest; fresh migration hook succeeded, runtime Pods deployed. Rotated credential handled as transient session wiring issue.
- Terraform state60 resources=19 baseline+41 session. RDS API reports status available,MultiAZ true,primary2b,secondary2c. Initial API showed MultiAZ conversion pending/true; not counted until available.
- AWS Load Balancer Controller v3.8.0 official chart/tgz installed with Pod Identity; no static AWS credentials. ALB internet-facing active,DNS k8s-atlas-atlasatl-de01ad7af6-683039159.ap-southeast-2.elb.amazonaws.com,IP16.178.198.210 tested. Listener443HTTPS uses imported ACM cert arn...certificate/9af6895a-b78d-4d60-aa4b-b0e53a097c44; listener80HTTP redirect. Target group httptype ip port1 healthcheck/readyz. Inbound ALB restricted to operator source58.8.10.107/32 for session; temporary self-signed Rsa2048 cert SAN atlas.local valid2days, never committed.
- Python TLS client with SNI atlas.local and trusted temporary CA verified TLSv1.3 (Python version value11) to ALB IP.
- Unauthenticated /ui,/api/v1/services,/metrics ->401 with Basic challenge for UI. Authenticated /ui ->200,strict CSP default-src'self',base-uri'none',frame-ancestors'none',form-action'self',object-src'none'; title Atlas Incident Console present. /ui/app.js7222bytes,/ui/style.css6716bytes ->200. Plain HTTP ->301 Location https://atlas.local:443/ui.
- Authenticated HTTPS POST /api/v1/services storefront ->201; POST /api/v1/incidents ->201 investigating id inc_ed499e883dd88cb1; GET same id ->200 investigating. This verified login from generated AWS secret through Pod Identity, API authentication, TLS and ALB path. Raw non-secret result: [ingress-auth-pre-failover.json](evidence/resilience/ingress-auth-pre-failover.json).
- Source-IP block for a different public IP not separately tested. UI browser-rendered screenshot not captured; tests cover assets and API, static JS syntax check passes. Shared Basic auth/selfsigned cert limitations remain as docs/ingress.md.

## Pod disruption and load evidence

- Argo Application Synced/Healthy/Succeeded atb310e0a before failover. Two runtime Pods Ready,restarts0,placed on nodes in ap-southeast-2a andap-southeast-2c. HPA desired/current2 with valid CPU metric (baseline6-7%). PDB minAvailable1,currentHealthy2,desiredHealthy1,disruptionsAllowed1.
- Directly deleted Pod ...b799j at03:55:05. Other Pod stayed1/1 Running; replacement ...jd6wn became1/1 Running at03:55:31 (~26s). PDB still healthy2/allowed1. This was direct deletion,not Eviction API drain; PDB protects voluntary eviction and was observed healthy.
- First authenticated load Job failed HTTP401: temporary K8s Secret accidentally received whole credential object string86bytes from PowerShell argument expansion. Corrected Secret exact14/40byte values and started replacement Job, but live commands later showed jobs.batch atlas-loadtest not found (NotFound); no final load summary exists. Therefore **no valid load**, no RPS/error/latency claim, and no availability-under-load or HPA scale-up claim for this session. Raw failed evidence [pod-load-attempt-401.txt](evidence/resilience/pod-load-attempt-401.txt), [pod-disruption-observations.txt](evidence/resilience/pod-disruption-observations.txt).

## RDS failover evidence and defect found

- Requested aws rds reboot-db-instance --force-failover at03:58:04. RDS events: failover started03:58:09.257,DB instance restarted03:58:30.840,failover completed03:58:59.063. Instance available afterward reporting MultiAZ true,primary2b,secondary2c. Raw [rds-failover-events.txt](evidence/resilience/rds-failover-events.txt),[rds-after-failover.txt](evidence/resilience/rds-after-failover.txt).
- HTTPS /readyz sampling from ALB: initial TLS connect timeouts while target unavailable,ALB503/HTML while probes failed,then200{"status":"ready"} at03:59:10. Outage observed roughly56-66seconds after request. Raw [failover-readiness.txt](evidence/resilience/failover-readiness.txt).
- **Both serving containers restarted once**,last state Error exit137,SIGKILL. Timestamps previous container started earlier,finished03:58:55 and03:58:57. Kubelet events show Liveness /healthz context deadline exceeded x3 while Recovery/Readiness also timed out. Reason Signal137 with reason Error,not OOMKilled. Raw [app-restarts-after-failover.txt](evidence/resilience/app-restarts-after-failover.txt),[kubelet-probe-failures.txt](evidence/resilience/kubelet-probe-failures.txt),[pods-after-failover.txt](evidence/resilience/pods-after-failover.txt).
- Root cause risk: FastAPI async routes run synchronous psycopg pool checkout/ping and other DB work directly on the event loop. During RDS outage each readiness call can block event loop up to pool timeout5s; multiple probes starve /healthz causing liveness kill. Pool bounded timeout protects DB resources but does not preserve liveness while DB is down. Correct fix direction: offload blocking DB calls to threadpool or make probe/routes synchronous threadpool work without blocking loop, add outage regression with delayed store. Not implemented or re-verified in this approved session; do not describe this as zero-restart resilience.
- Because app restarted and temporary AWS login expired before post-failover persistence check, only DB readiness recovery was verified. No claim of pool self-healing without restart or persisted API data after failover beyond storage durability verified earlier.

## Cleanup

Cleanup began04:16:19 after login refresh: deleted temporary load Secret and Application (cascade removed app workloads/Ingress/ALB), verified AWS ELBv2 returned no load balancers, deleted imported ACM certificate successfully (exit0), uninstalled controller releases, then guarded Terraform destroy of41 nonbaseline resources. **Terraform destroy exit0 at04:31:06; destroyed41.** Temporary local certificate private key and encoded copies were deleted.

Conclusive independent inventory at **2026-12-25 04:39:26 +07** (authenticated STS checked first):

| Check | Result |
|---|---|
| EKS clusters | [] |
| RDS instances / snapshots | [] / [] |
| Project EC2 / EBS volumes | 0 / [] |
| Nondeleted NAT gateways / allocated EIPs | [] / [] |
| Nondeleted VPC endpoints | [] |
| VPC security groups | default only |
| Project IAM roles / local project policies | 0 / 0 |
| Secrets Manager matching Atlas/RDS including planned deletion | [] |
| Load balancers | [] |
| ACM certificates | [] |
| Terraform managed resources | **19 exact free VPC/ECR baseline** |
| ECR tagged images | v0.3.0-arm64,v0.4.0-arm64,v0.5.0-arm64,v0.6.1-arm64,v0.7.0-arm64 |

No paid compute,database,load balancer,network endpoint or generated credential secret remains. Temporary ECR/UI/loadtest credentials were deleted locally; Kubernetes cluster and secrets were destroyed.

## Overrun and Billing

- Approved cap60minutes at up to aboutUS$0.40/hour. Apply started03:16:33 and final Terraform destruction completed04:31:06 = **74minutes33seconds**, exceeding the cap by about14minutes33seconds due repeated temporary AWS/EKS token expiries, cleanup blockers, and waiting for browser refresh. This is a process failure; cleanup should have been begun earlier and login validity budgeted.
- At planning rateUS$0.40/hour,1.2425hours ≈**US$0.50** before small data/tax/rounding charges. Actual billed usage is not itemized here and final Billing balance has not been supplied. Last reported balance before this session wasUS$137.54. Do not assume remaining credits.
- ECR v0.7.0-arm64 remains as published artifact alongside prior images. No AWS endpoint/secret remains.

## Follow-up implemented locally after live run

- App version0.7.1 / chart0.7.1 moves every synchronous database store call in FastAPI request handlers to Starlette run_in_threadpool: readiness ping,service/incident reads and writes,service verification before opening incident,list/get and timeline append. The async event loop stays free to answer /healthz while worker threads wait for the bounded pool.
- Added app/tests/test_event_loop.py. BlockingPingStore holds ping in a worker thread; /healthz must answer200 within0.25s while /readyz is still pending; releasing ping then returns ready200. TrackingStore asserts all eight store operations execute off the main/event-loop thread during real HTTP lifecycle calls. These tests fail conceptually/behaviorally against the old synchronous handlers and pass with fix.
- Local suite:63 discovered,47 passed,16 PostgreSQL tests skipped on Windows sandbox. No new image has been published and no paid failover retest has run yet. Need build/push0.7.1-arm64 and fresh bounded approval including valid authenticated load through full failover and post-failover API persistence check.
- Loadtest Job now references0.7.1-arm64 (script is mounted from ConfigMap; app image still pins matching runtime).
- Previous session timed out during cleanup verification requiring browser login refresh; all cleanup was independently completed at04:39:26 as above. No paid resources remain.

## Subsequent liveness retest attempt

See [liveness retest attempt 2026-12-25](liveness-retest.md): v0.7.1 was built/pushed and Terraform reached partial provisioning, but RDS Multi-AZ conversion consumed most of the 30-minute approval and the attempt was aborted before app deployment/failover. All 35 created resources were removed and inventory verified clean at 17:16:07. Live failover of 0.7.1 remains unverified.

## Required follow-up before calling resilience complete

Fix blocking database work on the HTTP event loop as described above, add a delayed-ping outage regression proving liveness stays responsive, rebuild/publish a new immutable image, and obtain fresh paid approval for a new bounded failover/pool test plus valid authenticated-load Job. No such follow-up has been run. HTTPS frontend work is live-verified; resilience is partially verified with an unresolved restart-under-failover defect.
