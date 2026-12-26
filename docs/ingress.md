# Authenticated HTTPS ingress and operator console

Status: **authenticated HTTPS ingress and operator UI/API verified live on2026-12-25, then destroyed and independently verified clean.** See [live resilience/ingress verification](resilience-verification.md). No AWS public endpoint or paid resource is running now; the separate persistent VPS demo is described in [architecture](architecture.md).

## Components

### Application and frontend

- New no-build static operator console served by FastAPI at /ui: index.html,app.js,style.css packaged in app image. No external CDN/JavaScript dependencies. App0.8.0 redesigns it with a documented design system: semantic dense Operations App Shell, KPI strip, searchable/filterable incident table, detail timeline, native forms with focusable linked error summaries, visible focus and reduced motion. See [UI redesign](ui-design.md).
- Supports service registration, opening incidents,timeline view,forward-only status updates,summary cards and failure notices. All server data inserted with DOM textContent/createElement,never innerHTML; strict CSP default-src'self',base-uri'none',frame-ancestors'none',form-action'self',object-src'none'. JS and CSS are same-origin static assets. UI is responsive and readable; no marketing cookie/tracker.
- Optional AuthSettings HTTP Basic RFC7617 enforced in middleware whenever configured,constant-time comparisons. Password never logged: errors/JSON hide it; AuthSettings repr excludes it. Health/readiness remain unauthenticated for kubelet/ALB; API,UI,metrics and docs require credentials when enabled. TLS is mandatory at ingress; without TLS Basic must not be used on untrusted networks.
- Secrets Manager JSON username/password read at startup via Pod Identity using existing generic credential helper. Terraform generates40-char password,secret recovery_window0,username atlas-operator. Runtime IAM policy adds only this secret ARN along runtime DB ARN; no admin secret. App env carries only ATLAS_AUTH_SECRET_ARN,never password. Helm auth.enabled requires runtime Pod Identity mode and ARN; schema/template reject conflicting incomplete settings.
- Live verification uses new app image v0.7.0-arm64 built/pushed after approval; old v0.6.1 does not contain pool/auth/UI.

### HTTPS ingress

- Opt-in Helm ingress uses AWS Load Balancer Controller v3.8.0,Ingress class alb. Not bundled as cluster add-on; live install uses pinned Helm chart and optional Terraform Pod Identity.
- Official vendored IAM policy from kubernetes-sigs/aws-load-balancer-controller v3.8.0 docs/install/iam_policy.json at infra/terraform/iam/aws-load-balancer-controller-v3.8.0.json,9241bytes,SHA-2569b0312b44e72f940570984b72d4f28b964dc8526cbb5ddd58033a5e8541a6b3d. Terraform opt-in enable_ingress_controller creates policy,role,Pod Identity association kube-system/aws-load-balancer-controller. No static access keys.
- ALB annotations internet-facing,target-type ip,backend HTTP,listeners HTTP80+HTTPS443,ssl-redirect443,certificate-arn mandatory,inbound-cidrs mandatory nonempty operator allowlist,ip healthcheck /readyz. Controller is granted broad resource-management permissions required by official policy; target app uses only its Pod Identity roles.
- NetworkPolicy admits application port only from load-balancer nodes in public subnets10.42.0.0/24,.1.0/24,.2.0/24 when allowLoadBalancerIngress=true; other internet addresses cannot directly reach Pods. ALB target-typeip sends HTTP to Pod port inside VPC (TLS terminates at ALB),ALB ingress restricted to our source IP and app requires auth.
- Temporary verification cert is self-signed,RSA2048 SHA256,SAN DNS:atlas.local. Imported into ACM locally without committing key/cert. CLI verifies using explicit --cacert and --resolve atlas.local:443:<ALB-IP>; browser will not trust it automatically. No Route53 hosted zone/domain/public trusted certificate is configured or purchased.
- AppProject allows only namespaced networking.k8s.io Ingress additionally. All routes protected by app auth; ALB listener redirects plain HTTP before credentials should flow. HTTPS ingress is temporary and destroyed after test.

## Live test and cleanup

Approval-gated plan is in docs/resilience.md. Evidence will record ALB hostname/DNS, imported ACM certificate ARN (non-secret),listener rules,unauthenticated401,authenticated200 HTTPS through ALB,UI assets/API creation,then all controllers/ALB/ACM cert removed. Account setup must delete imported temp cert and Helm releases then guarded Terraform destroy retaining exact19 free resources. Final Billing requested from learner; not assumed.

## Limits / not production identity

- Basic auth is single shared operator credential with no MFA,account recovery,role segregation or self-service password rotation. Password changes in Secrets Manager require Pod restart to reload; no leak beyond generated state/secret. Prefer enterprise SSO/OIDC and short-lived sessions before real users.
- No custom domain,DNS,publicly trusted CA,WAF rate limiting,DDoS Shield Advanced,or CDN. Source allowlist is tied to operator IP and must be updated if it changes; self-signed cert unsuitable for production clients.
- No server-side pagination/search; list endpoints return all incidents. Frontend expiry/public release not part of this disposable project.
