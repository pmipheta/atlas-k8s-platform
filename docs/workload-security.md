# Workload security design and validation

Status: **implemented and verified live on AWS on 2026-12-23; related paid resources were destroyed after evidence collection.** This page preserves the design, local checks and earlier planning notes. Live results are in [AWS workload security verification](security-verification.md).

## Implemented locally

### Pod Identity application support and chart wiring

- App source version **0.5.0**; chart **0.3.0 / appVersion 0.5.0**.
- New dependency boto3 1.45.6; AWS credential resolution is lazy and used only when DATABASE_SECRET_ARN is configured.
- App can read a Secrets Manager JSON credential (username/password) using the standard AWS SDK credential chain supplied to a Pod by EKS Pod Identity. It constructs a URL-encoded TLS DSN in memory. Static DATABASE_URL remains for local/backward compatibility; setting both is rejected.
- AWS ARN validation includes RDS-managed names such as rds!db-…; malformed ARN/payloads and TLS-disabled settings fail safely without echoing credentials.
- Chart creates ServiceAccount atlas-atlas-incident-api with automountServiceAccountToken false. Pod Identity in PostgreSQL mode sets DATABASE_SECRET_ARN, DB_HOST/PORT/NAME/SSLMODE and AWS_REGION; no database Secret is mounted or rendered.
- Legacy static Secret mode still renders DATABASE_URL secretKeyRef; missing or conflicting credential sources are rejected by schema/template checks.
- Current tests: 34 discovered; **27 non-database unit/config tests passed, 7 live-PostgreSQL tests skipped** because local test server is stopped. Those seven passed earlier against PostgreSQL 17.7. New Pod Identity credential tests use a fake SDK client; boto3 real retrieval is not yet tested on AWS.

### NetworkPolicies in Helm

When networkPolicies.enabled is true (default), the chart renders:

1. Default deny ingress and egress for Atlas application Pods selected by chart labels.
2. Required egress in PostgreSQL mode: TCP 5432 only to the three configured private-subnet CIDRs; UDP/TCP 53 DNS to kube-system kube-dns Pods; TCP 80 to 169.254.170.23/32 for the node-local EKS Pod Identity Agent.
3. Ingress to application Pods only from Pods in the same namespace on the configured container port.

Static-secret/local mode does not open 5432 or Pod Identity agent egress. Enforcement requires the VPC CNI network-policy capability; docs and policies alone do not block traffic. Kubelet probes are node-originated traffic and are expected to remain allowed by the CNI. Live allow/deny tests remain required.

### Terraform prepared (not applied)

security.tf adds:

- EKS Pod Identity Agent managed add-on
- VPC CNI managed add-on with enableNetworkPolicy=true
- Application IAM role trusted by pods.eks.amazonaws.com with sts:AssumeRole and sts:TagSession
- Inline policy granting only secretsmanager:GetSecretValue on exactly the RDS-managed master secret ARN
- aws_eks_pod_identity_association for namespace atlas and ServiceAccount atlas-atlas-incident-api
- Outputs for role and association ARNs

terraform fmt/validate passed statically. Read-only live plan on 2026-12-22 at 23:22 +07: **24 to add, 0 to change, 0 to destroy** — the previous 19 EKS/RDS resources plus five security resources: aws_eks_addon.vpc_cni with enableNetworkPolicy=true, aws_eks_addon.pod_identity_agent, aws_iam_role.atlas_app_secret trusted by pods.eks.amazonaws.com with AssumeRole/TagSession, aws_iam_role_policy.atlas_app_secret allowing secretsmanager:GetSecretValue only on the RDS managed secret ARN, and aws_eks_pod_identity_association.atlas_app for namespace atlas / ServiceAccount atlas-atlas-incident-api. Plan exit 0; nothing applied. No v0.5.0 image is in ECR yet, so rollout has not started.

### Admission policies — implemented and offline-tested with Kyverno v1.20.0

security/kyverno/policies.yaml contains four CEL ValidatingPolicy resources (policies.kyverno.io/v1), scoped by expression to namespace atlas:

- atlas-pod-hardening: pod runAsNonRoot=true; every container/initContainer must set readOnlyRootFilesystem, runAsNonRoot, allowPrivilegeEscalation=false, privileged=false, drop ALL capability.
- atlas-resource-controls: every container/initContainer must declare non-empty CPU and memory requests and limits.
- atlas-approved-registry: only project ECR atlas-api images with explicit non-latest tag; applies to containers and initContainers.
- atlas-no-host-access: deny hostNetwork, hostPID, hostIPC, hostPath volumes, and hostPort.

Older pattern-style ClusterPolicy was initially attempted but Kyverno v1.20 CLI loaded zero rules; policies were migrated to current CEL ValidatingPolicy format rather than claiming old syntax worked.

The official Kyverno CLI v1.20.0 Windows archive was downloaded into ignored tools; its SHA-256 matched GitHub's published asset digest. security/kyverno/tests/kyverno-test.yaml uses apiVersion cli.kyverno.io/v1alpha1, kind Test. Command: kyverno test security/kyverno/tests. Observed: **28 tests passed, 0 failed**, exit 0.

Test matrix: compliant Pod passes all four policies. A deliberately privileged/root/read-write Pod fails hardening only. Missing memory limit fails resource controls only. nginx:latest fails registry policy. Correct ECR repo with :latest fails registry policy. Host network/PID/IPC/hostPath/hostPort fails no-host-access only. An unsafe Pod in another namespace passes (outside policy scope). These are offline policy-engine evaluations; Kyverno controller installation and live API-server admission rejection still require AWS verification.

## AWS verification plan (pre-run notes; completed 2026-12-23)

- Cost basis remains the earlier two-worker environment: about US$0.21/hour for EKS/workers/NAT/EBS plus about US$0.029/hour for RDS/20GiB gp3, roughly **US$0.24/hour**, before usage/tax. Kyverno and Pod Identity Agent consume CPU/memory on existing workers; no larger node type or additional managed AWS service is planned for this minimal validation.
- Current official Kyverno Helm chart is **kyverno/kyverno 3.10.0 / app v1.20.0**. A local helm template render using only admissionController.replicas=1, backgroundController.enabled=false, cleanupController.enabled=false, reportsController.enabled=false produced one admission-controller Deployment; chart defaults for that container include requests 10m CPU / 64Mi and limits 100m / 256Mi. Chart hooks for migration/cleanup also appear in rendered manifests and must be reviewed in plan. This footprint was NOT load-tested.
- Draft install form to review before use: helm upgrade --install kyverno kyverno/kyverno --namespace kyverno --create-namespace --set admissionController.replicas=1 --set backgroundController.enabled=false --set cleanupController.enabled=false --set reportsController.enabled=false. Then apply security/kyverno/policies.yaml, wait for Kyverno webhook/CRDs ready, test compliant Atlas Pod and rejected unsafe Pods, and uninstall/delete namespace during cleanup.
- Application image must be rebuilt as v0.5.0-arm64 with boto3 before the paid session. Pod Identity requires the add-on and role/association; NetworkPolicy requires CNI enforcement enabled. Risk: VPC CNI add-on migration with OVERWRITE may affect running pods; expect a fresh plan and possibly controlled rollout. RDS secret credential is still master account; least-privilege DB runtime role is a known gap rather than a claimed control.
- Need fresh explicit user approval for timed paid session; no Workload security AWS resources have been created.

## Pre-verification gaps and next steps (historical; superseded by the live record)

1. **Database least privilege is not yet complete.** Pod Identity removes the manually copied Kubernetes database Secret, but the RDS-managed master credential still belongs to atlas_admin. A separate runtime role restricted to needed SELECT/INSERT/UPDATE and sequence privileges, with migration/admin separated, remains required before calling database access least privilege.
2. Admission policies are implemented and passed 28/28 offline Kyverno expectations. Still install a supported Kyverno controller in a timed cluster, apply policies and verify live admission rejection of unsafe Pods.
3. Load the boto3 runtime image and exercise Pod Identity against AWS Secrets Manager. Deliberately test access to an unauthorized secret ARN is denied.
4. Test NetworkPolicy enforcement live: DNS/RDS/agent allowed; unrelated egress and cross-namespace ingress denied. CNI add-on migration with OVERWRITE must be reviewed in a fresh plan.
5. Validate upgraded chart/app on EKS with a new timed estimate and explicit approval; then destroy, verify cleanup, record Billing, update docs.
6. Later workstreams (Argo CD, Prometheus/Grafana, autoscaling, resilience, ingress/frontend) remain separate and unclaimed.
