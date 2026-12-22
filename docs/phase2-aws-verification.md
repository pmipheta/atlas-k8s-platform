# Phase 2 — AWS workload security verification (cleanup pending)

Timed verification · 2026-12-23 +07 · Sydney ap-southeast-2

## Verified live

- Published image v0.5.0-arm64 digest sha256:8a29533153ffdd548d73516ae7b77a3f4565bc6ce28cd2d079254f75f694a382, 69.3MiB. User built the ARM64 image; assistant completed ECR helper login/push through the user's normal PowerShell after earlier missing-login push failed.
- Terraform created 24-resource environment, with an interruption after RDS create wait hit ExpiredToken. Live RDS finished creating and was available; Terraform local state was locally untainted without recreating healthy RDS. Remaining reconciliation was exactly 2 adds (IAM inline policy + Pod Identity association). Security endpoint later added 3 resources.
- EKS 1.36.8, two ARM64 workers Ready; EKS Pod Identity Agent DaemonSet and VPC CNI added, Kyverno controller Running.
- Application release atlas with chart0.3.0 / app0.5.0 using image v0.5.0-arm64. Pod Running/Ready zero restarts. No static database Secret exists for the application; namespace contains only Helm release Secret and default service account plus dedicated SA atlas-atlas-incident-api.
- Pod Identity Agent injects AWS_CONTAINER_CREDENTIALS_FULL_URI=http://169.254.170.23/v1/credentials and projected token file. This is SDK credential-chain authentication, not a copied access key.
- Startup initially hung because egress NetworkPolicy blocked Secrets Manager public HTTPS. Added private Secrets Manager interface endpoint in two private subnets with private DNS and cluster-only TCP443 SG; NetworkPolicy allows HTTPS only to private subnet CIDRs. Next startup succeeded in seconds. Then a diagnostic exec OOM-killed because default memory limit128Mi was low for a second Python+boto3 process; raised live chart and committed defaults to requests128Mi / limit256Mi. Final Pod Running/Ready zero restarts.
- Authorized Secrets Manager GetSecretValue for DATABASE_SECRET_ARN succeeded from application Pod; keys username,password only. Attempted GetSecretValue for an explicitly unauthorized secret ARN returned AccessDeniedException. A diagnostic STS GetCallerIdentity call hung because public STS egress is intentionally blocked; it was not needed and not claimed.
- Direct application-container check used Pod Identity to resolve DSN then psycopg connected: TLS=True, database=atlas, user=atlas_admin, migrations=1. RDS admin remains a documented limitation, not least-privilege DB role.
- NetworkPolicies live: Pod Identity Agent link-local reachable; DNS resolves; public TCP443 to test address timed out; same-namespace temporary probe to Atlas Service returned SERVICE_TCP_ALLOWED; cross-namespace default probe returned SERVICE_TCP_BLOCKED TimeoutError. Temporary probes deleted/ignored cleanup.
- Kyverno v1.20.0 chart3.10.0 installed minimal admission-only controller (replicas1, background/cleanup/reports disabled). All four CEL ValidatingPolicy readiness columns showed true. Live API server accepted compliant hardened atlas-good Pod and accepted out-of-scope namespace Pod; unsafe Pods were rejected. Captured webhook error: admission webhook vpol.validate.kyverno.svc-fail denied request: Policy atlas-pod-hardening failed with non-root/read-only/capability requirement. Offline Kyverno CLI test matrix already proved each of four policies independently, 28/28 expected outcomes.

## Cleanup status — NOT fully verified

Kyverno and Atlas Helm releases were uninstalled successfully. Targeted Terraform destroy began for 27 added resources (24 primary +3 endpoint). Observed destruction complete for RDS instance, RDS snapshots earlier, Secrets Manager VPC endpoint, endpoint SG/rule, RDS subnet/SG/parameter resources. Terraform then waited on EKS node-group deletion and hit ExpiredToken at 00:22:53. Cleanup is NOT complete or verified. No claim should be made that EKS resources stopped billing until live inventory confirms. Remaining task: user refresh aws login, inspect live EKS/nodegroups/EC2/NAT/EIP/IAM and reconcile/rerun targeted destroy safely, verify Billing, then record final cleanup. Goal remains active/blocked on login.

## Commands/source to commit

Chart values updated (memory256Mi, private HTTPS egress CIDRs); templates/networkpolicies and security.tf endpoint committed with evidence. Never include kubeconfigs, ECR token files or DSNs.
