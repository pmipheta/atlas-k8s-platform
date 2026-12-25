# ADR 0001 — Cost-constrained single-region architecture in Sydney

**Status:** Accepted on 2026-12-17

**Project:** Atlas Kubernetes Platform

## Context

- Atlas is a personal cloud engineering project built to develop and demonstrate practical platform engineering skills.
- AWS assigned the account to Asia Pacific (Sydney), `ap-southeast-2`. This account type supports a single home region, so multi-region designs are out of scope.
- The account uses a Free Plan with **US$100 in credits**. Credits are consumed by eligible usage; the available plan period is not a spending allowance.
- A production-grade multi-AZ design with a NAT gateway in every zone would be expensive for this budget. EKS, NAT gateways, and worker nodes bill while running even when the application is idle.
- The free network foundation is provisioned today: one VPC, three public subnets, three private subnets, an internet gateway, custom route tables, and associations. No billable workload exists yet.

## Decision

Build in small stages inside one VPC in Sydney:

1. Start with free foundation resources: VPC, subnets, internet gateway, route tables, security groups, IAM, and ECR. The current VPC foundation is implemented with Terraform and verified.
2. When compute is needed, create standard EKS, one NAT gateway, and a small Graviton managed node group for short, timed operating sessions.
3. Estimate cost and intended session duration before applying. Destroy hourly resources after each paid session and verify cleanup in AWS Billing and resource inventories.
4. Use a single NAT gateway for the learning environment, document the trade-off, and do not describe the network as fully highly available production networking.
5. Delay an Application Load Balancer and managed RDS until earlier stages work and their cost is justified by the project goals.
6. Cap planned infrastructure usage at US$60 of the US$100 credits and keep US$40 untouched as contingency. Stop paid work below US$40 remaining unless the budget is explicitly re-approved.
7. Keep credentials out of version control. Use temporary browser-login credentials through AWS CLI process profiles; never commit Terraform state or keys.

## Reasons

- Preserves credits for repeated practice and final evidence rather than burning them on idle time.
- Exercises the same Terraform, Kubernetes, GitOps, security, and observability concepts at smaller scale.
- Keeps the portfolio story honest: a personal platform with explicitly documented cost and availability trade-offs.

## Consequences

### Positive

- Credits can cover multiple short sessions if estimates and cleanup are accurate.
- Free foundation and local application work can proceed without AWS spend.
- Clear stop rules reduce the chance of an accidental bill or exhausted credits.

### Negative and limitations

- A single NAT gateway is a shared egress dependency in its availability zone.
- Small Graviton workers may need resizing for the full observability stack.
- The platform is not continuously available for public users during initial development.
- Multi-AZ RDS, three NAT gateways, and other production-grade redundancy are outside the initial budget.

## Review triggers

Revisit this decision if actual AWS prices differ materially, the budget is changed, a required component cannot fit the cap, or the project moves from portfolio use to real users.

## Official rate evidence — 2026-12-17

From the AWS public Price List for `ap-southeast-2`: EKS standard cluster $0.1000/hr; NAT gateway $0.0590/hr plus $0.0590/GB processed; public IPv4 $0.0050/hr; EC2 On-Demand Linux shared t4g.medium $0.0424/hr and t4g.large $0.0848/hr; EBS gp3 $0.096/GB-month; ALB $0.0252/hr plus $0.008/LCU-hour; RDS PostgreSQL db.t4g.micro $0.025/hr Single-AZ or $0.051/hr Multi-AZ plus gp3 storage. Public IPv4 is budgeted as a small allowance for the NAT gateway address. These are planning estimates, not a quote; taxes, data transfer, backups, and other usage are additional.
