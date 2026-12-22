# Atlas Kubernetes Platform

Atlas is a personal cloud engineering project: a small, cost-controlled Kubernetes platform on AWS, built with infrastructure as code, GitOps, security controls, observability, and tested recovery practices. It is a portfolio and learning environment with explicitly documented trade-offs, not a commercial production service.

## Current status

**Stage: Phase 2 workload security controls were completed and verified live on AWS (Pod Identity authorized/unauthorized secret access, enforced NetworkPolicies, live Kyverno rejection) and all paid resources were destroyed and verified gone. Terraform is back at 19 managed baseline resources. Post-Phase-2 Billing display: Free Plan, US$0.00 due, **US$139.58 credits remaining**, 177 days remaining (prior display US$119.58; increase indicates credit change, not itemized usage); database runtime-role separation remains a documented limitation. See [Phase 2 AWS verification](docs/phase2-aws-verification.md). **Phase 3 GitOps verified live and cleaned up:** Argo CD deployed the hardened v0.5.0 workload Synced/Healthy, automatically repaired manual replica drift, rolled out a Git values change to two Ready Pods and rolled back via Git revert to one. All paid resources were destroyed and live inventory confirms only the 19-resource baseline plus three ECR images remain. See [Phase 3 AWS verification and cleanup](docs/phase3-aws-verification.md). Post-Phase-3 Billing screenshot recorded: Free Plan, US$0.00 due, US$139.58 credits remaining, 177 days remaining; project month-to-date displayed as “—”.** Source 0.5.0 and chart 0.3.0 add optional Secrets Manager credential resolution for Pod Identity, a dedicated ServiceAccount, least-egress NetworkPolicies and unapplied Terraform for Pod Identity/CNI enforcement. Four current-format Kyverno CEL admission policies are written under security/kyverno and passed 28/28 offline policy expectations with official Kyverno CLI v1.20.0; live controller installation/admission tests remain pending. Database least-privilege runtime roles are not yet implemented. See [Phase 2 workload security — in progress](docs/phase2-workload-security.md).

**Version 1 and Phase 1 AWS durability milestones delivered, verified and cleaned up.** Phase 1 app 0.4.0 ran on real EKS against private TLS-required RDS PostgreSQL 17.7. Verified: persisted incident lifecycle, identical API state after Pod replacement, two replicas on different nodes sharing new writes, and restoration from an RDS manual snapshot to a separate instance with preserved rows and successful isolated writes. See the [Phase 1 AWS verification record](docs/phase1-aws-verification.md). Paid EKS/RDS/NAT/workers were destroyed after verification; Terraform is back to the 19-resource free VPC/ECR baseline. After cleanup, the learner reported Billing still displayed **US$119.58 credits remaining** on the Free Plan with **US$0.00 amount due**, unchanged from before this paid session. This is the observed displayed balance, not proof of zero resource usage; itemized cost attribution can lag. See [durable PostgreSQL evidence](docs/durable-postgresql.md). Atlas Incident API v0.3.0 was deployed and functionally verified on real Amazon EKS 1.36 in Sydney using two private Graviton workers and the ARM64 image from private ECR. See the [verified EKS deployment record](docs/eks-verification.md). After evidence collection, the paid EKS environment was destroyed through reviewed Terraform targets and cleanup was independently verified in AWS on 2026-12-22. Only the free VPC foundation and small ECR registry/image remain. GitOps, monitoring stack, autoscaling, RDS-backed production storage, ingress, and other roadmap items are not yet deployed on AWS.**

| Area | State |
|---|---|
| AWS region | Asia Pacific (Sydney), `ap-southeast-2` |
| Network | One VPC with three public and three private subnets across three availability zones |
| Terraform | 33 managed resources existed during the verified session. The reviewed cleanup removed 14 paid/runtime and supporting IAM/access resources; **19 managed resources remain**: the 17-resource free network foundation plus ECR repository and lifecycle policy. The configuration defines the EKS/RDS session applied and verified in Phase 1, then destroyed by reviewed targets. **Current state: 19 resources**, the 17 free network resources plus ECR repository/lifecycle policy. No EKS cluster, workers, NAT/EIP, RDS instance or snapshot remains. Code retained for future timed sessions. |
| Billable infrastructure | **No EKS cluster, workers, NAT gateway, Elastic IP, EBS volume, load balancer, RDS database, or RDS snapshot is running or retained after Phase 1 cleanup.** Cleanup was verified directly in AWS at 22:55 +07 on 2026-12-22. The only ongoing billable resource is small ECR storage for both ARM64 images. After cleanup, the learner reported Billing still showed **US$119.58 credits remaining** and US$0.00 due on the Free Plan. This is the displayed credit balance, not proof of zero resource usage or final itemized cost. The 46.2 MiB ARM64 image remains in private ECR at list-price storage of about US$0.0045/month. During the earlier temporary session the full EKS environment was estimated at about US$0.21/hour before small usage charges and tax. The unapplied Phase 1 RDS plan adds official Sydney rates of **US$0.025/hour** for Single-AZ `db.t4g.micro` and **US$0.138/GB-month** for 20 GiB gp3 (about **US$0.0288/hour** combined), bringing the combined planning estimate to about **US$0.24/hour** before small usage/tax. Account creation eligibility for the RDS class must be confirmed during the approved session. Post-cleanup Billing screenshot (2026-12-22): Free Plan, **US$0.00 amount due**, **US$119.58 credits remaining**, 178 days remaining. Earlier pre-EKS baseline was US$100; the balance increased, so a credit grant/change is indicated and actual consumption cannot be inferred from the summaries alone. |
| Application workload | Atlas Incident API v0.4.0 adds transactional PostgreSQL backend and migrations, verified with 28 local tests plus live AWS verification: EKS image v0.4.0-arm64 pulled from ECR, Pod Ready/zero restarts, TLS database connection, schema migration, persisted incident lifecycle, replacement Pod identical JSON, two replicas sharing writes, and separate-instance snapshot restore. Helm chart 0.2.0 consumes an existing database Secret. The temporary AWS environment is retired. Legacy v0.3 details: services, incident lifecycle, filters, health/readiness, structured logs, metrics, graceful draining. Local tests passed. Linux amd64/ARM64 images built and smoke-tested; v0.3.0-arm64 remains in ECR. Legacy v0.3 in Python with FastAPI: services, incident lifecycle, filters, health/readiness, structured logs, metrics, graceful draining. Local tests passed. Linux amd64 and ARM64 images built as non-root UID 10001; both passed full HTTP container smoke checks (ARM64 under emulation on amd64). The ARM64 image is published in private ECR repository atlas-api as v0.3.0-arm64 (digest sha256:b84bff17…, 46.2 MiB, linux/arm64) and was pulled by an EKS worker in 2.537 seconds. It passed a live EKS HTTP lifecycle and metrics check. The amd64 image remains local only. |
| Deployment packaging | Helm chart charts/atlas-incident-api defines Deployment, ClusterIP Service, probes, resource limits, and non-root hardening. Verified on local Docker Desktop Kubernetes v1.36.1 and then on real EKS 1.36. On EKS, Helm release atlas in namespace atlas reached STATUS deployed, revision 1; Deployment 1/1 available; Pod Running/Ready with zero restarts, private Pod IP, non-root UID10001/read-only rootfs/capabilities dropped, Service endpoints populated, structured logs observed, and image pulled from ECR. Full HTTP lifecycle, filters, terminal 409 rejection, and metrics verified through a temporary port-forward. |
| Kubernetes platform | Phase 1: EKS atlas-learning 1.36 with two t4g.small ARM64 workers Ready; app release atlas revision 1 then scaled to 2 replicas across different workers, both Ready zero restarts and registered endpoints. RDS db.t4g.micro PostgreSQL 17.7 ran privately with TLS enforced; manual snapshot restored to a separate instance that passed data/read-write verification. All paid resources and snapshots were then deleted and live cleanup verified. Argo CD, HPA, cluster autoscaling, ingress, and monitoring stack remain unimplemented. |

The provisioned foundation is defined in [infra/terraform](infra/terraform/README.md). It includes one VPC, an internet gateway, two custom route tables, six route-table associations, and one public internet route. The AWS account's Billing page confirmed **US$0.00 due and US$100.00 credits remaining** after provisioning. These base network resources have no hourly charge.

The Terraform configuration now also creates private ECR repository **atlas-api** with immutable tags, AES-256 encryption, scan-on-push enabled, and lifecycle rules to expire untagged images after seven days and retain at most ten tagged images. Terraform verified no drift after creation. On 2026-12-21 Docker logged in with temporary AWS credentials and pushed the verified linux/arm64 image as **v0.3.0-arm64**. ECR reported manifest-list digest **sha256:b84bff171f4baf819d8c118e5b1a1259e2352445571907561c9320e396f5d371**, size **48,448,540 bytes (46.2 MiB)**, pushed at 22:26 +07. Manifest inspection confirmed a linux/arm64 image plus BuildKit attestation metadata. At list price, 46.2 MiB of storage is about US$0.0045 per month; the later Billing screenshot after cleanup is recorded above. The ECR basic scan report was not yet available when checked, so it is not claimed as passed.

The application workload, [Atlas Incident API](app/README.md), is implemented and tested locally as the second milestone. Operators can register services, open incidents with sev1-sev4 severity, append timestamped status updates, and inspect current and resolved incidents. On 2026-12-17 the Python image was built locally as **atlas-api:v0.3.0-local** for linux/amd64 and verified in a running Docker container: health, readiness, service registration, incident creation, lifecycle transitions, conflict rejection, filters, and metrics all passed. Docker inspect reported user=10001 and status=running; the container was stopped and its port closed. The ARM64 image **atlas-api:v0.3.0-local-arm64** was then cross-built with Buildx in 53.9 seconds, inspected as arch=arm64, os=linux, user=10001, and also passed the full HTTP lifecycle smoke test under emulation on the amd64 host. Its container was stopped and port 18082 closed. Execution under emulation is functional evidence, not native Graviton performance evidence. On 2026-12-21 the ARM64 image was pushed to private Amazon ECR and verified there by digest, size, and platform. On 2026-12-22 Terraform provisioned EKS and two private t4g.small Graviton workers, then Helm deployed the same chart with release name atlas in namespace atlas from the ECR image. Through an EKS port-forward a payments service was registered, incident inc_6defb369d5d0b764 opened, advanced through identified, monitoring (submitted twice, both accepted as same-status notes), and resolved; a post-resolution update returned 409. Resolved filter returned count 1 with five timeline entries; open filter returned count 0. Metrics showed build version 0.3.0, opened_total 1, updates_total 4, open gauge 0. Full evidence and trade-offs are in [the verified EKS record](docs/eks-verification.md). The API uses in-memory storage, so test data was lost when the temporary EKS environment was destroyed and would not be shared across replicas. The verified paid workload was retired after evidence collection; the ECR image remains available for a future timed stage.

## Current network architecture

```text
AWS Region: ap-southeast-2 (Sydney)
VPC: 10.42.0.0/16
|
+-- Public tier (auto-assign public IPv4 disabled)
|   +-- ap-southeast-2a: 10.42.0.0/24
|   +-- ap-southeast-2b: 10.42.1.0/24
|   +-- ap-southeast-2c: 10.42.2.0/24
|   +-- Route table: local VPC route + 0.0.0.0/0 -> internet gateway
|
+-- Private tier
|   +-- ap-southeast-2a: 10.42.16.0/20
|   +-- ap-southeast-2b: 10.42.32.0/20
|   +-- ap-southeast-2c: 10.42.48.0/20
|   +-- Route table: local VPC route only (no outbound internet path yet)
|
+-- DNS support and DNS hostnames enabled
```

Public subnets are intended for future load balancing and a single cost-controlled NAT gateway. Private subnets are reserved for future Kubernetes workers and pods. Private subnets currently have no internet route; outbound access will be added only when needed and its hourly and per-GB cost will be estimated first.

## Design goals and cost guardrails

- **Single region, multiple zones:** resources stay in Sydney because this account type is single-region. Application resilience will be tested inside the region across zones.
- **Cost-aware by design:** EKS, NAT gateways, and workers bill while idle. Infrastructure is added in small stages, paid environments run only for planned sessions, and cleanup is verified in AWS.
- **Credit protection:** planned infrastructure spend is capped at US$60 of the US$100 credits, keeping US$40 as an untouched reserve. Paid work stops if remaining credits fall below US$40 unless the budget is deliberately revised.
- **Honest engineering record:** availability is not claimed until measured. The initial design uses a single NAT gateway as a documented trade-off, so it is not described as fully highly available production networking.
- **No secrets in Git:** Terraform state, plan files, credentials, private keys, and kubeconfig are excluded. Authentication uses short-lived browser credentials through a local AWS CLI profile.

See [ADR 0001](docs/decisions/0001-cost-constrained-learning-architecture.md) for the accepted architecture and budget decision.

## Roadmap

Items below are planned, not yet built.

- Add durable shared storage and a consistency model before relying on multiple replicas
- Automate image build/publish and deliver Helm releases through Argo CD using GitOps on EKS
- Add autoscaling where measurements justify it
- Apply least-privilege workload permissions, private networking controls, secret management, and admission policies
- Add metrics, logs, traces, dashboards, alerts, and service-level objectives
- Practise backup and restore, controlled failure testing, and record measured results
- Publish architecture diagrams, operational runbooks, and evidence from completed exercises

## Repository layout

```text
.
|-- README.md
|-- app/                         # Atlas Incident API: Python source, tests, Dockerfile, usage documentation
|   |-- atlas_incident/
|   |   |-- __init__.py
|   |   |-- __main__.py
|   |   |-- api.py
|   |   |-- domain.py
|   |   |-- metrics.py
|   |   `-- store.py
|   |-- tests/
|   |-- Dockerfile
|   |-- requirements.txt
|   |-- requirements-dev.txt
|   `-- README.md
|-- charts/
|   `-- atlas-incident-api/
|       |-- Chart.yaml
|       |-- values.yaml
|       |-- values.schema.json
|       |-- templates/
|       `-- README.md
|-- docs/
|   |-- decisions/
|   |   `-- 0001-cost-constrained-learning-architecture.md
|   |-- durable-postgresql.md
|   |-- eks-verification.md
|   `-- phase1-aws-verification.md
|-- infra/
|   `-- terraform/
|       |-- versions.tf
|       |-- providers.tf
|       |-- variables.tf
|       |-- locals.tf
|       |-- network.tf
|       |-- ecr.tf
|       |-- eks.tf
|       |-- access.tf
|       |-- outputs.tf
|       |-- .terraform.lock.hcl
|       `-- README.md
```

The Terraform configuration implements the network foundation, private ECR registry, EKS and managed Graviton worker group, required IAM, operator access, and single-NAT egress. Application source and container definitions are under `app/`; the Helm chart is under `charts/`. GitOps delivery, autoscaling, ingress, and a cluster monitoring stack remain upcoming work.

## Working with the Terraform code

Requirements: Terraform 1.17 or newer and an authenticated AWS provider profile. The configuration pins the official HashiCorp AWS provider and targets Sydney.

```powershell
cd infra/terraform
terraform fmt
terraform init
terraform validate
terraform plan
```

Review every plan before applying. State is local to the operator in this stage and is ignored by Git. Never commit state, credentials, or plan files. See the [infrastructure README](infra/terraform/README.md) for details.

## Project principles

This is an independent portfolio project. No customer data is processed, and no production service-level claims are made. Every number added to the README or resume later must come from a recorded measurement or an official source.
