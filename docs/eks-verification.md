# Verified EKS deployment — 2026-12-22

This record covers the first real Amazon EKS deployment of Atlas Incident API. It is functional evidence from a short, cost-controlled session, not a production availability or performance claim.

## Infrastructure

- AWS account: Atlas Free Plan, region `ap-southeast-2` (Sydney), account credits last reported by Billing: US$100 before the EKS stage.
- EKS cluster: `atlas-learning`, Kubernetes `1.36`, observed server version `v1.36.7-eks-609cc31`.
- Authentication mode: `API_AND_CONFIG_MAP`. An explicit EKS access entry grants the operator role `AccountFullAccessRole` (under IAM path `/managed/`) the AWS-managed `AmazonEKSClusterAdminPolicy` with cluster scope. Worker and service roles have separate access.
- Managed node group: `general-arm64`, `ACTIVE`, no health issues, desired/min/max `2/2/2`, On-Demand `t4g.small` instances, `AL2023_ARM_64_STANDARD` AMI, 20 GiB gp3 root disk per worker.
- Two private-subnet ARM64 workers were running. One was in `ap-southeast-2b` with private IP `10.42.47.131`; the other was in `ap-southeast-2c` with private IP `10.42.63.0`. Neither had a public IP.
- Network: the existing multi-AZ VPC, three public and three private subnets. One NAT gateway and one Elastic IP in public subnet `ap-southeast-2a` provide outbound egress for all private subnets through one private route table.
- IAM: separate EKS cluster and EC2 node roles. The node role has `AmazonEKSWorkerNodePolicy`, `AmazonEKS_CNI_Policy`, and `AmazonEC2ContainerRegistryReadOnly`.
- Terraform manages the cluster, node group, IAM roles/policies, access entry/policy association, Elastic IP, NAT gateway, and private default route. Local state tracks these resources and is ignored by Git.

### Regional account constraint discovered during apply

The first node group attempted `t4g.medium`. The AWS Auto Scaling group could not launch it:

```text
InvalidParameterCombination: The specified instance type is not eligible for Free Tier.
```

This account remains on the Free Plan, so credits do not make every charged type eligible. A read-only `aws ec2 describe-instance-types` check with `free-tier-eligible=true` showed allowed ARM64 choices including `t4g.micro`, `t4g.small`, `t9g.micro`, and `t9g.small`. The first attempt never launched an EC2 worker. After it reached `CREATE_FAILED`, an explicitly approved, reviewed Terraform replacement changed only the managed node group from `t4g.medium` to `t4g.small`. Apply completed with 1 added, 0 changed, 1 destroyed. The two t4g.small workers then became running and Ready.

AWS Pricing API reported On-Demand Linux `t4g.small` in Sydney at US$0.0212 per instance-hour. With the EKS control plane, two workers, one NAT gateway, public IPv4, and gp3 volumes, the planning estimate is about **US$0.21 per hour** while the complete environment is running. This is an estimate before tax and usage-based data processing; actual credits consumed must come from Billing after cleanup.

## Helm release and live workload

Helm v4.3.3 deployed chart `atlas-incident-api` 0.1.0 to namespace `atlas` using context `atlas-learning`:

```text
NAME: atlas
NAMESPACE: atlas
REVISION: 1
STATUS: deployed
DESCRIPTION: Install complete
```

Values used the private ECR repository `atlas-api` and immutable tag `v0.3.0-arm64`, with `image.pullPolicy=IfNotPresent`. This is the same chart tested on local Docker Desktop Kubernetes, now pulling the published ARM64 image on AWS.

Verified read-only after Helm reported success:

- Deployment `atlas-atlas-incident-api`: READY 1/1, UP-TO-DATE 1, AVAILABLE 1.
- Pod `atlas-atlas-incident-api-7dd464f467-45wzc`: Running and 1/1 Ready, zero restarts, private Pod IP `10.42.34.251`.
- Pod scheduled on the worker in `ap-southeast-2b`, using the ECR image at tag `v0.3.0-arm64`.
- Service `atlas-atlas-incident-api`: ClusterIP `172.20.100.206`, port 80/TCP, no external IP.
- Service Endpoint: `10.42.34.251:8080`; the Service selects the ready Pod by labels.
- Kubernetes Events recorded the ECR image pull succeeding in 2.537 seconds. One transient startup-probe connection-refused warning occurred before the Python process began listening; Kubernetes retried automatically and the Pod became Ready without a restart.
- Structured application logs showed successful `/healthz` and `/readyz` requests with HTTP 200.
- Live Pod settings included non-root UID/GID 10001, `runAsNonRoot=true`, `fsGroup=10001`, RuntimeDefault seccomp profile, read-only root filesystem, no privilege escalation, all Linux capabilities dropped, and requests/limits of 50m/64Mi and 250m/128Mi.

System Pods were Running with zero restarts: one `aws-node` and one `kube-proxy` on each worker, and two `coredns` replicas. Both CoreDNS replicas were observed on the same worker; this initial environment does not claim anti-affinity for CoreDNS.

## HTTP behavior through the EKS Service

A local `kubectl port-forward` exposed Service port 80 on `127.0.0.1:18084` for testing. It is a temporary authenticated tunnel on the operator computer, not ingress or a public endpoint. The application remained ClusterIP-only.

The test used PowerShell 5.1. A first `curl.exe -d '{...}'` attempt returned HTTP 400: PowerShell stripped the embedded JSON quotes, so the API correctly rejected malformed JSON. The API returned `{"error":"invalid JSON request body"}`. Repeating the request using PowerShell objects plus `ConvertTo-Json` and `Invoke-RestMethod` worked. This was a client quoting issue, not an API or EKS networking failure.

Observed application flow:

1. `GET /` returned `{"service":"atlas-incident-api","version":"0.3.0","status":"ok"}` through EKS.
2. Registered service `payments` named `Payments API`; response carried its creation timestamp.
3. Created incident `inc_6defb369d5d0b764`, title `Checkout errors elevated`, severity `sev2`, initial status `investigating`, with the default opening update `Incident opened.`.
4. Accepted `identified` update with message `Database connection pool exhausted`.
5. Accepted a `monitoring` update with message `Pool capacity restored and being watched`.
6. The same `monitoring` update was accidentally submitted again and was accepted as an additional update. Same-status notes are allowed by the API; POST appends a new event and is not idempotent. The incident contained two monitoring entries at different timestamps, not a duplicated display.
7. Accepted terminal `resolved` update with message `Connection pool stabilized; incident closed`. The response included `resolved_at` equal to the resolved update timestamp.
8. Attempted a backward update to `investigating` after resolution. PowerShell reported **HTTP 409**; the client did not display the response body, but status enforcement was verified.
9. Filter `status=resolved` returned `count: 1` with the resolved incident and five timeline entries: initial investigating, identified, two monitoring notes, and resolved.
10. Filter `status=open` returned `{"incidents":[],"count":0}`.

The fail-closed lifecycle behavior was therefore observed on the real EKS Pod, not only in local tests.

## Metrics observed from the EKS Pod

The application's `/metrics` endpoint returned Prometheus text including:

```text
atlas_build_info{version="0.3.0"} 1
atlas_incidents_opened_total 1
atlas_incident_updates_total 4
atlas_incidents_open 0
```

Four accepted updates were one identified, two monitoring notes, and one resolved. Opening an incident is counted separately from status updates. `atlas_incidents_open` is a gauge that fell back to zero when the incident resolved.

These observations prove that the application exposes metrics. Prometheus server, Grafana dashboards, Alertmanager rules, and a cluster monitoring stack were **not installed or verified** in this stage.

## Cleanup verification — 2026-12-22

After collecting this evidence, the learner ran a targeted Terraform cleanup for 14 resources: the managed node group, EKS cluster, operator access entry and policy association, five IAM policy attachments, two IAM roles, NAT gateway, Elastic IP, and private default route. The plan was previewed as `0 to add, 0 to change, 14 to destroy` before execution. The local state subsequently contained 19 managed resources: the 17-resource free network plus ECR repository and lifecycle policy.

Independent live AWS checks on 2026-12-22 at approximately 21:12 +07 confirmed:

- EKS clusters: none (`[]`)
- EC2 instances tagged for cluster `atlas-learning`: zero
- NAT gateways: none
- Allocated Elastic IPs: none
- EBS volumes: none
- Network interfaces in the project VPC: none
- EKS-related IAM instance profiles: none
- CloudFormation stacks: none
- Project-named IAM roles: none
- Private route table: only the local VPC route remains, with the three private subnet associations; no `0.0.0.0/0` route
- Resource Groups Tagging API for project tag: 11 taggable resources remain — VPC, internet gateway, two route tables, six subnets, and ECR repository (the ECR lifecycle policy and route-table associations are not returned as separate tagged items)
- VPC `vpc-02a1e52709905caee`: available, `10.42.0.0/16`
- ECR image `v0.3.0-arm64`: retained, digest `sha256:b84bff171f4baf819d8c118e5b1a1259e2352445571907561c9320e396f5d371`, size 48,448,540 bytes

No paid hourly EKS, EC2, NAT gateway, or public-IPv4 resource was found after cleanup. The free network foundation and small ECR registry/image were deliberately retained for future timed stages.

**Billing observation after cleanup:** the learner provided a screenshot showing **Free Plan, US$0.00 amount due, US$119.58 credits remaining, 178 days remaining**. Earlier before EKS the confirmed baseline was US$100.00 credits remaining. Because the reported balance increased, credits were added or adjusted; the summary alone cannot determine the charge for this session. The ~US$0.21/hour figure remains a planning estimate, not a claim of actual consumed credits. An AWS usage/credit breakdown would be needed for exact spend. ECR storage at list price remains negligible (about half a cent per month or less for this image).

## Limitations and scope

- This is a personal portfolio environment, not production. No uptime percentage, latency SLO, load capacity, or native Graviton speed claim follows from this smoke test.
- Storage is process memory: a Pod restart would erase the service and incident. One replica is intentional because multiple replicas would not share consistent state.
- Only one application replica ran, on one of the two workers. No HPA, node autoscaler, PDB, ingress, load balancer, or GitOps controller was installed.
- The EKS API endpoint allows public-network access authenticated by IAM. Application HTTP was reachable only through the temporary local port-forward; there was no public application endpoint.
- One NAT gateway is a zonal cost trade-off, not full production high availability.
- The EKS cluster, workers, and NAT were billable while present. They were destroyed and live cleanup was verified on 2026-12-22. The small ECR image remains stored; the full ~US$0.21/hour running estimate no longer applies. Credits shown after cleanup were US$119.58 with US$0.00 due; actual session consumption is not inferable from the changed credit summary alone.
