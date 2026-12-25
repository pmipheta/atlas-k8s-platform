# Autoscaling and load testing

Status: **verified live on AWS on 2026-12-25 with explicit approval for a timed four-worker session, capped at60 minutes at about US$0.30/hour.** HPA scaled from1→3→4 replicas under real API load and back1 after stabilization, while Argo remained Synced/Healthy. Cleanup/inventory and final Billing status are recorded below and in the evidence files. This was a short disposable verification, not a production capacity guarantee.

## Design

### Horizontal Pod Autoscaler (opt-in)

Helm chart0.6.0 / app0.6.1 adds autoscaling.enabled=false by default:

- CPU utilization target70% of container CPU requests (default app requests50m CPU, limits250m).
- minReplicas1, maxReplicas4 by default; configurable bounded integers.
- autoscaling/v2 resource metric, scale-up pods policy max2 per30s with0s stabilization, scale-down300s stabilization.
- When enabled, Deployment omits spec.replicas entirely so GitOps self-heal does not fight HPA ownership. When disabled, replicaCount remains Git-managed as before.
- Argo AppProject allows only namespaced autoscaling/HorizontalPodAutoscaler in addition to existing resources.
- Schema validates autoscaling fields and template fails if max<min.

EKS Terraform adds managed **metrics-server** add-on in kube-system, depending on the general node group. HPA needs a Kubernetes resource-metrics provider; this was previously absent. No public ingress or new application secret is added. Metrics server runs on existing workers; no extra EC2 node type or managed Prometheus service is introduced for this check.

### Load generator

loadtest/atlas_load.py is Python-standard-library only and runs inside the approved ECR app image. No direct database connection or admin secret is used.

- Unique service load-<utc><randomhex>; then mixes service list, incident create, single incident get and service-filtered incident list.
- Defaults intended for timed run: workers24, duration240s, per-request timeout5s. CLI accepts bounded values.
- Reports JSON with run/service id, requests total,2xx count, HTTP error status counts, transport error classes, RPS, incidents created and p50/p95/p99/max latency for2xx requests.
- Records only disposable incidents under its unique load service; destroy environment after test.
- loadtest/kustomization.yaml + job.yaml build ConfigMap atlas-load-script-<hash> and Job atlas-loadtest in namespace atlas. Image v0.6.1-arm64 from approved ECR; non-root UID10001, read-only root, no privilege escalation/privileged, drop ALL, no token automount, bounded CPU/memory/backoff/deadline/TTL.

## Local checks completed

- Helm strict lint default: passed.
- Runtime-role fixture with autoscaling enabled rendered HPA target atlas-atlas-incident-api min1/max4 average CPU utilization70 and Deployment with no spec.replicas. Default render has no HPA and still has fixed replicaCount. Min/max validation is covered by schema/template check.
- Kustomize built loadtest Job and generated ConfigMap; extracted Job Pod template passed all four Kyverno policies: **4 pass,0 fail**.
- Terraform format and validate passed with metrics-server addon.
- Load generator smoke test against a temporary local memory-mode Atlas server: workers4,duration3.018s,requests1104,2xx1104,HTTP errors0,transport errors0,incidents created316,RPS365.75,p50=6.05ms,p95=28.25ms,p99=32.02ms,max34.69ms. This validates the script only; memory-mode local throughput is not an AWS capacity estimate.
- GitHub Actions pull_request run51647554065 for commit48f5fce: **all five jobs succeeded** (application+real PostgreSQL privileges, Kyverno policies, Helm/Kustomize including HPA ownership and loadtest render, Terraform format/validation, secret scan).
- No paid AWS resources are running/created for this branch.

## Proposed paid verification — approval required

Fresh explicit approval needed. Four eligible t4g.small workers remain the planning baseline; HPA scales Pods only within those existing workers. Metrics-server is managed by EKS at no separate service fee, uses some worker CPU/memory. Load generator runs inside cluster. Estimated active rate remains about **US$0.30/hour including endpoint approximation**, roughly **US$0.15 for30 minutes** or **US$0.30 for60 minutes**, before small data/tax usage. Cluster autoscaling beyond the existing four-node ceiling and node rightsizing are not in the first test.

Proposed timed run:

1. Refresh aws login; review fresh Terraform plan: previous33 session resources +metrics-server =**34 expected additions**,0 changes/destroy, four workers. Apply only with explicit approval.
2. Publish/current verified app image v0.6.1-arm64 contains needed API; no new app image required.
3. Install pinned Argo CD10.20.13 and Kyverno v1.20.0, policies and updated AppProject. Generate task-specific runtime/admin ARN values again in values-eks.yaml on branch, with autoscaling.enabled=true,min1,max4,target70,serviceMonitor=false. Track values, push feature/autoscaling for GitOps.
4. Let Argo deploy migration hook/runtime Pod. Wait metrics-server addon/kube-system Ready and HPA reports CPU metric available. Record initial replicas1,HPA desired/current1.
5. Apply loadtest Kustomize manifests; monitor HPA status/target CPU/current+desired replicas, Pod Ready count over time; target evidence of scale-out above1 up to max4, requests continue succeeding. Capture load Job JSON summary and metrics values. If traffic does not drive CPU high enough, stop and report honestly; tune only bounded request/worker settings or CPU target with review, never falsify.
6. Stop generator/finish Job; observe scale-down stabilization and return toward min1; record timestamps/reason/metrics. Snapshot HPA conditions/events/Pod list. Verify GitOps remains Synced/Healthy and security controls still hold; no admin credential exposure.
7. Delete load Job/ConfigMap and Application/resources, uninstall Kyverno/Argo, guarded Terraform destroy34 targets retaining19 baseline, verify live inventory+Billing, docs/PR evidence. Keep HPA autoscaling optional off by default.
8. Risks/limits: app opens one PostgreSQL connection per operation without pooling; high concurrency can hit RDS connection/CPU limits. Start with modest24 workers and stop early on sustained5xx/transport errors or database saturation. HPA is CPU-based not request-queue/latency-aware. No cluster autoscaler beyond4 nodes. Metrics-server metrics may lag60s; HPA default behavior can wait. Load data includes many incidents; expected disposable. Design not production capacity guarantee.

## Future work not in this stage

- Custom metrics adapter (e.g. Prometheus Adapter) for request rate/latency/queue-based autoscaling.
- Connection pooling under load, load-tested RDS right-sizing, load test with realistic longer traffic and distinct user auth.
- Cluster autoscaling/node provisioning beyond fixed worker desired/max4.## Live verification 2026-12-25 (approved timed session)

### Provision and rollout

- Fresh Terraform plan approved:34 additions,0 changes,0 destroys, four t4g.small workers. It was the previous33 hardened resources + one EKS managed metrics-server add-on. Temporary login expired01:56/02:11 during RDS initial provisioning. After refresh RDS was checked healthy, stale taint cleared without replacing database, and2 remaining IAM/migration resources applied. Terraform state reached53 managed resources (19 baseline +34). Actual report of combined elapsed session below the approved cost ceiling is subject to final Billing.
- Pushed session values commit5694645 with non-secret runtime/admin ARNs, autoscaling.enabled=true,min1,max4,target70,stabilization300s and session image v0.6.1-arm64. Argo CD10.20.13/Kyverno installed; Application revision5694645 synced. Migration hook completed under atlas-db-migrator, restricted runtime Pod Ready. EKS managed metrics-server v0.9.2-eksbuild.1 ACTIVE with2/2 kube-system Pods Running; kubectl top nodes and HPA metrics worked.
- HPA conditions AbleToScale=True/ReadyForNewScale and ScalingActive=True/ValidMetricFound. Deployment manifest omitted spec.replicas; Argo reported Synced/Healthy throughout and did not reset HPA sizing.

### Baseline and scale-up

All Kubernetes event timestamps below converted from UTC records in evidence to local+07.

| Local time | Observation |
|---|---|
| 02:20:27 | Baseline HPA CPU8% (average4m vs50m requests), desired/current1/1. |
| 02:20:50 | Load Job started;24 workers,240s requested. Live accepted through Kyverno. |
| 02:21:26 | SuccessfulRescale HPA **New size3**, reason CPU utilization above target. First observed sample02:21:28 CPU242%,average121m,desired3,current1, two new Pods creating. |
| 02:21:56 | SuccessfulRescale HPA **New size4**, reason CPU utilization above target. |
| 02:22:07 | Desired4,current4, all4 Pods Running1/1 Ready. HPA CPU480%,average240m per Pod against50m requests; top about233m original,242m,233m,219m. |
| 02:23:11 | Under sustained load: desired4,current4, CPU441%,average220m; all4 Ready,restart0. Localhost-only readiness sampling:15/15 returned ready,0 failures; median499ms,max1705ms (includes load and tunnel overhead). |
| 02:24:36 | Near end sustained load: desired4,current4, CPU335%,average167m. |
| 02:24:59 | Load Job completion confirmed; Job succeeded1/1,start02:20:50. |

The first metric warnings shortly after Pod creation were normal startup missing/unready samples; HPA entered ScalingActive with valid metrics and produced all three SuccessfulRescale events.

### Load result and observed limits

Raw report: [loadtest-result.json](evidence/autoscaling/loadtest-result.json); Job start/completion: [loadtest-job-status.json](evidence/autoscaling/loadtest-job-status.json).

| Measure | Live result |
|---|---:|
| Workers | 24 |
| Requested duration | 240s |
| Actual duration | 240.945s |
| Total requests | 7,726 |
| Successful2xx | 7,726 |
| HTTP error statuses | 0 |
| Transport errors | 0 |
| Requests/second average | 32.07 |
| Incidents created | 2,266 |
| Unique load service | load-1224192055055a |
| Latency p50 | 584.71ms |
| Latency p95 | 1,913.76ms |
| Latency p99 | 2,945.13ms |
| Latency max | 4,618.51ms |

Interpretation: the API remained functionally available with zero failed requests, but latency was high under deliberate CPU saturation and asynchronous database activity. Four replicas was the configured ceiling for most of the load (about8.5 minutes): requests may not be served faster beyond it. This run does not establish a scalable capacity target, production SLO compliance or cost efficiency per request. CPU-based HPA reacts to resource pressure, not queue latency. Database connection churn and RDS performance were not separately profiled. See [original Pod process metrics](evidence/autoscaling/app-metrics-original-pod.txt) — per-process counters only; total request counts across terminated scale-up Pods are in the load report.

### Scale-down

- Post-load at02:25:41 CPU fell to8%(average4m); HPA kept desired4 during configured300s stabilization even though current Pods were low CPU.
- Low CPU8% persisted through02:30:15 without premature downscale.
- Event **2026-12-24T19:30:27Z =02:30:27 local SuccessfulRescale New size1**, reason **All metrics below target**.
- At02:30:33 desired1, original single runtime Pod Running1/1 Ready; at02:30:42 HPA desired1,current1,CPU8%,average4m,lastScaleTime02:30:27. Argo Application remained Synced/Healthy/opSucceeded at5694645. No Pod restarts observed on four load-serving Pods.

Raw compact artifacts: [hpa-after-downscale.json](evidence/autoscaling/hpa-after-downscale.json), [rescale-events.json](evidence/autoscaling/rescale-events.json), [runtime-pods-after-downscale.json](evidence/autoscaling/runtime-pods-after-downscale.json).

### Cleanup

Cleanup started02:31 deleting load Job/ConfigMap, GitOps Application, controllers all exited0 by02:32:54. Guarded Terraform destroy asserted state53, retained19, targets34. First pass removed29 resources (including metrics-server add-on,RDS,runtime secret/version,generated password state,IAM/Pod Identity, NAT/EIP and controller workloads); node-group deletion took8m16,s so temporary login expired during final cluster poll. After login refresh live EKS list was[]; state23 represented19 baseline plus stale cluster entry and3 remaining IAM resources. Resumed guarded destroy (**4 targeted entries,3 living resources destroyed**) exited0 at **2026-12-25 02:45:06 +07**. Total from apply start01:57:01 to final cleanup48m05s,fits within approved60-minute cap.

Independent live inventory at **2026-12-25 02:45:15 +07**:

| Check | Result |
|---|---|
| EKS clusters | [] |
| RDS instances/snapshots | [] / [] |
| Project EC2 instances | 0 |
| EBS volumes | [] |
| Nondeleted NAT gateways | [] |
| Allocated Elastic IPs | [] |
| Nondeleted VPC endpoints | [] |
| VPC security groups | default only |
| Project IAM roles | 0 |
| Secrets Manager secrets matching Atlas/RDS including planned deletion | [] |
| ECR tagged images | v0.3.0-arm64,v0.4.0-arm64,v0.5.0-arm64,v0.6.1-arm64 |
| Terraform managed resources | **19**, exact free VPC/ECR baseline |

No paid resource or generated credential remains. No new image was built for this run; it used previously verified v0.6.1-arm64. At planning rate aboutUS$0.30/hour and48.1 elapsed minutes, planning estimate is aboutUS$0.24 before small data/tax/rounding; this is not billed actual. The last supplied Billing balance before this autoscaling run was learner-reportedUS$137.54. Final post-autoscaling Billing is not yet supplied and must not be assumed.