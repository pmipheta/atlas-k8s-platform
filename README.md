# Atlas Kubernetes Platform

[![Continuous Integration](https://github.com/pmipheta/atlas-k8s-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pmipheta/atlas-k8s-platform/actions/workflows/ci.yml)

Atlas is a small, cost-controlled cloud platform for tracking service incidents. It is a personal portfolio project built to demonstrate practical AWS, Kubernetes, platform security, GitOps and observability skills.

It is not a commercial production service. The design choices, evidence and remaining limitations are documented explicitly.

## Live VPS demo

**Open the console:** <https://atlas.srv1971066.hstgr.cloud/ui>

The console is **public read-only**: anyone can view incidents and timelines without an account. To register services or create/update incidents, choose **Admin sign in**; every write and the admin session probe require bcrypt Basic Auth at Traefik. Admin credentials stay in the browser tab's session storage and are managed privately by the repository owner. The persistent VPS demo uses Docker Compose, PostgreSQL storage, a restricted runtime database role and existing Traefik TLS. See the [architecture diagrams and deployment profiles](docs/architecture.md) and [VPS operations guide](deploy/vps/README.md). The AWS environment is not kept running; its verified failover evidence remains below.

## What Atlas does

Atlas provides an HTTP API for services, incidents and incident updates. The same application can run with an in-memory store for quick local development or with PostgreSQL for durable shared state.

```text
GitHub repository
       |
       v
  Argo CD  -------- desired state from Git
       |
       v
  Amazon EKS  ------- two to four ARM64 workers during timed sessions
       |
       v
  Atlas API Pods  --- FastAPI / Python 3.13
       |
       +----> Amazon RDS for PostgreSQL 17 (private, TLS)
       |
       +----> AWS Secrets Manager  (RDS credential via EKS Pod Identity)
       |
       +----> kube-prometheus-stack  (optional; verified live 2026-12-24)
```

The VPC foundation and private ECR repository are retained permanently because they are not hourly compute resources. EKS, RDS, NAT gateways, interface endpoints and other paid resources are created only for approved timed sessions and destroyed after verification.

## Implemented capabilities

### Durable state and recovery

- PostgreSQL schema migrations under an advisory lock
- Transactions and row locking for incident lifecycle changes
- TLS-required database connection
- In-memory and PostgreSQL store implementations behind the same API
- Verified Pod replacement, multi-replica shared writes and restore from a manual RDS snapshot into a separate instance
- Readiness reports unavailable when PostgreSQL is unreachable

Evidence: [Durability verification](docs/durability-verification.md) · [PostgreSQL design and local tests](docs/durable-postgresql.md)

### Workload security

- EKS Pod Identity gives the application short-lived AWS credentials
- The application retrieves the RDS credential from Secrets Manager at startup
- IAM policy permits `secretsmanager:GetSecretValue` only on the required RDS secret ARN
- No database password is copied into a static Kubernetes Secret in Pod Identity mode
- Default-deny Kubernetes NetworkPolicies allow only DNS, RDS, Pod Identity Agent and same-namespace traffic
- A private Secrets Manager interface endpoint keeps secret retrieval inside the VPC
- Four Kyverno CEL policies reject unsafe Pods: missing hardening fields, missing resource limits, unapproved images and host access
- The application image is non-root, read-only-root-filesystem and drops Linux capabilities

Evidence: [Security verification](docs/security-verification.md) · [Security design notes](docs/workload-security.md)

### GitOps delivery

- Argo CD watches the public GitHub repository and renders the Helm chart from tracked values
- Restricted AppProject limits the source repository and destination namespace
- Automated prune and self-heal maintain the desired state
- Verified manual drift repair, Git-driven rollout from one to two replicas, and Git revert back to one replica
- No credentials are stored in Git

Evidence: [GitOps verification and cleanup](docs/gitops-verification.md) · [GitOps operating notes](docs/gitops.md)

### Security hardening

Database migrations and role provisioning now run under a separate migration Pod Identity role. The serving Deployment uses only a generated restricted `atlas_runtime` credential, with no startup migrations. Verified live on RDS: TLS, least-privilege table grants, denial of DDL/DELETE/ledger/role administration, denial of the master secret to the runtime Pod, and normal service/incident lifecycle traffic. CI runs application/PostgreSQL tests, Kyverno policies, Helm/Kustomize, Terraform and secret scanning. See [hardening notes](docs/hardening-ci.md) and [live verification](docs/hardening-verification.md).

### Autoscaling and load testing — verified and cleaned up

Chart0.6.0 adds an optional CPU-based HorizontalPodAutoscaler and an in-cluster, standard-library load generator using the approved image. EKS managed metrics-server supplied live CPU metrics. Approved verified run: HPA scaled **1→3→4→1** replicas, Argo stayed Synced/Healthy, and **7,726/7,726 requests succeeded** with zero HTTP/transport errors while CPU reached480%. Latency rose under deliberate saturation: p50 **584.71ms**, p95 **1913.76ms**, p99 **2945.13ms**, max4618.51ms. All paid resources are destroyed and independently verified clean. See [autoscaling verification](docs/autoscaling.md).

### Resilience and authenticated ingress/frontend — verified live

Bounded PostgreSQL pooling,Multi-AZ RDS,zone spread,PodDisruptionBudget and optional HTTPS ALB ingress are implemented. App0.8.0 redesigns the authenticated console using a documented design system: a **light-only** dense Operations App Shell with incident filters/search, table + detail timeline, error-summary dialogs and responsive screenshots under docs/evidence/ui ([UI redesign](docs/ui-design.md)). Live verification passed authenticated HTTPS UI/API through ALB; v0.8.0 then passed real Multi-AZ failover with both original Pods **restartCount0**, `/healthz`200 on every sample, **6,149 successful** requests versus **40 transient failures** during failover, and **1,778 persisted incidents** afterward. All paid resources are destroyed and independently verified clean. See [verified live record](docs/resilience-verified.md), [resilience notes](docs/resilience.md) and [ingress/frontend notes](docs/ingress.md).

### Observability

The application exposes Prometheus-format metrics at `/metrics`. A tuned kube-prometheus-stack deployment was verified live: Prometheus scraped Atlas metrics, Grafana provisioned the seven-panel Atlas API Overview dashboard, and all four alert rules evaluated. The verification environment was destroyed afterward. See [observability design](docs/observability.md) and [live verification](docs/observability-verification.md).

## Technology

| Area | Technology |
|---|---|
| Application | Python 3.13, FastAPI, psycopg 3, boto3 |
| Containers | Multi-stage Docker build, ARM64 and amd64 images, private Amazon ECR |
| Orchestration | Amazon EKS 1.36, managed node group, Helm chart |
| Data | Amazon RDS for PostgreSQL 17.7, Secrets Manager |
| Networking | VPC across three availability zones, public/private subnets, NAT gateway, security groups, Kubernetes NetworkPolicies |
| Security | EKS Pod Identity, least-privilege IAM, Kyverno CEL admission policies |
| Delivery | GitHub, Argo CD, Helm |
| Infrastructure | Terraform 1.17.3, AWS provider 6.x |
| Observability | Application Prometheus metrics; verified kube-prometheus-stack configuration |

## Current environment state

Verified after the latest cleanup on **2026-12-25**:

| Item | State |
|---|---|
| EKS clusters | None |
| RDS instances / snapshots | None |
| Project EC2, EBS, NAT gateways, Elastic IPs | None |
| Secrets Manager interface endpoint | None |
| Project IAM roles and extra security groups | None |
| Terraform managed resources | **19** free baseline resources |
| Retained artifacts | VPC foundation, ECR repository and lifecycle policy, seven small ECR images |
| Images | `v0.3.0-arm64`, `v0.4.0-arm64`, `v0.5.0-arm64`, `v0.6.1-arm64`, `v0.7.0-arm64`, `v0.7.1-arm64`, `v0.8.0-arm64` |

Learner-reported Billing after security-hardening verification and cleanup: **US$137.54 credits remaining**, down **US$2.04** from the previous US$139.58 display. That is a reported balance, not a repository screenshot or itemized attribution. Final Billing after the later approved autoscaling and resilience runs has not yet been supplied; do not assume a balance. The earlier verified Billing display was Free Plan,US$0.00 due,177 days remaining; monthly project summary was shown as “—”. The autoscaling planning estimate was aboutUS$0.24 for48.1 minutes at aboutUS$0.30/hour before small data/tax/rounding.

## Repository layout

```text
app/                         FastAPI service, persistence adapters and tests
charts/atlas-incident-api/   Helm chart, values and schema
infra/terraform/             AWS network, ECR, EKS, RDS and security resources
gitops/argocd/               AppProject, Application and internal Argo CD values
security/kyverno/            CEL admission policies and offline policy tests
observability/               Monitoring values, dashboards, rules and scrape config
docs/                        Design decisions and verification records
```

Terraform state, kubeconfigs, generated tokens and private notes are ignored and never committed. The only persistent AWS artifacts are the low-cost VPC foundation and ECR storage.

## Local verification

Application tests:

```powershell
cd app
python -m unittest discover -s tests
```

Helm chart validation:

```powershell
helm lint charts/atlas-incident-api --strict
helm template atlas charts/atlas-incident-api
```

Offline admission-policy tests use the official Kyverno CLI:

```powershell
kyverno test security/kyverno/tests
```

PostgreSQL integration tests require a disposable local PostgreSQL instance and `psycopg`. They are skipped when no test database is configured.

## Delivery workflow

Changes are developed on feature branches and proposed through pull requests. The `main` branch receives reviewed work only; live AWS sessions require a fresh cost estimate and explicit approval, followed by cleanup and independent inventory verification.

## Known limitations

- New app source includes optional HTTP Basic authentication and a static `/ui` console, verified live behind temporary HTTPS ALB. Credentials are single shared Basic auth,not enterprise SSO/OIDC; the temporary ingress certificate was self-signed and deleted after verification.
- Argo CD, Kyverno, observability and autoscaling controllers are installed only during timed verification sessions; the AWS profile does not run continuously. The separate VPS demo runs persistently.
- Latency histograms and end-to-end tracing are not implemented; current application metrics cover request counts by route/status and incident counts.
- RDS is Single-AZ with one-day backups by default. Multi-AZ failover was verified live on app 0.8.0: both original Pods stayed at restartCount 0, `/healthz` returned 200 throughout, and all 1,778 incidents persisted, with 40 transient request failures. See [verified live record](docs/resilience-verified.md).
- The authenticated HTTPS ALB test passed and its AWS endpoint was destroyed. The separate persistent VPS demo remains public at the URL above; production SSO and a custom domain for the AWS profile are not configured.
- Database access uses a bounded pool per Pod. Event-loop offload prevented liveness restarts during the v0.8.0 failover; sustained mixed-workload pool sizing remains unbenchmarked.
- The values file for a timed deployment contains non-secret identifiers for that session's RDS instance and must be regenerated for a later session.

## Documentation

- [Durability on AWS](docs/durability-verification.md)
- [PostgreSQL design](docs/durable-postgresql.md)
- [Workload security design](docs/workload-security.md)
- [Security verification](docs/security-verification.md)
- [GitOps operating notes](docs/gitops.md)
- [GitOps verification](docs/gitops-verification.md)
- [Observability design](docs/observability.md)
- [Observability live verification](docs/observability-verification.md)
- [Authentic Prometheus and Grafana screenshots](docs/observability-screenshots.md)
- [Security hardening and CI (verified live)](docs/hardening-ci.md)
- [Hardening live verification and cleanup](docs/hardening-verification.md)
- [Autoscaling and load testing — verified live and cleaned up](docs/autoscaling.md)
- [Resilience implementation and verification plan](docs/resilience.md)
- [Operator console redesign](docs/ui-design.md)
- [UI screenshots from local preview](docs/evidence/ui/console-desktop-1440.png)
- [Authenticated HTTPS ingress and operator console](docs/ingress.md)
- [Resilience and ingress live verification — partial, defective restart](docs/resilience-verification.md)
- [Liveness retest attempt v0.7.1 — aborted before validation, cleanup verified](docs/liveness-retest.md)
- [v0.8.0 retest — light UI delivered; failover aborted, cleanup verified](docs/liveness-retest-0.8.0.md)
- [Resilience and0.8.0 live failover — verified pass](docs/resilience-verified.md)
- [Terraform infrastructure](infra/terraform/README.md)
- [Application guide](app/README.md)
- [Helm chart guide](charts/atlas-incident-api/README.md)
