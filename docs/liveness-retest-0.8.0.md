# v0.8.0 liveness retest — 2026-12-25 18:04–18:44 +07

Status: **aborted before application rollout/failover; all paid resources removed and independently verified clean.** Approval: up to US$0.30 and 45 minutes; learner also requested a light-only frontend redesign using ui-ux-pro-max.

## Delivered

- Light-only console commit f1f5f3a, ui-ux-pro-max design system persisted at design-system/atlas-incident-console/MASTER.md and pages/console.md. Light screenshots docs/evidence/ui/console-desktop-1440.png and console-compact-500.png. CI run 51774299954 all five jobs success.
- Built and pushed **v0.8.0-arm64**, ECR digest **sha256:5a2e2ef09207f323571f768a208e3f04913f6b45192f75158612bee4c6926675**. Includes event-loop offload liveness fix and redesigned light UI. ECR now retains seven images v0.3.0,v0.4.0,v0.5.0,v0.6.1,v0.7.0,v0.7.1,v0.8.0.
- Session values commit f5dfaa4 target v0.8.0-arm64, auth enabled, two-replica source/HPA min2,max4,zone spread,PDB min1, no ingress/certificate/ALB.
- Fresh plan:37 additions,0 change,0 destroy. Applied direct Helm (no LBC). Argo CD/Kyverno were installed for rollout but then uninstalled before testing to save teardown time; final test approach was direct pinned Helm after RDS readiness.

## Timeline

- 17:59–18:04: build/push approved0.8.0 image.
- Apply started18:04:58. EKS and four workers ready; RDS was initially created single-AZ with pending Multi-AZ conversion. Login refreshed proactively; apply completed all37 additions at18:30:26 after RDS creation took**17m09s**.
- 18:24–18:25: pre-staged exact-byte temporary Kubernetes auth Secret (password40bytes/username14bytes) and uninstalled Argo/Kyverno concurrently.
- 18:29–18:30: tried direct Helm slightly before AWS reported available. First migration attempts failed while database unavailable; Helm pre-install timed out at45s and release marked failed. Once RDS became available, latest migration Pod logged database_migrations_complete runtime_role=atlas_runtime privileges=least-privilege and Job reached1/1 Complete at18:31:24. Helm release failed revision was uninstalled18:31:56; **application Deployment/runtime Pods were never released and no load/failover ran**.
- Decision at18:31: remaining approved time could not fit live load/failover validation plus safe cleanup. Aborted again rather than claim success.

## Cleanup and final inventory

- Guarded Terraform destroy started18:32:05 for37 resources (state56=19 baseline+37). First pass removed RDS(3m24),runtime/UI Secrets/versions/random state,IAM roles/policies/associations,metrics/PodIdentity/CNI add-ons,Secrets endpoint etc. Login expired18:37:34 during node-group polling; refreshed. Residual state31=19+12; resumed guarded destroy. Final12 removed, **exit0 at18:43:34**.
- Independent inventory **2026-12-25 18:43:47 +07**:EKS[],RDS[],snapshots[],projectEC2 0,EBS[],NAT[],EIPs[],endpoints[],default SG only,project IAM roles0,policies0,Secrets[] including managed RDS/planned deletion,ALBs[],ACM[],ECR tags list above. Terraform managed resources**19 baseline only**.
- Temporary ECR helper config/token,retest kubeconfig and load scripts removed. No paid resources remain.

## Time/cost outcome

- Paid-resource active interval18:04:58→18:43:34=**38m36s**, within approved45-minute window. From image publication17:59:54 through cleanup=43m40s, also within45m. No overrun this time.
- Estimate at US$0.30–0.35/hour for0.643hours ≈**US$0.19–0.23** before small data/tax/rounding. Even the upper planning estimate is about US$0.23, under the US$0.30 budget cap; billed actual is not known. Billed actual unknown; last learner-reported balanceUS$137.54 predates earlier sessions. Check fresh Billing.

## Honest conclusion

The light-theme frontend redesign is complete/CI-verified with authentic screenshots. The v0.8.0 migration hook succeeded on real Multi-AZ RDS after temporary readiness delay, but **no authenticated load and no RDS failover test occurred; restartCount0 during failover remains unverified**. AWS creation/convert timing consumes most of a30–45 minute budget. Any further retest should reserve a longer window (e.g.60–75 minutes) or pre-provision a persistent database, but new paid approval is required.