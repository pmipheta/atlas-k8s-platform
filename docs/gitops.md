# Argo CD GitOps

Status: **Argo CD GitOps verified live and all paid resources cleaned up on 2026-12-23.** Synced/Healthy deployment, live Kyverno-compatible chart fix, automatic drift repair, genuine Git-driven rollout at replicaCount2 and Git revert rollback to1 were observed. See [GitOps AWS verification and cleanup](gitops-verification.md). No AWS resources are currently running. Post-GitOps Billing screenshot recorded: Free Plan, US$0.00 due, US$139.58 credits remaining, 177 days remaining; project month-to-date shown as “—”. Display unchanged from before the session; no itemized credit consumption inferred.

## GitOps model

Git remains the source of truth for the Atlas application desired state. A developer changes tracked Helm values or chart code with a commit; Argo CD compares the desired manifests rendered from that commit with live Kubernetes objects and reconciles drift.

- AppProject atlas-platform restricts sources to the public repository URL and destination to the in-cluster API server and namespace atlas.
- It allows only namespaced application resources needed by this chart and denies cluster-scoped resource creation.
- Application atlas watches charts/atlas-incident-api at an explicit Git revision, renders with Helm releaseName atlas into namespace atlas, and uses automated prune + selfHeal with bounded retry backoff.
- Desired state includes image v0.8.0-arm64 from private ECR, Pod Identity secret ARN/host (non-password identifiers), TLS PostgreSQL mode, hardened NetworkPolicies, and 50m CPU / 128Mi memory requests with 250m CPU / 256Mi limits.
- No database password, AWS access key, kubeconfig or token is placed in Git. The chart still consumes DATABASE_SECRET_ARN through EKS Pod Identity; only its ARN and RDS hostname are Git configuration. The RDS host and secret ARN are created dynamically by Terraform in a timed session, so application.template.yaml must be rendered with fresh Terraform outputs before applying. It is a template, not a ready-to-sync live manifest. This is a known bootstrap coupling; environment-specific generated values are committed for the session and never claim secrets are stored in Git.

## Local manifests

- gitops/argocd/install-values.yaml: pins installation to official argo/argo-cd chart 10.20.13, app v3.6.7. Disables dex and notifications; ApplicationSet replicas 0; one each controller/server/repo-server; standalone Redis enabled; CRDs installed; ClusterIP-only internal UI/API; reconciliation timeout about 30s.
- gitops/argocd/appproject.yaml: restricted AppProject.
- gitops/argocd/application.template.yaml: GitOps Application with placeholders for Git revision, fresh RDS host and secret ARN, automatic prune/selfHeal and sync options.

Offline Helm template render passed. Parsed rendered workloads: StatefulSet argocd-application-controller replicas1, Deployments argocd-server1, argocd-repo-server1, argocd-redis1, argocd-applicationset-controller0; one init/cleanup Job manifest also rendered. No public ingress/Service type was observed in this render. Full operation, webhook health, images, CRDs and memory footprint remain to be verified in cluster.

## Proposed timed verification (requires fresh explicit approval)

Cost and capacity:
- Earlier security environment estimate was about US$0.24/hour including two t4g.small workers, EKS, NAT/EBS, RDS db.t4g.micro+gp3.
- The security session added added a Secrets Manager interface endpoint in two AZs, estimated roughly US$0.02/hour plus data.
- Adding Argo CD plus Kyverno to two 2GiB t4g.small workers may be tight. Proposed third eligible t4g.small on-demand worker adds US$0.0212/hour and gives roughly 6GiB cluster capacity. Draft total approximately US$0.28/hour, about US$0.84 for3h before small data/tax/snapshot usage. This is an estimate, not a measured bill or capacity guarantee. Worker count override must be reviewed in plan.
- ECR keeps seven small ARM64 images. No public LoadBalancer/DNS/TLS certificate needed; Argo UI remains internal via temporary port-forward.

Session acceptance:
1. Fresh aws login, Billing screenshot, review Terraform plan adding third worker only; apply approved plan. Build image already v0.5.0 exists.
2. Render application values from fresh Terraform outputs, commit and push tracked Git state at immutable revision. Never commit credentials.
3. Install pinned Argo CD with local minimal values via Helm. Wait for components Ready; inspect resource usage against node capacity.
4. Apply AppProject and rendered Application using admin kubeconfig out of band. Do not give Argo cluster-admin.
5. Verify via Argo API/CLI and kubectl: Synced, Healthy, app Pod Ready zero restarts; no static DB secret; NetworkPolicy/Pod Identity still effective.
6. Drift proof: manually change an unmanaged desired field (e.g. scale Deployment replicas beyond Git desired), observe OutOfSync then automated selfHeal returns to Git value and Synced/Healthy.
7. Git rollout proof: commit a new desired replica count or safe chart setting, push to main, wait for Argo automatic reconcile, record new revision/operation and live state.
8. Git rollback proof: git revert that change (or revert commit) and push, wait for Argo to restore prior desired state and Healthy.
9. Optional failure observation: delete Argo-managed app Pod; deployment reconciler/Argo self-heal should recreate it; do not claim without recording.
10. Cleanup: delete Application with cascade or uninstall atlas/Argo releases, uninstall Kyverno, render targeted Terraform destroy list from actual state excluding explicit retained baseline. Do not repeat the Workload security manual target filter mistake; verify state equals explicit baseline allowlist before destroy. Live inventory EKS[], RDS[], snapshots[], EC2/EBS[], NAT nondeleted[], EIPs[], VPC endpoints[], extra SG[], project IAM roles[], baseline19, ECR images. Fresh Billing screenshot. Update docs and push.

## Honest scope limits

Argo CD provides delivery/reconciliation, not production HA or backups. Installing Argo once manually is bootstrap; self-management is not required for this milestone. No cluster-admin to Argo, no GitHub app/private repo since repository is public read-only, no Image Updater, no ApplicationSets, no progressive delivery (Argo Rollouts), no monitoring stack/HPA. The RDS admin credential limitation from Workload security remains open. Later workstreams remain separate.
