# v0.8.0 resilience failover — verified live2026-12-25 19:20–19:33 +07

Status: **PASSED for the approved live failover scenario.** App/chart0.8.0 ran on real Multi-AZ RDS with authenticated load during a forced failover. Original serving Pods did not restart; liveness stayed responsive; readiness recovered; API/UI served persisted data afterward. All paid resources destroyed after evidence capture.

## Deployed

- ECR image v0.8.0-arm64 digest sha256:5a2e2ef09207f323571f768a208e3f04913f6b45192f75158612bee4c6926675; light-only ui-ux-pro-max console and event-loop offload.
- Terraform plan37 additions applied; completed19:19:19. RDS creation including direct Multi-AZ took15m47s; state available MultiAZ=true,primary ap-southeast-2a,secondary later reported ap-southeast-2b after failover. Direct pinned Helm install completed19:20:17; migration hook succeeded with restricted runtime role and app auth enabled. No Argo/LBC installed during this test (direct Helm focus; GitOps/ALB already verified in earlier session).
- Runtime two Pods Ready, zone-spread/PDB/HPA min2 max4 active; HPA CPU baseline6%. Generated UI login read from Secrets Manager by runtime Pod Identity. No DB admin credential exposed to runtime.

## Real failure test and measured outcome

| Check | Evidence |
|---|---|
| Load authentication | basic_auth_enabled=true; report produced HTTP2xx and real incident rows |
| Load duration / workers |150.489s,8 workers |
| Total requests |6189 |
| Successful2xx |6149 |
| Failed |40 total:2 HTTP500 +38 TimeoutError (about0.65%) during database failover, honest non-zero temporary impact |
| Throughput/latency |41.13 rps,p50103.89ms,p95510.75ms,p99808.78ms,max1360.16ms |
| Incidents created |1778 |
| RDS events |started19:21:37.016 +07;DB restarted19:21:54.544;completed19:22:11.649 |
| Original Pod restarts |0 for both n2dhl and sb28s; started12:20 UTC before failover |
| Direct Pod /healthz sampling |0 non-200 samples over~3min including failover; event loop stayed responsive |
| Readiness |direct Pod /readyz initially TimeoutError then200 ready; Service traffic saw transient500/timeouts while unavailable |
| Recovery |Load Job completed1/1,2xx continued; HPA returneddesired/current2 |
| Persistence |authenticated GET /api/v1/incidents returned1778 rows,equal incidents_created;latest inc_2011dc0abb8de01d |
| Light UI |authenticated GET /ui HTTP200,color-scheme light,title present after failover |

Raw evidence in [v0.8-live](evidence/resilience/v0.8-live/):liveness-during-failover.txt,rds-events.txt,rds-after.txt,load-result.jsonl,load-job.txt,pods-before-failover.txt,observed-runtime-after-failover.txt,post-failover-api.txt,failover-http-500-samples.txt.

## Interpretation

- The prior defect is fixed in real behavior: no container restarts during database outage, unlike0.7.0 live run where liveness killed both containers.
- Recovery is not zero-downtime: transient HTTP500/TimeoutError were observed during failover. Readiness briefly failed and traffic errors were real; no claim of zero errors or automatic zero-second recovery.
- HTTPS ALB/auth was verified previously and not re-provisioned in this higher-priority liveness session;light UI/API was checked via authenticated localhost tunnel after failover.
- Cleanup details/inventory/Billing appended after teardown.

## Final cleanup, timing and cost

- Helm release atlas uninstalled19:34:01. Guarded Terraform destroy started19:34:15,state56=19 baseline+37 targets. First pass removed secret/version/random state,IAM roles/policies/PodIdentity associations,metrics/PodIdentity/CNI add-ons and more; temporary login expired19:36:01 while RDS/node-group/endpoint deletion continued. Refreshed login; resumed targeted cleanup of remaining state39=19+20. **Terraform destroy exit0 at19:45:07;18 destroyed on resume.**
- Independent inventory at**2026-12-25 19:45:25 +07**:EKS[],RDS[],snapshots[],projectEC2 0,EBS[],NAT[],EIPs[],endpoints[],default SG only,project IAM roles0,policies0,Secrets[] including managed RDS/planned deletion,ECR seven tags including v0.8.0-arm64. **Terraform managed resources19 exact baseline.** Temporary retest kubeconfig/data removed. No paid resources remain.
- Active paid-resource interval:apply18:54:49→destroy complete19:45:07 = **50m18s**, within approved60-minute window. Approval-to-completion also within60. Planning rate aboutUS$0.30–0.35/hour gives≈**US$0.25–0.29** before small data/tax/rounding, under approximateUS$0.30 budget at upper planning rate. Actual billed amount unknown; current Billing balance not supplied. Last learner-reported creditsUS$137.54 predates this session and prior retries; request fresh Billing.
