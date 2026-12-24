# Autoscaling and load testing

Status: **implemented and validated locally on branch feature/autoscaling (stacked on feature/security-ci); no live autoscaling test has run yet and no AWS resources are running.** Paid verification requires fresh explicit cost approval.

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
- Cluster autoscaling/node provisioning beyond fixed worker desired/max4.
