# Atlas Terraform infrastructure

This directory is the root Terraform configuration for the Atlas AWS platform. It uses Terraform v1.17.3 and the official HashiCorp AWS provider v6.75.x. It targets Asia Pacific (Sydney), `ap-southeast-2`, and authenticates through the local `atlas-terraform` AWS CLI process profile. No cloud credentials are stored here.

## Implemented scope

The current configuration is the **free network foundation only**:

- One VPC, `10.42.0.0/16`, with DNS support and DNS hostnames enabled
- Three public subnets, one in each Sydney availability zone
- Three private subnets with larger address ranges for future Kubernetes pods and nodes
- One internet gateway
- Two custom route tables and six associations
- One public default route to the internet gateway
- Consistent project, environment, and Terraform management tags

It intentionally contains **no NAT gateway, Elastic IP, EC2 instance, EKS cluster, load balancer, or database**, so these base objects incur no hourly AWS charge as configured.

**Verified state — 2026-12-17:** Terraform applied 17 resource instances, and a follow-up plan reported no changes. Read-only AWS checks confirmed the six subnets, attached gateway, and routes. Account-region inventories showed zero NAT gateways, Elastic IPs, network interfaces, EC2 instances, EKS clusters, RDS instances, and load balancers. AWS Billing showed US$0.00 due and US$100.00 credits remaining.

## Usage

From this directory, with Terraform 1.17+ installed:

```powershell
terraform fmt
terraform init
terraform validate
terraform plan
```

Review the plan before applying. To remove only this network foundation later, use `terraform destroy`. It has no hourly resource charge, so it may be kept for later project stages.

## State and security

Terraform tracks the provisioned network in local state, which is intentionally ignored by Git along with downloaded providers and plan files. The provider lock file and all configuration are version-controlled; state and credentials must never be committed. For any future paid component, estimate cost and operating time first and verify cleanup after use.
