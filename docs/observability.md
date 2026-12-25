# Observability

Status: **verified live on AWS on 2026-12-24, torn down after evidence collection, and independently verified clean.** The learner reports Billing is unchanged from the last recorded display (Free Plan, US$0.00 due, US$139.58 credits remaining, 177 days); this is a user report rather than a new screenshot. See [live verification and cleanup](observability-verification.md). No monitoring stack is currently running. The application already exposes Prometheus text metrics at `/metrics`.

## Goals

- Collect Atlas application, Kubernetes object and node metrics.
- Give operators a small shared view of request health and incident activity.
- Define availability and error-rate alerts as code.
- Keep everything inside the private cluster network and inexpensive for timed verification sessions.
- Deliver dashboards and rules through Git and Argo CD, not manual Grafana edits.

## Selected architecture

The monitoring backend uses the official **kube-prometheus-stack chart 96.9.4 / Prometheus Operator v0.96.0**. The tuned values are in [kube-prometheus-stack-values.yaml](../observability/kube-prometheus-stack-values.yaml).

Enabled:

| Component | Replicas | Requested resources per pod | Notes |
|---|---:|---|---|
| Prometheus | 1 | 200m CPU / 512Mi | 6-hour retention, 30-second scrape/evaluation, limits 500m / 1Gi |
| Grafana | 1 | 50m CPU / 128Mi | limits 250m / 256Mi; internal ClusterIP; credentials via existing Kubernetes Secret out of band |
| Prometheus Operator | 1 | 100m CPU / 128Mi | limits 300m / 256Mi; optional admission webhook and TLS disabled in this small profile |
| kube-state-metrics | 1 | 20m CPU / 64Mi | limits 100m / 128Mi |
| prometheus-node-exporter | one per node | 20m CPU / 32Mi | limits 100m / 64Mi |

Grafana also runs two default sidecar containers for provisioning dashboards and datasources. Default Grafana dashboard bundle is disabled; the tracked Atlas dashboard is provisioned instead. Alertmanager is disabled in this cost-controlled profile. All monitoring Service objects are ClusterIP; access is through temporary kubectl port-forward. Storage is ephemeral, so metrics disappear when the test stack is uninstalled.

Managed EKS control-plane components (API server, scheduler, controller-manager, etcd, kube-proxy) are not scraped because EKS owns them. Node exporter, kubelet and CoreDNS monitoring remain enabled, alongside kube-state-metrics. Default community alert rules are disabled; only the reviewed Atlas rules below are loaded. Node-exporter runs as a host-metrics DaemonSet and is outside the Atlas namespace policy; understand its privileges before exposing it outside this personal account.

## Metrics currently available

The API already emits these metrics from every process:

| Metric | Type | Labels / meaning |
|---|---|---|
| `atlas_build_info` | gauge | `version`; value 1 from each running API process |
| `atlas_http_requests_total` | counter | `method`, matched `route`, `status`; excludes /metrics scraping itself |
| `atlas_incidents_opened_total` | counter | Incidents created successfully |
| `atlas_incident_updates_total` | counter | Status updates accepted |
| `atlas_incidents_open` | gauge | Open incidents tracked by that process |

**Honest limits:** incident gauges/counters are per-process and in memory. With two replicas, each Pod only counts requests it handled from its own start, and values reset on restart. The dashboard sums current series and is useful for a quick live overview, not a billing-grade or cluster-wide business ledger. No latency histogram or tracing exists yet. Prometheus also produces its own scrape/up metrics; no claim is made about exact process memory use from the reservation table.

## Scrape path and security

- Chart 0.4.0 has `serviceMonitor.enabled: false` by default. Enabling it requires monitoring.coreos.com CRDs already installed.
- The EKS values file enables the ServiceMonitor. It selects the chart Service labels, scrapes Service port `http` at `/metrics` every 30 seconds with a 10-second timeout.
- The application NetworkPolicy keeps default-deny ingress. When `networkPolicies.allowMetricsScrapeIngress` is enabled, an additional ingress rule permits TCP to the application port only from Pods in namespace `monitoring` carrying `app.kubernetes.io/name: prometheus`. All other cross-namespace ingress remains denied.
- The expected Prometheus Pod label and the actual scrape path require live verification. No policy is deleted or broadened across namespaces to make it pass.
- Prometheus selects any ServiceMonitor/PrometheusRule because chart selector-nil defaults are disabled. The operator and generated Pods run in namespace `monitoring`.
- No Grafana admin password is committed. Create Secret `atlas-grafana-admin` with keys `admin-user` and `admin-password` out of band before installing.
- No Alertmanager or external notification channel is planned in this profile. Rules are evaluated and visible in Prometheus/Grafana; email/Slack/PagerDuty delivery is **not** claimed.

## Dashboards and alerts as code

`observability/manifests/` is rendered with Kustomize:

- `dashboards/atlas-overview.json`: Grafana dashboard with API request rate, 5xx error ratio, Open incidents, incident update counter, request rate by route/status, incident activity and 5xx rate by route.
- Kustomize generates ConfigMap `atlas-grafana-dashboard` with label `grafana_dashboard: 1`; Grafana sidecar provisioning is expected to load it. JSON structure is validated locally; live rendering by Grafana is pending.
- `prometheus-rules.yaml`: four alerts:
  - `AtlasMetricsAbsent`: no atlas_build_info for five minutes
  - `AtlasTargetDown`: Atlas scrape target up==0 for one minute
  - `AtlasApiHighErrorRatio`: 5xx ratio exceeds 5% for two minutes with nonzero traffic
  - `AtlasOpenIncidentsHigh`: summed process-local open-incident gauge exceeds 5 for 15 minutes

Offline verification already completed:

- Official kube-prometheus-stack 96.9.4 chart rendered with tuned values and included CRDs; exit 0.
- Rendered workload summary: three Deployments (Grafana, kube-state-metrics, Prometheus Operator), one node-exporter DaemonSet and one Prometheus custom resource. Grafana test Pod is a Helm test hook, not installed during normal sync. No Alertmanager was rendered.
- `helm lint --strict` passed for updated Atlas chart 0.4.0.
- Default Atlas render has no ServiceMonitor; EKS values render it with interval30s/timeout10s and the restricted scrape-ingress rule.
- `kubectl kustomize observability/manifests` succeeded and generated the labeled dashboard ConfigMap plus PrometheusRule.
- Official Prometheus `promtool v3.17.0` reported **SUCCESS: 4 rules found**.

These are offline checks. Nothing above proves live metrics flow, Grafana panel display, alert evaluation against real traffic or NetworkPolicy allowance for Prometheus.

## GitOps workflow

[observability-project.yaml](../gitops/argocd/observability-project.yaml) restricts Argo CD to this repository and namespace `monitoring`, permitting only namespaced ConfigMap and PrometheusRule resources. [observability-application.yaml](../gitops/argocd/observability-application.yaml) targets `observability/manifests` on branch `feature/observability` while this work is under review; it has automated prune/selfHeal and no cluster-scope permissions.

The Prometheus Operator CRDs and controller are bootstrapped separately with Helm; the GitOps Application manages only reviewed dashboards and rules. The Atlas ServiceMonitor is delivered by the existing Atlas Helm/GitOps Application. Namespace monitoring is created out of band so Argo does not need cluster-scope Namespace rights.

## Proposed approved verification session

No paid resources are created by this branch. A future live check should receive a fresh estimate and explicit approval.

Proposed capacity: **four eligible t4g.small workers** instead of three. Prometheus, Grafana, Operator, Argo CD, Kyverno and Atlas together may be tight on three 2GiB workers; a fourth gives about 8GiB total. This is a planning assumption, not a measured capacity proof.

Estimated run rate while active, based on earlier estimates rather than a new bill:

- base environment with two workers about US$0.24/hour
- Secrets Manager interface endpoint about US$0.02/hour
- extra two t4g.small workers about US$0.0424/hour
- **roughly US$0.30/hour**, about **US$0.90 for three hours**, before small data/tax usage and any snapshots
- Monitoring components run inside existing EKS workers; no managed Prometheus/Grafana/CloudWatch paid service required. Public container images pull through NAT and may add small data charges.

Planned live checks:

1. Refresh AWS login, capture current Billing, review Terraform plan with `eks_node_desired_size=4` and max4, apply only with approval.
2. Regenerate EKS values from fresh RDS host/secret ARN, commit them to the feature branch (never credentials). Install Argo and Kyverno with approved existing chart artifacts.
3. Create monitoring namespace and random Grafana admin Secret out of band. Install kube-prometheus-stack 96.9.4 with tracked values and wait for all components Ready. Observe actual node memory; if capacity is insufficient, stop and report rather than weakening unrelated controls.
4. Apply restricted AppProject/Application from branch. Wait for Argo Synced/Healthy for dashboards/rules and Atlas; confirm ServiceMonitor created and scrape target UP.
5. Call health, create/inspect incidents and error requests through temporary port-forward. Verify `atlas_build_info`, request counter by route/status, incident metrics and Prometheus query API. Verify Grafana health/datasource and dashboard provisioned, and alert rule groups evaluated. Trigger/evaluate conditions if practical; do not say alerts were delivered to humans because Alertmanager is disabled.
6. Manually edit a ConfigMap or PrometheusRule if done through GitOps to prove self-heal; revert. All UI access internal port-forward. No public ingress.
7. Destroy Argo Applications/releases, monitoring Helm release, Kyverno and approved Terraform targets with exact retained-baseline assertion; independently verify AWS inventory sparse baseline19, record Billing, publish evidence. Cancel any port-forward jobs. Never merge to main until user reviews; PR evidence updated.
