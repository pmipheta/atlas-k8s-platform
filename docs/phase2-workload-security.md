# Phase 2 — Workload security (in progress)

Status: **local implementation and static validation only.** No Phase 2 AWS resource has been applied and no Phase 2 security control has yet been verified against live AWS admission, IAM or network enforcement.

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

terraform fmt/validate passed statically. No plan against a fresh live state has been produced for Phase 2 yet; existing EKS/RDS paid resources are destroyed.

## Known gaps and next steps

1. **Database least privilege is not yet complete.** Pod Identity removes the manually copied Kubernetes database Secret, but the RDS-managed master credential still belongs to atlas_admin. A separate runtime role restricted to needed SELECT/INSERT/UPDATE and sequence privileges, with migration/admin separated, remains required before calling database access least privilege.
2. Add and validate admission policies (e.g. Kyverno) rejecting privileged/host-access Pods, missing non-root/read-only-root settings, unpinned/unapproved registries, or missing resources. Not implemented yet.
3. Load the boto3 runtime image and exercise Pod Identity against AWS Secrets Manager. Deliberately test access to an unauthorized secret ARN is denied.
4. Test NetworkPolicy enforcement live: DNS/RDS/agent allowed; unrelated egress and cross-namespace ingress denied. CNI add-on migration with OVERWRITE must be reviewed in a fresh plan.
5. Validate upgraded chart/app on EKS with a new timed estimate and explicit approval; then destroy, verify cleanup, record Billing, update docs.
6. Later phases (Argo CD, Prometheus/Grafana, autoscaling, resilience, ingress/frontend) remain separate and unclaimed.
