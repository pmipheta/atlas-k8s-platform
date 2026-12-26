# Architecture

Atlas is an incident-management API and operator console plus two deployment profiles:

1. **AWS reference architecture** — the AWS services, Terraform, Kubernetes, Helm and GitOps implementation used for the paid verification runs and evidence.
2. **VPS persistent demo** — a compact Docker Compose deployment on the existing Linux VPS for a browser-accessible demonstration. It reuses the application code and PostgreSQL privilege model but deliberately does not claim the AWS reliability envelope.

The application is deliberately small; the engineering value is in the security boundaries, durability, failure behavior and evidence around it.

## Design principles

- **Separate domain rules from transport and storage.** Conversation of incident transitions lives in `domain.py`; `api.py` validates HTTP input; stores implement a narrow interface.
- **Database authority is split.** Ordinary requests use `atlas_runtime`; schema migrations and grants use a short-lived administrative identity. The runtime role cannot change DDL, delete rows, alter the append-only update history, read the migration ledger or perform superuser-level role management.
- **Synchronous database work stays off the event loop.** `run_in_threadpool` protects health/readiness responsiveness while PostgreSQL is unavailable, so Kubernetes liveness does not restart Pods during a failover.
- **Credentials stay outside Git and application responses.** AWS uses Pod Identity and Secrets Manager. VPS demo secrets are only in a mode-0600 ignored environment file on the host and in process environment supplied by Compose.
- **Public viewing is separate from privileged mutation.** AWS uses ALB + ACM + the application's Basic Auth. The VPS demo is public read-only through Traefik + Let's Encrypt; every write method and the admin-session probe require bcrypt Basic Auth. The app publishes no host port.
- **Evidence is measured, including failures.** Reports state transient HTTP 500/timeouts during failover rather than claiming zero downtime.

## Logical application layers

```text
Browser
  /ui + same-origin /api/v1 requests
        │
        ▼
Transport security
  AWS: ALB TLS → ACM → ingress NetworkPolicy → app
  VPS: Traefik TLS → public GET/HEAD/OPTIONS reads; writes require bcrypt Basic Auth
        │
        ▼
FastAPI middleware
  request ID, authentication policy, structured JSON logs,
  generic error envelope, Prometheus counters, CSP on /ui
        │
        ▼
Routes and validation
  Pydantic instances, 8 KiB body cap, strict JSON, text bounds,
  control-character rejection, exact transition errors
        │
        ▼
Domain rules
  severity sev1..sev4; statuses investigating → identified → monitoring → resolved
  resolved is terminal; a valid transition may also keep its status
        │
        ▼
IncidentStore protocol ──── MemoryStore (local/tests only)
        │
        └──────────────── PostgresStore
                            bounded psycopg_pool (1–10 per Pod)
                            run_in_threadpool at call sites
                                  │ SQL parameters, transactions
                                  ▼
                            PostgreSQL
                              services 1─* incidents 1─* incident_updates
                              atlas_schema_migrations
```

### Data model

```mermaid
erDiagram
    services ||--o{ incidents : owns
    incidents ||--o{ incident_updates : records
    services {
      text id PK
      text name
      text description
      timestamptz created_at
    }
    incidents {
      text id PK
      text service_id FK
      text title
      text severity
      text status
      timestamptz created_at
      timestamptz updated_at
      timestamptz resolved_at
    }
    incident_updates {
      bigint id PK
      text incident_id FK
      text status
      text message
      timestamptz created_at
    }
```

- Incident create and status update are transactional.
- Updating an incident locks its row with `SELECT ... FOR UPDATE`; concurrent updates cannot bypass transition rules.
- Migrations run under a PostgreSQL advisory lock and record applied versions.
- `services` and `incident_updates` are read/insert-only to the runtime role. Only the incident summary may change status.
- Retention/cleanup is a database operation for an operator; there is no runtime DELETE grant.

## AWS reference architecture

```mermaid
flowchart TB
  U[Browser] -->|HTTPS 443, operator source CIDRs| ALB[Internet-facing ALB optional]
  ALB -->|HTTP 8080 to Pods| APP[Atlas app Pods × 2–4]
  ALB -. TLS certificate .-> ACM[ACM public certificate]
  subgraph VPC[VPC 10.42.0.0/16 — ap-southeast-2]
    direction TB
    PUB[Public subnets × 3 AZ]
    NAT[NAT Gateway × 1, in one public subnet]
    EIP[Elastic IP]
    PUB --- NAT --- EIP
    subgraph PRIV[Private subnets × 3 AZ]
      subgraph EKS[EKS worker nodes × 4, private]
        APP
        MS[metrics-server]
        CTRL[Kyverno optional]
        MON[Prometheus / Grafana optional]
      end
      RDS[(RDS PostgreSQL 17.7 — Multi-AZ when enabled)]
      VPCE[Secrets Manager private interface endpoint]
    end
    APP -->|TLS PostgreSQL :5432, restricted runtime role| RDS
    APP -->|Pod Identity → STS short-lived creds| VPCE
    PRIV -->|egress through shared route table| NAT
  end
  ECR[ECR atlas-api, private, lifecycle policy] -.->|image pull through NAT| APP
  GIT[GitHub main] -. Argo CD GitOps optional .-> CTRL
  GIT -->|CI only: tests + static validation + secret scan| GHA[GitHub Actions]
  U -. DNS A/alias .-> ALB
```

### AWS components and responsibilities

| Area | Components | Responsibility |
|---|---|---|
| Network | VPC, 3 public + 3 private subnets across AZs, IGW, single NAT + EIP, RDS/endpoint security groups | 3-AZ placement while controlling demo cost; RDS and workers aren't publicly routable |
| Compute | EKS control plane, managed ARM64 node group, VPC CNI, metrics-server, Pod Identity agent | run app/controllers; metrics-server supports HPA |
| Data | RDS PostgreSQL 17.7, private, storage encryption, automatic backup, TLS-only, parameter group | durable shared incidents and timeline |
| Registry | ECR private repository + lifecycle policy | immutable versioned images; retained baseline after teardown |
| Secrets / identity | Secrets Manager, runtime + UI secrets, IAM roles per ServiceAccount, Pod Identity associations, optional private endpoint | no static AWS keys in workloads; runtime cannot read admin credentials |
| RBAC at database | atlas_runtime, migration Job, migrator role | least privilege + bounded query timeouts |
| Network policy | default-deny NetworkPolicy + explicit DNS, Pod Identity, RDS, endpoint, same-namespace and optional monitoring/ALB paths | limit lateral movement |
| Admission | Kyverno CEL rules | restrict privileged/host access, image/resource/security expectations |
| HTTP edge | optional AWS Load Balancer Controller, ALB ingress, ACM certificate, source CIDRs, app Basic Auth | public only intentionally; redirect HTTPS and protect the console |
| Delivery | Terraform 1.17.3, Helm chart 0.8.1, Argo CD optional | reproducible infrastructure/releases; drift detection and rollback |
| Observability | kube-prometheus-stack, Prometheus rules, Grafana Atlas dashboard | metrics, alerting, operational visibility |

### AWS request and identity flows

1. **Browser → app:** DNS → optional ALB HTTPS → controller targets Pod IP:8080 → NetworkPolicy allows the ALB subnet path → app checks Basic Auth → validates input → transaction on RDS.
2. **Pod startup:** ServiceAccount → projected token → EKS Pod Identity Agent → IAM role → Secrets Manager private endpoint. The app receives only runtime DB + UI login secrets. RDS password remains in memory and is never returned by the API.
3. **Migration:** Helm pre-install/pre-upgrade hook starts a one-shot Job with a separate ServiceAccount/role. It reads the admin secret, applies migrations, then reconciles runtime grants; the Job is removed after success.
4. **Observability:** Prometheus scrapes `/metrics`. If application Basic Auth is enabled, the scrape configuration must supply credentials; metrics are per-Pod and not a durable application datastore.
5. **Scaling:** HPA owns replica count when enabled; Deployment omits `spec.replicas` to avoid fighting GitOps. PDB and zone spread preserve availability during voluntary disruption and zone loss.

### Why one NAT while three public subnets

Public subnets themselves do not have an hourly charge; NAT Gateway and cross-AZ data processing do. Three public subnets let an optional ALB span all three AZs. One NAT keeps the paid demo budget bounded, at the cost of egress dependency on that single NAT's AZ. Production hardening would use per-AZ NAT or private AWS endpoints instead.

Baseline retained after a temporary session is **19 Terraform-managed resources**: VPC/network and ECR repository/lifecycle. All paid session resources are destroyed and inventoried.

## VPS persistent demo architecture

Public URL: <https://atlas.srv1971066.hstgr.cloud/ui>
Hostname DNS: `atlas.srv1971066.hstgr.cloud` → `187.53.138.41`.

```mermaid
flowchart TB
  U[Browser] -->|HTTPS 443: public GET/HEAD/OPTIONS; bcrypt Basic Auth on writes| T[Existing host-mode Traefik on VPS]
  T -->|Let's Encrypt ACME| LE[Certificate authority]
  T -->|atlas_edge bridge → app:8080| APP[Atlas app container, non-root, read-only rootfs]
  APP -->|atlas_backend internal bridge, sslmode=prefer| DB[(PostgreSQL 17.7 container)]
  DB --- VOL[(atlas_pgdata named volume)]
  MIG[One-shot migrate container] -->|owner/admin DSN, apply migrations + reconcile grants| DB
  T -->|public read-only UI/API| APP
  GH[GitHub main] -->|clone/build AMD64 image locally on VPS| APP
```

| Concern | VPS demo implementation | AWS reference comparison |
|---|---|---|
| Ingress | Existing Traefik v3.7.13 listens 80/443, redirects to HTTPS, resolves Let's Encrypt. Public router serves GET/HEAD/OPTIONS reads; admin router requires bcrypt Basic Auth for all write methods and `/api/v1/admin/session`. App v0.8.1 shows read-only mode until Admin sign in, keeping the token in tab-scoped sessionStorage. | ALB + ACM + app Basic Auth on every path |
| App route exposure | Traefik Docker provider labels; app container exposes port only inside Docker networks, no host port | ALB target to Pod IP:8080; app Service is cluster-internal |
| Runtime | One app container, bounded CPU/memory/PIDs, non-root UID10001, read-only root filesystem, dropped capabilities, no-new-privileges | 2–4 Pods across nodes/AZs, HPA, PDB, zone spread |
| Database | postgres:17.7-alpine, private internal network, persistent volume, no published port | RDS PostgreSQL Multi-AZ, private subnets, backups, managed TLS |
| Database privilege | Bootstrap runs as owner/superuser in a one-shot; normal app uses `atlas_runtime` | Separate migrator Pod Identity + RDS master; runtime role same restricted grants |
| Backups | Operator `pg_dump` to private directory; host is a single failure domain | Automated RDS backups/snapshots; restore verified previously |
| Secrets | ignored mode-0600 Compose `.env` containing generated DB credentials and a bcrypt hash | Secrets Manager + Pod Identity; no static credentials on disk |
| Transport | Browser→Traefik public TLS; Traefik→app on private Docker bridge HTTP; app→DB prefers TLS and falls back internally | HTTPS at ALB; TLS-required PostgreSQL; private endpoint |
| Deployment | Git checkout + native AMD64 Docker build + Compose up; one-shot migration service | Terraform + ECR + Helm/GitOps + manual timed run |
| Failure envelope | Container restart + persisted PostgreSQL volume; one VPS only | Tested real RDS Multi-AZ failover with zero original Pod restarts |

The VPS is **not** a replacement for the AWS reliability evidence: it has no independent standby database, no multi-node control plane and no cross-AZ failure domain. It is appropriate for a persistent portfolio demo with backups and requires no always-on AWS hourly charges.

## Verification and CI boundaries

- **GitHub Actions CI** runs application tests with a real PostgreSQL service, Kyverno policy tests, Helm/Kustomize validation, Terraform validation and Gitleaks. It does not deploy automatically to AWS or the VPS and does not publish to GHCR.
- **AWS verification** evidence lives under `docs/evidence/` and covers durability restore, namespace/identity security, GitOps drift/rollback, monitoring, autoscaling/load, authenticated HTTPS UI/API and live Multi-AZ failover.
- **Final live failover evidence:** both original runtime Pods stayed at restartCount 0; every health sample returned 200; readiness recovered; 6,149 of 6,189 authenticated load requests succeeded with 40 transient failures; all 1,778 created incidents persisted and the light UI/API returned 200 afterward. See [verified live record](resilience-verified.md).
- **VPS demo** is verified separately through its public read-only TLS endpoint, Basic-Auth write boundary, admin UI session, least-privilege database role and persistence across container recreation; see [VPS deployment verification](vps-deployment-verification.md). Single-node behavior is not described as high availability.

## Deliberate limits

- Shared admin Basic credentials, not per-operator SSO/OIDC or role-based authorization. The VPS UI's read-only mode is a usability feature; Traefik's write-method/admin-probe router is the enforcement boundary.
- No notification integrations (email/chat/phone) or external synthetic checks drive incidents; the product is a shared timeline/API, not a complete paging suite.
- Prometheus metrics are process-local; there is no long-term metrics store or distributed tracing.
- Single-NAT AWS profile trades availability for cost; VPS is intentionally single-host.
- Container/database secrets on the VPS are not hardware-backed; host hardening, firewall, SSH key protection and backups remain operator responsibilities.
