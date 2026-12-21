# Atlas Terraform infrastructure

This directory is the root Terraform configuration for the Atlas AWS platform. It uses Terraform v1.17.3 and the official HashiCorp AWS provider v6.75.x. It targets Asia Pacific (Sydney), `ap-southeast-2`, and authenticates through the local `atlas-terraform` AWS CLI process profile. No cloud credentials are stored here.

## Implemented scope

The current configuration contains the **free network foundation** plus a **private Amazon ECR registry**:

- One VPC, `10.42.0.0/16`, with DNS support and DNS hostnames enabled
- Three public subnets, one in each Sydney availability zone
- Three private subnets with larger address ranges for future Kubernetes pods and nodes
- One internet gateway
- Two custom route tables and six associations
- One public default route to the internet gateway
- Consistent project, environment, and Terraform management tags

It also contains:

- Private ECR repository `atlas-api`, encrypted with AES-256 and with immutable image tags
- Scan on push enabled
- Lifecycle policy: untagged images expire after seven days; keep at most ten tagged images starting with `v`
- Outputs for the ECR repository name, URL, and ARN

It intentionally contains **no NAT gateway, Elastic IP, EC2 instance, EKS cluster, load balancer, or database**, so no hourly compute or NAT charges are running. ECR image storage is the only current usage-based charge at US$0.10 per GB-month.

**Verified network state — 2026-12-17:** Terraform applied 17 network resource instances, and a follow-up plan reported no changes. Read-only AWS checks confirmed the six subnets, attached gateway, and routes. Account-region inventories showed zero NAT gateways, Elastic IPs, network interfaces, EC2 instances, EKS clusters, RDS instances, and load balancers. AWS Billing showed US$0.00 due and US$100.00 credits remaining before ECR.

**Verified ECR state — 2026-12-21:** Terraform applied two additional resources (`aws_ecr_repository.api` and `aws_ecr_lifecycle_policy.api`), bringing the total managed count to 19. A follow-up plan found no changes. AWS confirmed repository name `atlas-api`, immutable tags, scan-on-push enabled, AES-256 encryption, and the lifecycle policy. The locally verified ARM64 image was pushed as tag `v0.3.0-arm64`; ECR reported manifest-list digest `sha256:b84bff171f4baf819d8c118e5b1a1259e2352445571907561c9320e396f5d371` and size 48,448,540 bytes (46.2 MiB). Manifest inspection confirmed a linux/arm64 image. AWS also stores attestation metadata; the registry lists a 1,735-byte attestation record and the per-platform manifest. At list price the tagged image is about US$0.0045/month before any other storage. The basic scan report was not yet available at verification time; do not claim it passed. A fresh Billing screenshot after the push is still recommended.

## Usage

From this directory, with Terraform 1.17+ installed:

```powershell
terraform fmt
terraform init
terraform validate
terraform plan
```

Review the plan before applying. The network foundation has no hourly resource charge and may be kept for later project stages. Do not run a blanket `terraform destroy` while ECR contains images: the repository has `force_delete = false`, so image removal must be handled deliberately first. For final cleanup, remove images from the repository through reviewed commands, then destroy the lifecycle policy and repository before the network if no longer wanted. Terraform state now tracks all 19 resources and must be preserved until cleanup is complete; it remains local and ignored.

## State and security

Terraform tracks the provisioned network in local state, which is intentionally ignored by Git along with downloaded providers and plan files. The provider lock file and all configuration are version-controlled; state and credentials must never be committed. For any future paid component, estimate cost and operating time first and verify cleanup after use.
