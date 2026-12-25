# Atlas VPS demo deployment

This is the persistent demonstration deployment on the existing Tailscale/public-facing Linux VPS. It runs the same Atlas application image source as `main`, but uses Docker Compose and local PostgreSQL instead of the AWS reference architecture (EKS, RDS, ALB, Pod Identity, Secrets Manager).

- Public console: <https://atlas.srv1971066.hstgr.cloud/ui>
- DNS name: `atlas.srv1971066.hstgr.cloud`
- Existing host-mode Traefik terminates HTTPS. GET/HEAD/OPTIONS reads of the UI and API are public and read-only.
- Every write method and the admin-session probe require bcrypt Basic Auth at Traefik. The UI exposes **Admin sign in** and keeps the Basic token in tab-scoped `sessionStorage`.
- The app container does not publish a host port. Its only browser route is the Traefik routers.
- PostgreSQL is private to the Compose backend network, with a persistent named volume.
- `postgres` is the database owner/superuser and exists only for bootstrap.
- Runtime requests use the restricted PostgreSQL role `atlas_runtime`; the app runs with startup migrations disabled.
- This VPS demo is not the AWS architecture and does not claim RDS Multi-AZ failover on a single VPS.

## Layout

```text
Browser
  │ HTTPS; public read-only GET/HEAD/OPTIONS
  │ Basic Auth required for writes and /api/v1/admin/session
  ▼
Existing host-mode Traefik (ports 80/443, Let's Encrypt)
  ▼
atlas app (non-root, read-only root filesystem, bounded pool)
  │ atlas_backend internal bridge, TLS preferred/local container link
  ▼
postgres:17.7-alpine → atlas_pgdata volume

one-shot migrate service → bootstrap_runtime.py
  ├─ applies the same tested migrations through PostgresStore
  └─ provisions/reconciles atlas_runtime with least-privilege grants
```

Compose project and networks/volume are isolated with the top-level name `atlas`: `atlas_backend`, `atlas_edge`, and `atlas_pgdata`. Nothing in the existing Traefik configuration needs to be restarted.

## Secrets and environment

On the VPS, use a private checkout such as `/home/deployer/atlas-k8s-platform`. The host directory must be writable by the deployer. The `.env` file is ignored by git and must be mode 0600.

```bash
cd /home/deployer/atlas-k8s-platform/deploy/vps
umask 077
cp env.example .env
# Generate independent URL-safe values (hex is alphanumeric, so no DSN escaping):
printf 'POSTGRES_ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 32)"
printf 'ATLAS_RUNTIME_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)"
```

Generate a bcrypt entry for the admin password used by the UI sign-in dialog and API write requests without putting the password in shell history. The following reads it interactively via the official httpd image:

```bash
read -rsp 'Operator password: ' ATLAS_OPERATOR_PASSWORD; echo
ATLAS_BASIC_AUTH_HASH=$(printf '%s\n' "$ATLAS_OPERATOR_PASSWORD" | docker run --rm -i httpd:2.4-alpine sh -c 'htpasswd -niB atlas')
unset ATLAS_OPERATOR_PASSWORD
```

Put the two database passwords and this htpasswd line (single-quoted because bcrypt has dollar signs) into `.env`. Never commit that file. To rotate the admin password, repeat the bcrypt step and recreate only the app container with `docker compose up -d --force-recreate app`; existing browser sessions then need to sign in again. Do not place the plaintext operator password in Compose or Traefik labels.

Check rendered interpolation without printing secrets:

```bash
docker compose config --quiet
```

## First deploy and upgrades

```bash
cd /home/deployer/atlas-k8s-platform/deploy/vps
docker compose build app
docker compose up -d
docker compose ps
```

The `migrate` service must exit successfully before the app starts. The app image is built natively for linux/amd64 on the VPS; this is distinct from the verified AWS ARM64 image.

After a new `main` commit with a new app version, update the image tag/args in `docker-compose.yml`, pull the checkout, run `docker compose build app` and `docker compose up -d`. A new image version is needed for upgrades rather than relying only on a moving tag.

The migration service is idempotent. The database volume survives `docker compose down`; never pass `-v` unless intentionally destroying the demo data.

## Demo data and verification

```bash
read -rsp 'Operator password: ' ATLAS_DEMO_PASSWORD; echo
ATLAS_DEMO_PASSWORD="$ATLAS_DEMO_PASSWORD" python3 seed_demo.py
unset ATLAS_DEMO_PASSWORD
```

The seeder is idempotent, sends authenticated HTTPS requests through Traefik, and creates 5 services and 7 incidents with 19 timeline entries including open and resolved incidents. It contains no credentials.

```bash
# Public read-only page must be 200 without credentials.
curl -sS -o /dev/null -w 'public_ui=%{http_code}\n' https://atlas.srv1971066.hstgr.cloud/ui
# An anonymous write must be rejected at the proxy with 401.
curl -sS -o /dev/null -w 'anonymous_write=%{http_code}\n' -X POST \
  -H 'Content-Type: application/json' \
  -d '{"id":"should-fail","name":"Should not be created"}' \
  https://atlas.srv1971066.hstgr.cloud/api/v1/services
# The demo seeder sends authenticated writes using the admin password from a private prompt.
# Check the host-side service state and persistence after app/container restart.
docker compose ps
docker compose logs --tail=30 app migrate
```

Traefik should issue a publicly trusted Let's Encrypt certificate for the host. Check that `https://atlas.srv1971066.hstgr.cloud/ui` opens without credentials, the top bar says **Read-only demo**, the create/update controls are hidden, and the **Admin sign in** dialog enables write controls only after valid credentials.

## Backup and restore

Create a custom-format logical backup without printing secrets. The output directory should be private to the deployer and is not tracked.

```bash
mkdir -p /home/deployer/atlas-backups
chmod 700 /home/deployer/atlas-backups
docker compose exec -T postgres pg_dump -U atlas_admin -d atlas --format=custom \
  > "/home/deployer/atlas-backups/atlas-$(date +%Y%m%d-%H%M%S).dump"
chmod 600 /home/deployer/atlas-backups/*.dump
```

Restore into an empty database using the same Postgres version, then run the migration one-shot again so role grants are reconciled. Keep backups outside the repository and test restores periodically.

## Operational boundaries

- Single VPS means single-node risk; PostgreSQL container restart preserves data, but host loss is not high availability. Keep off-host backups.
- This demo sends traffic from Traefik to the app over a private Docker bridge. `sslmode=prefer` protects the app→PostgreSQL hop when the server supports it and otherwise falls back to the internal bridge; the AWS design enforces TLS with `sslmode=require`.
- Traefik's router split protects every write and the admin-session probe with bcrypt Basic Auth while GET/HEAD/OPTIONS reads remain public. The app's native auth adapter currently reads AWS Secrets Manager and is disabled in this VPS profile; the app port is not published. UI read-only behavior is a usability control, not the security boundary — the proxy rule is.
- The VPS runs many unrelated services. Use only the isolated `atlas` project, never restart Traefik or change another service's labels/network to fix Atlas.
- The AWS Terraform remains the production-style reference architecture. Do not apply it to the VPS.