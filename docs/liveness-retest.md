# Liveness retest attempt — 2026-12-25 16:44–17:16 +07

Status: **aborted before application deployment or failover validation; cleanup completed and independently verified.** Fresh approval: up to about US$0.20 for a 30-minute cap.

## Prepared artifact and code

- Commit 43e84c6 app/chart 0.7.1 offloads all synchronous store operations from async HTTP handlers to Starlette worker threads, with event-loop regressions. CI run 51761468712 all five jobs passed. Local 63 discovered, 47 passed, 16 PostgreSQL tests skipped by Windows sandbox.
- Built v0.7.1-local-arm64 and pushed **v0.7.1-arm64** to private ECR manifest-list digest **sha256:3077d61e1153ba3cb224d010bd8ca0c0cb1ee9b24641f55075c318b39d0afe39**. Temporary ECR helper config removed. This artifact has **not** been exercised against a live database/failover.

## Attempt timeline

- Fresh Terraform plan: **37 additions, 0 changes, 0 destroys**. No ingress/LBC resources. Expected baseline 19 + 37 = 56.
- Apply started **16:44:47**. Temporary login expired 16:52:34 during EKS control-plane create. EKS later reached ACTIVE; only the local EKS cluster entry was tainted; untainted the healthy control plane without replacement and resumed 16:53:58.
- Minted kubeconfig initially Unauthorized before namespace/access became effective; refreshed. Argo CD and Kyverno installed successfully; LBC intentionally omitted. Four worker nodes became Ready.
- Runtime/UI login secrets created at ARNs ending runtime-KCYRt6 and UI-xMM3dI. RDS was created with Multi-AZ conversion pending (status modifying, pending MultiAZ=true, no standby yet) around 17:00 and was still modifying at 17:03:18.
- By 17:03 elapsed 19 minutes with database not ready; even assuming imminent readiness, valid load/failover and known cleanup time would exceed 30 minutes. **Decision: abort test before applying Argo Application/app/migration/load; no v0.7.1 runtime or failover test ran.** Stopped remaining Terraform provisioning and uninstalled Kyverno/Argo.

## Cleanup

- Cleanup started 17:04. Terraform recorded 53 managed resources (19 baseline + 34 tracked session resources). The live RDS instance had been created AWS-side but its create never returned to Terraform, so it was absent from state. Identified gap and directly requested delete-db-instance --skip-final-snapshot --delete-automated-backups at 17:06:27. RDS disappeared 17:10:43. Two dependent migrator resources were never created. Total created was 35 (34 tracked + RDS directly), all removed.
- First destroy pass removed Secret versions/secrets, random password state, Pod Identity associations/app IAM policy, CNI/Pod Identity/metrics add-ons, VPC endpoint etc. Temporary login expired 17:08:01 during node-group/RDS polling and RDS ENI was still releasing. Refreshed; direct RDS deletion finished; resumed guarded destroy of 15 residual recorded resources; **exit 0 at 17:15:55; 15 destroyed** (all tracked 34 overall).
- Temporary local retest kubeconfig and ECR helper config deleted.
- Independent inventory at **2026-12-25 17:16:07 +07**: EKS [], RDS [], snapshots [], project EC2 0, EBS [], NAT [], EIPs [], endpoints [], default SG only, project IAM roles 0, policies 0, Secrets [] including RDS managed/planned deletion, ALBs [], ACM [], ECR six tags v0.3.0,v0.4.0,v0.5.0,v0.6.1,v0.7.0,v0.7.1. **Terraform managed resources 19 exact baseline.**

## Time/cost and consequence

- Active from 16:44:47 to 17:15:55 = **31 minutes 08 seconds**, exceeding the 30-minute wall-time cap by **1 minute 08 seconds**. Provisioning, RDS conversion and repeated login expiry left no safe test window. No application load/failover was attempted.
- Planned rate about US$0.30–0.35/hour gives roughly **US$0.16–0.19** for 0.519 hours before small data/tax/rounding; likely within approximate US$0.20 budget but billed actual unknown. Last reported balance US$137.54 was before the prior session; current balance not supplied.
- Liveness fix remains **CI-verified only, live failover unverified**. Previous defect remains resolved only by code/tests until a successful live retest. A future retest should budget Multi-AZ conversion time and refresh AWS/EKS tokens before destructive changes; avoid attempts that consume the entire approval on provisioning.
