# Observability — live verification and cleanup

Verified **2026-12-24 03:17–04:20 +07** in Asia Pacific (Sydney), under explicit approval for a timed session estimated around US$0.30/hour for up to three hours. All paid resources were destroyed and the full independent inventory is clean. The learner reports the Billing display is still the same after cleanup; this is a user report, not a new screenshot in this record, and no itemized usage amount is inferred.

## Deployed through GitOps on a feature branch

- Branch `feature/observability`; draft PR #1. `main` was not changed by this work.
- Terraform plan/apply: **27 resources to add**, four eligible t4g.small workers desired/maximum4, private encrypted RDS PostgreSQL17.7, Secrets Manager endpoint, CNI network policies, Pod Identity Agent/role/association. RDS creation outlived one temporary login, was checked `available`, then only its local taint was removed and the two remaining IAM resources reconciled without replacing the database.
- Fresh session-specific non-secret RDS ARN stored in tracked `values-eks.yaml`; no passwords or tokens committed.
- Argo CD 3.6.7 chart10.20.13, Kyverno v1.20.0 and kube-prometheus-stack96.9.4/v0.96.0 installed using reviewed pinned charts.
- Monitoring Helm first wait timed out while Grafana13.4.1 was initializing; logs showed sqlite/API startup contention under the250m CPU limit, not a crash. It became3/3 Ready; rerun `helm upgrade --wait` exited0. Prometheus2/2, Operator, kube-state-metrics and four node-exporter Pods were Running. Four workers Ready.
- Grafana admin password generated randomly in memory, stored only in cluster Secret `atlas-grafana-admin`, never printed or committed.

## Live evidence

### GitOps

- Restricted AppProject initially rejected the new namespaced ServiceMonitor; least-privilege fix added only `monitoring.coreos.com/ServiceMonitor` in commit2937db5. Applied updated project and recreated only the Atlas Application to clear its old retry.
- Application atlas: **Synced / Healthy**, operation Succeeded, revision2937db5; Atlas Pod `atlas-atlas-incident-api-6c7b5f9bb7-dlq94` **1/1 Running**, zero restarts. ServiceMonitor `atlas-atlas-incident-api` created in atlas namespace.
- Application atlas-observability: **Synced / Healthy**, operation Succeeded, revision matching the branch. It managed ConfigMap `atlas-grafana-dashboard-tg9mtk6d24` and PrometheusRule `atlas-api-alerts` in monitoring namespace. AppProject permits only namespaced ConfigMap/PrometheusRule for the restricted repo/destination.
- Application spec was bootstrapped out of band and resource contents remain Git-managed. No direct push to main occurred.

### Prometheus and Atlas metrics

- Target discovered: `http://10.42.25.92:8080/metrics`, health **up**, no lastError.
- At first check before operator reload, target count was zero and AtlasMetricsAbsent was **firing**. After discovery it became **inactive**, proving the alert rule responded to real missing-then-present telemetry.
- Live queries stored in Prometheus:
  - `atlas_build_info{version="0.5.0"} 1`, job atlas-atlas-incident-api
  - `atlas_http_requests_total{route="/healthz",status="200"} 13`
  - `atlas_incidents_opened_total 1`
  - `atlas_incident_updates_total 1`
  - `atlas_incidents_open 0`
- These incident values came from a real HTTP flow through temporary internal port-forward: register service payments, open incident inc_eba5aad10e52f8c0, append resolved update, then scrape. Test data lived only in the timed database.
- All four rules reported `health=ok`: AtlasMetricsAbsent inactive, AtlasTargetDown inactive, AtlasApiHighErrorRatio inactive, AtlasOpenIncidentsHigh inactive. Syntax validated by promtool3.17.0; availability rule observed transitioning firing→inactive. No claim of human alert notification: Alertmanager is disabled.

### Grafana

- `/api/health`: database **ok**, version13.4.1.
- Datasources provisioned: **Prometheus**, type prometheus, default true; Alertmanager type object exists but no Alertmanager workload rendered/enabled.
- `/api/dashboards/uid/atlas-overview`: title **Atlas API Overview**, **7 panels**, `provisioned=true`.
- All three Grafana containers Running/Ready. UI/API reached only over temporary localhost port-forward, never public ingress.

### Security path

- Existing Kyverno policies applied. Atlas Pod Running proves rendered Deployment passes them.
- Prometheus successfully scraped Atlas port8080 from monitoring namespace through the new NetworkPolicy ingress rule restricted to Pods with label app.kubernetes.io/name=prometheus. No cross-namespace deny-all policy was removed.
- Application uses Pod Identity secret retrieval and TLS PostgreSQL; live API read/write succeeded. Database admin master-account limitation remains.
- Metric limitations remain: incident counters/gauges are process-local and reset on restart; no request-latency histogram or distributed tracing yet. The dashboard shows real live request/traffic and incident telemetry but is not a cluster-wide durable business ledger.

## Cleanup

Temporary port-forward jobs closed. Argo Applications deleted through normal finalizers; Atlas workload and Git-managed observability resources were removed. Kyverno and Argo CD Helm releases uninstalled successfully. Monitoring Helm uninstall timed out, so Terraform cluster deletion was used to remove the remaining cluster and its contents.

Guarded Terraform destroy asserted managed46, retained19 baseline addresses, destroyed27 target addresses. Result exit0 at **04:17:05 +07**, **27 destroyed**, including RDS, endpoint, node group, EKS cluster, NAT/EIP and IAM. State is exactly the retained **19** free VPC/ECR baseline resources.

Independent live checks confirmed **EKS clusters [], RDS instances [], RDS snapshots [], project EC2 count0, EBS volumes [], non-deleted NAT gateways [], allocated Elastic IPs [], non-deleted VPC endpoints [], VPC security groups only default, project IAM roles0, ECR tagged images3**, and Terraform managed count19. The first partial inventory attempt hit credential expiry; after refresh, the remaining checks completed at **2026-12-24 04:20:20 +07**. The learner reports Billing is still the same after cleanup: last recorded display was Free Plan, US$0.00 due, US$139.58 credits remaining, 177 days remaining. This post-cleanup figure is learner-reported rather than a new screenshot, and does not establish itemized consumption.

## Screenshot rerun and final cleanup

After the first verified run, the learner requested authentic UI screenshots, so a second timed environment was created using branch commit90d7070 with refreshed non-secret RDS identifiers. The full stack was again deployed and reached two Synced/Healthy Argo Applications; Atlas Pod was Ready at revision90d7070. Real traffic created services payments and identity, incidents inc_1afc688fa826e829 (resolved after identified and monitoring updates), inc_3f3156d21c17ce47 (investigating), and inc_890a6f75c15cca81 (identified). Current process metrics were opened3, updates4, open2.

Prometheus and Grafana were captured in actual Chrome UI under docs/evidence/observability with explanations in [authentic UI screenshots](observability-screenshots.md). Prometheus targets showed Atlas endpoint UP. Prometheus query showed atlas_build_info version0.5.0 value1. Grafana Atlas API Overview showed request rate0.300req/s, open incidents2, incident updates4, and real request/incident timeseries. Error panels showed No data because no5xx traffic was generated; this is not a measured zero error rate. Grafana data-sources page showed Prometheus as default.

A real tuning problem surfaced during browser capture: Grafana13.4.1 with250m CPU/256Mi memory could return its health API yet leave the frontend on Loading for minutes. Restarting only its Pod did not fix the UI at that CPU limit. Tracked values were raised to requests100m CPU/256Mi memory and limits1CPU/512Mi. After Helm rolled the Pod, both dashboard and data-sources pages rendered successfully. This adjustment is committed; no application or admission policy was weakened.

All temporary tunnels and the isolated headless Chrome were closed. Cleanup began immediately after capture and again outlived one short-lived AWS login. When resumed, RDS instances were already absent and no project worker EC2 instances were active; Terraform state had39 resources:19 protected baseline plus20 remaining targets, with some stale entries. Guarded destroy destroyed the remaining18 actual resources and refreshed away2 already-deleted entries. **Destroy exited0 at2026-12-24 05:38:49 +07.** Independent live inventory at05:39:00 +07 confirmed EKS[], RDS instances[], snapshots[], project EC2 count0, EBS[], nondeleted NAT[], allocated EIPs[], nondeleted endpoints[], VPC security groups only default, project IAM roles0, ECR tagged images3. Terraform state is exactly19 baseline resources. Post-screenshot-session Billing has not yet been supplied; earlier learner report was that Billing was unchanged.
