# Atlas Kubernetes Platform

Atlas is a personal cloud engineering project: a small, cost-controlled Kubernetes platform on AWS, built with infrastructure as code, GitOps, security controls, observability, and tested recovery practices. It is a portfolio and learning environment with explicitly documented trade-offs, not a commercial production service.

## Current status

**Stage: multi-AZ AWS network foundation provisioned; private Amazon ECR repository created and ARM64 Incident API image published. Application verified in local amd64 and ARM64 containers and on Docker Desktop Kubernetes. No hourly NAT, EKS, worker, load-balancer, or database resources are running yet.**

| Area | State |
|---|---|
| AWS region | Asia Pacific (Sydney), `ap-southeast-2` |
| Network | One VPC with three public and three private subnets across three availability zones |
| Terraform | 19 resource instances applied: 17 network foundation resources plus the ECR repository and its lifecycle policy; follow-up plan reports no changes |
| Billable infrastructure | Only ECR image storage at US$0.10/GB-month: one tagged ARM64 image of 46.2 MiB (about US$0.0045/month at list price). No NAT gateway, Elastic IP, EC2, EKS, RDS, or load balancer exists; EKS/NAT cleanup rules begin when those are added. |
| Application workload | Atlas Incident API v0.3 in Python with FastAPI: services, incident lifecycle, filters, health/readiness, structured logs, metrics, graceful draining. Local tests passed. Linux amd64 and ARM64 images built as non-root UID 10001; both passed full HTTP container smoke checks (ARM64 under emulation on amd64). The ARM64 image is published in private ECR repository atlas-api as v0.3.0-arm64 (digest sha256:b84bff17…, 46.2 MiB, linux/arm64). The amd64 image remains local only. |
| Deployment packaging | Helm chart charts/atlas-incident-api defines Deployment, ClusterIP Service, probes, resource limits, and non-root hardening. Verified live on local Docker Desktop Kubernetes v1.36.1: Helm status deployed, Pod 1/1 Running Ready with zero restarts, non-root/read-only RuntimeDefault security settings enforced, Service endpoints populated, structured probe and API logs observed, and full HTTP incident lifecycle passed through a port-forward. Still local only; EKS deployment is upcoming. |
| Kubernetes platform | Planned; not yet implemented |

The provisioned foundation is defined in [infra/terraform](infra/terraform/README.md). It includes one VPC, an internet gateway, two custom route tables, six route-table associations, and one public internet route. The AWS account's Billing page confirmed **US$0.00 due and US$100.00 credits remaining** after provisioning. These base network resources have no hourly charge.

The Terraform configuration now also creates private ECR repository **atlas-api** with immutable tags, AES-256 encryption, scan-on-push enabled, and lifecycle rules to expire untagged images after seven days and retain at most ten tagged images. Terraform verified no drift after creation. On 2026-12-21 Docker logged in with temporary AWS credentials and pushed the verified linux/arm64 image as **v0.3.0-arm64**. ECR reported manifest-list digest **sha256:b84bff171f4baf819d8c118e5b1a1259e2352445571907561c9320e396f5d371**, size **48,448,540 bytes (46.2 MiB)**, pushed at 22:26 +07. Manifest inspection confirmed a linux/arm64 image plus BuildKit attestation metadata. At list price, 46.2 MiB of storage is about US$0.0045 per month; a fresh Billing screenshot after the push is still pending. The ECR basic scan report was not yet available when checked, so it is not claimed as passed.

The application workload, [Atlas Incident API](app/README.md), is implemented and tested locally as the second milestone. Operators can register services, open incidents with sev1-sev4 severity, append timestamped status updates, and inspect current and resolved incidents. On 2026-12-17 the Python image was built locally as **atlas-api:v0.3.0-local** for linux/amd64 and verified in a running Docker container: health, readiness, service registration, incident creation, lifecycle transitions, conflict rejection, filters, and metrics all passed. Docker inspect reported user=10001 and status=running; the container was stopped and its port closed. The ARM64 image **atlas-api:v0.3.0-local-arm64** was then cross-built with Buildx in 53.9 seconds, inspected as arch=arm64, os=linux, user=10001, and also passed the full HTTP lifecycle smoke test under emulation on the amd64 host. Its container was stopped and port 18082 closed. Execution under emulation is functional evidence, not native Graviton performance evidence. On 2026-12-21 the ARM64 image was pushed to private Amazon ECR and verified there by digest, size, and platform. It is not yet deployed to AWS compute: the EKS cluster, Terraform worker/IAM/NAT resources, and GitOps delivery are upcoming work. The API currently uses in-memory storage, so data is lost on restart and is not shared across replicas.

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

- Deploy Atlas Incident API to EKS with durable shared storage before relying on multiple replicas for consistent data
- Provision a cost-controlled Amazon EKS cluster and managed node group with Terraform
- Deliver Helm releases through Argo CD using GitOps on EKS (chart already verified on local Kubernetes)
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
|   `-- decisions/
|       `-- 0001-cost-constrained-learning-architecture.md
|-- infra/
|   `-- terraform/
|       |-- versions.tf
|       |-- providers.tf
|       |-- variables.tf
|       |-- locals.tf
|       |-- network.tf
|       |-- ecr.tf
|       |-- outputs.tf
|       |-- .terraform.lock.hcl
|       `-- README.md
```

The Terraform configuration currently implements the network foundation and private ECR registry. Application source and container definitions are under `app/`; the Helm chart is under `charts/`. EKS compute, delivery manifests, and cloud deployment stages remain upcoming work.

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
