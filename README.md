# Atlas Kubernetes Platform

[![Continuous Integration](https://github.com/pmipheta/atlas-k8s-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pmipheta/atlas-k8s-platform/actions/workflows/ci.yml)

Atlas is a small, cost-controlled cloud platform for tracking service incidents. It is a personal portfolio project built to demonstrate practical AWS, Kubernetes, platform security, GitOps and observability skills.

It is not a commercial production service. The design choices, evidence and remaining limitations are documented explicitly.

## Live VPS demo

**Open the console:** <https://atlas.srv1971066.hstgr.cloud/ui>

The console is **public read-only**: anyone can view incidents and timelines without an account. To register services or create/update incidents, choose **Admin sign in**; every write and the admin session probe require bcrypt Basic Auth at Traefik. Admin credentials stay in the browser tab's session storage and are managed privately by the repository owner. The persistent VPS demo uses Docker Compose, PostgreSQL storage, a restricted runtime database role and existing Traefik TLS. See the [architecture diagrams and deployment profiles](docs/architecture.md) and [VPS operations guide](deploy/vps/README.md). The AWS environment is not kept running; its verified failover evidence remains below.

## What Atlas does

Atlas provides an HTTP API for services, incidents and incident updates. The same application can run with an in-memory store for quick local development or with PostgreSQL for durable shared state.

```text
GitHub repository
       |
       v
  Argo CD  -------- desired state from Git
       |