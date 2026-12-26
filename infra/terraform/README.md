# Atlas Terraform infrastructure

This directory is the root Terraform configuration for the Atlas AWS platform. It uses Terraform v1.17.3 and the official HashiCorp AWS provider v6.75.x. It targets Asia Pacific (Sydney), `ap-southeast-2`, and authenticates through the local `atlas-terraform` AWS CLI process profile. No cloud credentials are stored here.

## Implemented scope

The configuration defines the **free network foundation**, a **private Amazon ECR registry**, a **cost-controlled EKS environment**, and an **RDS PostgreSQL stage**. The EKS and RDS code was applied and verified in timed sessions, then destroyed by reviewed targets; the current applied baseline is the free network plus ECR.

### RDS durability — applied, verified, then destroyed

**Final RDS outcome:** after correcting Free Plan RDS backup retention to one day, the remaining RDS instance was created. TLS/schema, lifecycle persistence, Pod replacement durability, two-replica shared writes, and separate-instance snapshot recovery were verified. The temporary restored instance/manual snapshot and then all 19 paid EKS/RDS/supporting resources were destroyed; live AWS checks and Terraform confirmed the 19-resource free VPC/ECR baseline. After cleanup the learner reported Billing still showed US$119.58 credits remaining and US$0.00 amount due on the Free Plan; displayed balance was unchanged, but this does not establish zero itemized usage. See [AWS durability evidence](../../docs/durability-verification.md).

The following design description is retained for future timed use:

rds.tf defines:

- aws_db_subnet_group.atlas using only the three private subnets
- Dedicated aws_security_group.rds with no egress rules and one ingress rule for TCP 5432 from the EKS cluster security group only
- aws_db_parameter_group.atlas on postgres17 with rds.force_ssl=1
- aws_db_instance.atlas: PostgreSQL 17.7, db.t4g.micro by default (variables restrict choices to db.t4g.micro/small/medium), 20 GiB encrypted gp3, private, Single-AZ, one-day automated backup retention (the maximum permitted by this Free Plan account), RDS-managed master password in Secrets Manager, auto minor upgrades off, enhanced monitoring/Performance Insights disabled to avoid extra charges, final snapshots skipped and deletion protection off for this disposable timed stage
- Outputs: identifier, private address, port, database, engine version, security group ID, RDS-managed secret ARN (never the password)

Official Sydney rates fetched on 2026-12-22: db.t4g.micro Single-AZ PostgreSQL **US$0.025/hour**; gp3 **US$0.138/GB-month**. RDS adds about **US$0.0288/hour** with 20 GiB storage to the earlier ~US$0.21/hour full EKS estimate, roughly **US$0.24/hour combined**. A temporary restored DB for the restore exercise adds approximately US$0.029/hour while it exists; snapshot storage and usage data charges need checking in Billing. This is an estimate, not a quote or measured bill.

Pre-run note (superseded by the applied and verified session above): terraform validate passed. Read-only plan on 2026-12-22: **19 to add, 0 to change, 0 to destroy** — the previously reviewed 14 EKS resources plus five RDS resources. AWS state still had only the 19 free/ECR baseline resources at that time. The Free Tier API returned no usable eligibility list; db.t4g.micro is the lowest-cost candidate, but account permission is not proven until creation. Do not apply without explicit timed-session approval.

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

EKS resources:

- `aws_eks_cluster.this`: `atlas-learning`, Kubernetes `1.36`, API and ConfigMap authentication; control-plane ENIs in the three private subnets. The public API endpoint is enabled for operator kubectl access, authenticated by IAM.
- `aws_eks_node_group.general`: `general-arm64`, `AL2023_ARM_64_STANDARD`, On-Demand **`t4g.small`**, minimum/desired/maximum `2/2/2`, 20 GiB gp3 disk, private subnets only. `t4g.medium` was rejected by the account's Free Plan and was replaced after explicit approval; it never launched an EC2 instance.
- `aws_eks_access_entry.admin` and `aws_eks_access_policy_association.admin`: grant the operator role `managed/AccountFullAccessRole` the AWS-managed `AmazonEKSClusterAdminPolicy` for this cluster only. The `/managed/` IAM path is required; omitting it produces an invalid principal error.
- IAM roles: EKS cluster role with `AmazonEKSClusterPolicy` and `AmazonEKSVPCResourceController`; node role with `AmazonEKSWorkerNodePolicy`, `AmazonEKS_CNI_Policy`, and `AmazonEC2ContainerRegistryReadOnly`.
- One Elastic IP and one NAT gateway in public subnet `ap-southeast-2a`; one private default route sends outbound traffic from all three private subnets through that NAT.
- Outputs include the EKS cluster name/endpoint/version/security group, node group and node-role ARN, and NAT gateway ID/public IP.

EKS control plane, workers, NAT gateway, and public IPv4 are paid while running. At the verified snapshot the planning estimate was about US$0.21/hour before small data-processing charges and tax, using the official Sydney t4g.small rate of US$0.0212/instance-hour plus EKS, NAT, public IPv4, and EBS. One NAT is cheaper but is a single-zone dependency, not production high availability. There is no load balancer in this configuration; the RDS instance is defined in rds.tf and was destroyed after verification.

**Verified network state — 2026-12-17:** Terraform applied 17 network resource instances, and a follow-up plan reported no changes. Read-only AWS checks confirmed the six subnets, attached gateway, and routes. Account-region inventories showed zero NAT gateways, Elastic IPs, network interfaces, EC2 instances, EKS clusters, RDS instances, and load balancers. AWS Billing showed US$0.00 due and US$100.00 credits remaining before ECR.

**Verified ECR state — 2026-12-21:** Terraform applied two additional resources (`aws_ecr_repository.api` and `aws_ecr_lifecycle_policy.api`), bringing the total managed count to 19. A follow-up plan found no changes. AWS confirmed repository name `atlas-api`, immutable tags, scan-on-push enabled, AES-256 encryption, and the lifecycle policy. The locally verified ARM64 image was pushed as tag `v0.3.0-arm64`; ECR reported manifest-list digest `sha256:b84bff171f4baf819d8c118e5b1a1259e2352445571907561c9320e396f5d371` and size 48,448,540 bytes (46.2 MiB). Manifest inspection confirmed a linux/arm64 image. AWS also stores attestation metadata; the registry lists a 1,735-byte attestation record and the per-platform manifest. At list price the tagged image is about US$0.0045/month before any other storage. The basic scan report was not yet available at verification time; do not claim it passed. A fresh Billing screenshot after the push was still US$100 credits before EKS.

**Verified EKS state — 2026-12-22:** After a Free Plan rejection of t4g.medium, the approved replacement created the eligible node group and Terraform reported 1 added, 0 changed, 1 destroyed. The two t4g.small ARM64 workers were running in private subnets in ap-southeast-2b and ap-southeast-2c; node group ACTIVE with no health issues. Terraform subsequently added the operator access entry and policy association (2 added). The follow-up check before that access addition found no infrastructure drift. Full live deployment and smoke evidence is in [the EKS verification record](../../docs/eks-verification.md). This was a timed session. On 2026-12-22 the targeted cleanup removed the 14 EKS/NAT/IAM/access resources; independent live AWS checks confirmed no EKS clusters, worker EC2 instances, EBS volumes, NAT gateways, allocated EIPs, project IAM roles/instance profiles, or EKS CloudFormation stacks remained. Only the local VPC route remained in the private route table. The VPC and ECR image were retained. See the EKS verification record for the full cleanup inventory. Post-cleanup Billing screenshot showed Free Plan, US$0.00 due, and US$119.58 credits remaining with 178 days remaining; the earlier pre-EKS baseline was US$100, so the changed credit summary cannot alone establish exact session consumption.

## Usage

From this directory, with Terraform 1.17+ installed:

```powershell
terraform fmt
terraform init
terraform validate
terraform plan
```

Review the plan before applying. A blanket `terraform destroy` would remove the paid EKS environment **and also** the free VPC foundation and ECR repository. It will not silently delete a non-empty ECR repository because `force_delete = false`. For session cleanup, target only paid/runtime resources after reviewing a destroy plan; retain the free network and ECR if continuing the project. Actual cleanup commands and verified results belong in the EKS verification record. Terraform state is local and ignored; after verified cleanup it tracks the 19 retained resources (plus the read-only caller-identity data lookup). Preserve it for future sessions. Recreating the EKS stage from this configuration will incur charges and requires a fresh estimate and planned timed session.

## State and security

Terraform tracks the provisioned network in local state, which is intentionally ignored by Git along with downloaded providers and plan files. The provider lock file and all configuration are version-controlled; state and credentials must never be committed. For every paid component, estimate cost and operating time first and verify cleanup after use.
