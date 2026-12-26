# Atlas Incident API Helm chart

This chart packages Atlas Incident API as a Kubernetes Deployment and ClusterIP Service. The same chart was verified on local Docker Desktop Kubernetes and on Amazon EKS using the published ARM64 image from private ECR. The EKS environment was a temporary timed session; its paid AWS resources were destroyed after evidence collection. The local instructions below remain available for development.

## Status

**Current chart source: 0.8.1 / appVersion 0.8.1.** App0.8.1 adds the public read-only demo view and tab-scoped Admin sign-in flow for write actions. App0.8.0 ships event-loop offload for outage liveness and the light-only redesigned operator console; chart0.7.0 added pool settings, zone spread, disruption budget, optional auth secret ARN and optional HTTPS ALB ingress. CI passed; **live failover verified 2026-12-25 on 0.8.0** with zero Pod restarts, responsive health and recovered persisted data. See [architecture](../../docs/architecture.md), [UI design](../../docs/ui-design.md), [verified live record](../../docs/resilience-verified.md) and [VPS deployment record](../../docs/vps-deployment-verification.md).

Historical chart 0.2.0 / appVersion 0.4.0: It adds a configurable memory/PostgreSQL backend and reads PostgreSQL ${DATABASE_URL} from an existing Kubernetes Secret. Helm strict lint, memory-mode rendering, PostgreSQL secretRef rendering and missing-secret rejection passed locally on 2026-12-22. Chart 0.2.0 / app 0.4.0 was subsequently deployed to EKS against TLS-required RDS PostgreSQL and verified for migration, Pod replacement durability, two replicas sharing writes and snapshot restore; the paid environment was destroyed.  See [AWS durability evidence](../../docs/durability-verification.md). See [durable PostgreSQL evidence](../../docs/durable-postgresql.md).

The earlier chart 0.1.0 / application 0.3.0 was verified on Docker Desktop Kubernetes v1.36.1 and on Amazon EKS 1.36 with t4g.small ARM64 workers using the ECR-hosted v0.3.0-arm64 image. Those releases reached deployed state with a Running, Ready Pod and zero restarts; live HTTP lifecycle, conflict rejection, filters and metrics were checked. See [the verified EKS deployment record](../../docs/eks-verification.md). That paid environment was destroyed after evidence collection.

## Resources created

- A Deployment with one replica by default, a zero-unavailable RollingUpdate strategy, and revision history limited to three entries
- A ClusterIP Service exposing port 80 and forwarding to the named container port http (8080 by default)
- The chart creates a dedicated ServiceAccount by default (serviceAccount.create=true, automountServiceAccountToken=false). It does not create a Role, ClusterRole, Secret, PersistentVolumeClaim or external LoadBalancer; PostgreSQL credentials come from an existing Secret, Secrets Manager via Pod Identity, or the dedicated runtime secret and migration Job.
- Backend and credential settings: ${store.backend} (memory or postgres), ${store.existingSecret} / ${store.databaseUrlKey} (legacy DATABASE_URL secret), ${store.databaseSecretArn} (Pod Identity credential) or ${store.runtimeSecretArn} with the migration hook. Optional auth uses ${auth.secretArn}. Secrets are not rendered or stored in values.

## Container and security design

The chart matches the application image's security model:

- Pod and container run as non-root uid/gid 10001, matching the Dockerfile user
- RuntimeDefault seccomp profile is requested at pod level
- Container drops ALL Linux capabilities, disallows privilege escalation, and sets readOnlyRootFilesystem true
- A 16Mi emptyDir is mounted at /tmp for temporary runtime files while the rest of the filesystem remains read-only
- No shell, exec, or command override is injected; the image's python -m atlas_incident entrypoint is preserved
- PORT is set to the configured containerPort, ATLAS_VERSION from appVersion, ATLAS_STORE_BACKEND from store.backend, and DB_CONNECT_TIMEOUT to 5 seconds. Only PostgreSQL mode adds DATABASE_URL via secretKeyRef to store.existingSecret.
- CPU request 50m, memory request 128Mi, CPU limit 250m, memory limit 256Mi by default
- Liveness GET /healthz, readiness GET /readyz, and startup GET /healthz probes target the named http port
- terminationGracePeriodSeconds is 20 by default. The Python Uvicorn server handles termination with its configured graceful timeout.
- Resource labels follow app.kubernetes.io conventions plus Helm chart metadata. Prometheus-style scrape annotations are included for the default metrics port 8080; they do not install Prometheus.

Default memory mode is process-local: restart loses data and replicas are inconsistent. PostgreSQL mode is shared and was verified with up to four live replicas (HPA 1→3→4→1 under load). Keep replicaCount at 1 by default; when autoscaling is enabled the Deployment omits spec.replicas. The chart does not claim production horizontal scaling.

## Local PostgreSQL mode verification — 2026-12-22

Strict lint passed with chart 0.2.0. Rendering memory mode showed ATLAS_STORE_BACKEND=memory and no DATABASE_URL. Rendering with store.backend=postgres and store.existingSecret=atlas-db-credentials showed a secretKeyRef with key DATABASE_URL; no credential value appeared in output. Selecting postgres without a named secret failed schema validation. Application storage, concurrency and restore tests are recorded in [durable PostgreSQL evidence](../../docs/durable-postgresql.md). This chart revision is not yet deployed to EKS.

## Verified Amazon EKS deployment — chart 0.1.0 / app 0.3.0, 2026-12-22

The ECR image was installed as release `atlas` in namespace `atlas` with context `atlas-learning`, image repository the private ECR URI, tag `v0.3.0-arm64`, and pullPolicy `IfNotPresent`. Helm revision 1 reported deployed. Deployment 1/1 available, Pod Running/Ready with zero restarts, Service ClusterIP-only with its Endpoint populated. The worker pulled the image from ECR in 2.537 seconds. Live HTTP tests through a port-forward registered payments, created an incident, progressed investigating to identified to monitoring to resolved, rejected a post-resolution update with 409, returned resolved count 1 and open count 0, and exposed opened_total 1, updates_total 4, open gauge 0. Both monitoring submissions were accepted as separate same-status notes. Limitations: temporary port-forward rather than ingress, one application replica, process-memory storage, no autoscaling or cluster monitoring stack. See [the full evidence record](../../docs/eks-verification.md).

## Verified local Kubernetes deployment — 2026-12-18

The verification used Docker Desktop's built-in Kubernetes feature with the Kubeadm single-node cluster on Docker runtime 29.10.1. The host amd64 image was already in Docker Desktop's shared engine image store, so no separate cluster image-load step was required.

~~~powershell
helm install atlas-local .\charts\atlas-incident-api --namespace atlas-local --create-namespace --set image.tag=v0.3.0-local --set image.pullPolicy=Never --wait --timeout 60s
kubectl rollout status deployment/atlas-local-atlas-incident-api --namespace atlas-local
kubectl get deployment,replicaset,pod,service --namespace atlas-local --output wide
kubectl port-forward service/atlas-local-atlas-incident-api 18083:80 --namespace atlas-local
~~~

Helm returned STATUS deployed and the rollout completed successfully. The running pod reported ready true, started true, zero restarts, pod IP 10.1.0.6 on node docker-desktop. The Service selected that pod and its Endpoints contained 10.1.0.6:8080. Live inspection confirmed non-root UID/GID 10001, RuntimeDefault seccomp, allowPrivilegeEscalation false, readOnlyRootFilesystem true, capabilities.drop [ALL], no automatic service-account token mount, the 16Mi /tmp volume, expected resource requests and limits, and passing startup/liveness/readiness probes. Startup initially logged a connection-refused probe warning before the Python process bound port 8080; it cleared automatically without a restart. Pod logs were structured JSON including probe requests and the API's http_request events.

Through the port-forward to the Service, the API returned version 0.3.0 from chart appVersion. Registering payments returned 201; duplicate registration returned 409. Creating an incident returned 201 with an inc_ ID and default initial message. Identified, monitoring, and resolved updates succeeded; backward transition and post-resolution update returned 409. The resolved incident had four updates and resolved_at. A second incident was returned as the only open one by the filter. Invalid status filter and unknown service returned 422. Final metrics showed atlas_build_info v0.3.0, opened_total 2, updates_total 3, open gauge 1. The port-forward process was stopped and port 18083 confirmed closed. The local release remains running for inspection; it uses no AWS resources.

A separate standalone kind CLI attempt failed before cluster creation because the downloaded kind process could not access Docker Desktop's named pipe. Docker Desktop's own Kubeadm cluster option was used instead and is the verified local path. The kind instructions below remain an alternative for environments where the Docker integration works.

## Prerequisites

- Helm 3.8+ or Helm 4. The chart was authored and checked with Helm v4.3.3; apiVersion v2 charts are supported by recent Helm 3 releases as well.
- Kubernetes 1.27 or newer for the local kind deployment. Verified on Amazon EKS 1.36 with Linux ARM64 t4g.small workers and AL2023_ARM_64_STANDARD AMIs.
- For the local kind workflow: Docker Desktop running Linux containers, kubectl, kind v0.33.0 or compatible, and the locally built amd64 image atlas-api:v0.3.0-local.

## Local installation with kind

From the repository root, create a disposable local cluster:

~~~powershell
kind create cluster --name atlas-local --wait 120s
~~~

The local kind node is linux/amd64, so load the native amd64 image rather than the ARM64 image:

~~~powershell
kind load docker-image atlas-api:v0.3.0-local --name atlas-local
~~~

Install the chart without pulling from a remote registry:

~~~powershell
helm install atlas-local charts/atlas-incident-api --namespace atlas-local --create-namespace --set image.tag=v0.3.0-local --set image.pullPolicy=Never --wait --timeout 120s
~~~

Because the release name and chart name differ, resources are named atlas-local-atlas-incident-api. Check the pod, service, and rollout:

~~~powershell
kubectl get deployment,pod,service --namespace atlas-local --output wide
kubectl rollout status deployment/atlas-local-atlas-incident-api --namespace atlas-local
~~~

Forward the Service to localhost port 18083 in one terminal and leave it running while testing:

~~~powershell
kubectl port-forward service/atlas-local-atlas-incident-api 18083:80 --namespace atlas-local
~~~

From another terminal:

~~~powershell
curl.exe -i http://127.0.0.1:18083/healthz
curl.exe -i http://127.0.0.1:18083/readyz
curl.exe http://127.0.0.1:18083/
curl.exe http://127.0.0.1:18083/metrics
~~~

Functional API examples for creating services and incidents are in [../../app/README.md](../../app/README.md). The port-forward is only a local testing path; it is not an ingress or a public endpoint.

Inspect pod security context after deployment:

~~~powershell
kubectl get pod --namespace atlas-local --selector app.kubernetes.io/instance=atlas-local --output jsonpath="{.items[0].spec.securityContext}{'\n'}{.items[0].spec.containers[0].securityContext}{'\n'}"
~~~

Expected values include runAsNonRoot true, runAsUser 10001, readOnlyRootFilesystem true, allowPrivilegeEscalation false, and capabilities.drop [ALL].

## Cleanup

Stop the port-forward with Ctrl+C if it is still running. Uninstall the release and delete the local kind cluster when finished:

~~~powershell
helm uninstall atlas-local --namespace atlas-local
kind delete cluster --name atlas-local
~~~

These commands touch only local Docker containers and Kubernetes resources created by kind. They do not contact AWS.

## Configuration

Override values with --set, a custom YAML file, or your GitOps tooling. Important keys from values.yaml:

| Key | Default | Purpose |
|---|---|---|
| replicaCount | 1 | Keep at 1 while storage is in memory |
| image.repository | atlas-api | Local image name; replace with ECR URI for AWS publication |
| image.tag | empty | Defaults to Chart appVersion 0.8.1; local images use v0.8.1-local or v0.8.1-local-arm64 |
| image.pullPolicy | IfNotPresent | Use Never with kind-loaded local images; use IfNotPresent for registry images |
| containerPort | 8080 | Container listener and probe port |
| service.type | ClusterIP | Internal Service; no cloud LoadBalancer is created |
| service.port | 80 | Service port targeting named port http |
| resources | requests 50m/128Mi; limits 250m/256Mi | CPU and memory sizing |
| probes.startup/liveness/readiness | see values.yaml | Startup, liveness, and readiness probe tuning |
| podSecurityContext / securityContext | non-root, RuntimeDefault, read-only root, drop ALL | Runtime hardening |
| tmpVolume.enabled | true | Mount small writable /tmp while root stays read-only |
| terminationGracePeriodSeconds | 20 | Graceful termination budget |
| podAnnotations | Prometheus scrape annotations | Optional scrape discovery metadata |
| nodeSelector / tolerations / affinity | empty | Future EKS scheduling controls |

values.schema.json validates basic value types and allowed pull policies and Service types at install or template time.
