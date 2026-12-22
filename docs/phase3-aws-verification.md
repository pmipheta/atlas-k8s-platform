# Phase 3 — Argo CD GitOps verified live and cleaned up

Verified 2026-12-23 01:15–02:13 +07 in ap-southeast-2 under the learner-approved timed session. **Post-Phase-3 Billing screenshot recorded.** Learner supplied screenshot after cleanup: Free Plan, **US$0.00 amount due**, **177 days remaining (Jun 16, 2027)**, **US$139.58 credits remaining**. Cost by project shows atlas-k8s-project with month-to-date “—” and month-end forecast “—”, accompanied by “All usage is covered by your AWS Free Tier credits.” The displayed balance is unchanged from the pre-Phase-3 screenshot. This is the observed Billing display only; it does not establish a zero dollar cost or itemized credit consumption.

## Local and Git artifacts

- gitops/argocd/install-values.yaml pins official argo/argo-cd 10.20.13 (app v3.6.7), ClusterIP-only internal, DEX/notifications disabled, ApplicationSet replicas0, controller/server/repo-server/Redis one each.
- gitops/argocd/appproject.yaml restricts Atlas source repository and destination namespace atlas, forbids cluster-scoped resources.
- gitops/argocd/application.template.yaml has placeholders for bootstrap values. Rendered gitops/argocd/application.yaml records non-secret identifiers for this timed session.
- Application uses automated prune/selfHeal, targetRevision main, Helm valueFiles values-phase3-eks.yaml. Environment image tag, replicaCount, RDS hostname and secret ARN, and NetworkPolicy settings live in the Git-tracked chart values file, not embedded in Application spec.
- No database password, AWS key, token or kubeconfig was committed. Namespace atlas is created out of band so Argo never needs cluster-scoped Namespace permission. Initial restricted project correctly rejected CreateNamespace=true; removed it in commit a09ec1e.

## Live verification evidence

- Terraform plan/apply for three t4g.small workers. First apply waited on RDS until token expired; RDS live status was available, stale tainted state was locally untainted only after checking healthy status, then final reconciliation applied two remaining IAM policy/association resources. Same security controls as Phase 2: Pod Identity Agent, VPC CNI network-policy enforcement, IAM GetSecretValue only on the RDS secret, CNI private Secrets Manager endpoint.
- Helm installed Argo CD 10.20.13 and minimal Kyverno v1.20.0 admission controller. Argo workloads Ready.
- Initial Application sync at Git revision 359f9ce and then 62c063d reached Synced/Healthy; application Pod Ready with zero restarts.
- Real integration bug found: chart rendered securityContext omitted explicit privileged:false, which Kyverno CEL policy requires. Argo self-heal patch to manually drifted Deployment was denied. Fixed in commit 62c063d and pushed. First repeat still failed because repo-server served cached manifest for old revision a09ec1e despite Application reporting new revision. Restarting repo-server and recreating the Application cleared stale operation/cache; it then rendered 62c063d and admitted the Pod with no exemption or policy weakening.
- Manual drift: kubectl scale Deployment from Git desired 1 to 3. Argo restored replicas to1 Ready and operation Succeeded, without manual sync. This was verified after the template migration and cache correction; earlier failed self-heal attempts are recorded above, not hidden.
- First attempted rollout commit d2ff400 changed replicaCount embedded in Application spec, which Argo does not re-read from Git. Live stayed1; this was NOT counted as proof. Commit feda73b moved environment values into Git-tracked Helm values file; Application bootstrap spec updated to valueFiles. Argo synced feda73b Synced/Healthy at1 replica.
- Genuine Git rollout: commit 269c09d changed tracked values-phase3-eks.yaml replicaCount1 to2 and was pushed to public main. Argo automatically re-polled and operated at revision 269c09df6e0f3215518ab81bbac0317223ce86aa, started 2026-12-22T18:56:27Z (01:56:27 +07). Operation Succeeded; Deployment desired2 Ready2 Synced/Healthy. Pods atlas-atlas-incident-api-7ff576465f-4gqgq on node ip-10-42-42-252 and atlas-atlas-incident-api-7ff576465f-wrcrq on ip-10-42-28-4 both1/1 Running, different nodes.
- Genuine Git rollback: git revert 269c09d created commit 6b6852a and pushed. Argo automatically operated on revision 6b6852adc2468c300a5e0da66d96d3c9d9e2781f at 2026-12-22T18:58:55Z (01:58:55 +07). Operation Succeeded; replicas1 Ready1 Synced/Healthy; only wrcrq Pod remained.

## Cleanup completed and verified

Deleted Argo Application through normal finalizer path after healthy sync. Helm uninstalled argocd and kyverno successfully. Targeted Terraform destroy explicitly asserted the 19 baseline addresses before running. First destroy removed RDS, snapshots, endpoint/security groups and several IAM/add-ons before token expired waiting for EKS node group. After refresh, live state showed node group DELETING and no active worker EC2. Safety assertion checked managed31, kept19, targets12; resumed destroy exited0 at02:12:35 with12 destroyed.

Independent live inventory at02:12:46 +07: EKS clusters[], RDS instances[], RDS snapshots[], project-tagged EC2 active0, EBS volumes[], nondeleted NAT[], EIPs[], nondeleted VPC endpoints[], VPC security groups only default, project IAM roles0. ECR tagged images3. Terraform managed state19 exactly: VPC, internet gateway, two route tables, public internet route, six subnets, six route-table associations, ECR repository and lifecycle policy. No paid compute/database/endpoint/snapshot remains.

## Limits and follow-up

- No Argo CD installation is left running; this is a verified timed GitOps exercise, not a managed service. GitOps Application values file retains non-secret identifiers for the destroyed timed database; a future session must regenerate them from current Terraform outputs before syncing. It is not currently deployable without bootstrap updates.
- Database still uses RDS-managed master account rather than a separate restricted runtime role; Pod Identity solves secret distribution and IAM scope, not DB role least privilege.
- Argo was installed with Helm/admin kubeconfig, not self-managed; no SSO, HA, sealed-secrets/external-secrets operator, ApplicationSets, Rollouts, image automation, monitoring, HPA, backup or production DNS/TLS.
- Phase 3 Billing screenshot not yet provided; costs and display balance remain separately recorded. Phase 4 observability/autoscaling and resilience/front end are not included.
