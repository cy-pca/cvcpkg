# cvcpkg-server Deployment Guide

Production deployment of the cvcpkg package server.

## Architecture

```
Internet ──▶ Apache2/Nginx (TLS) ──▶ cvcpkg-server:8420 ──▶ PostgreSQL:5432
               (reverse proxy)          (FastAPI+uvicorn)      (persistent data)
```

All three tiers run on the same host in the default Docker Compose setup.
TLS is terminated at the reverse proxy (Apache2 with Let's Encrypt or Nginx
with certbot).

## Prerequisites

- Docker Engine ≥ 24.0 and Docker Compose v2
- A domain name with DNS pointing to the host (e.g. `cvcpkg.org`)
- A TLS-terminating reverse proxy (Apache2+LE or Nginx+certbot)

## Quick Deploy

```bash
# from the repo root

# 1. Create environment file
cp .env.production.example .env.production
$EDITOR .env.production        # Set POSTGRES_PASSWORD, CORS origins, etc.

# 2. Build and start
./scripts/run-production.sh --build
./scripts/run-production.sh --detach

# 3. Bootstrap admin token
./scripts/run-production.sh --token-create bootstrap-admin admin
# Save the printed token securely.

# 4. Verify
curl http://localhost:8420/healthz
```

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `POSTGRES_USER` | `cvcpkg` | PostgreSQL user |
| `POSTGRES_PASSWORD` | — | **Required.** Database password |
| `POSTGRES_DB` | `cvcpkg` | Database name |
| `POSTGRES_PORT` | `5432` | PostgreSQL port |
| `BACKEND_PORT` | `8420` | Backend listen port |
| `REQUIRE_AUTH_READS` | *(empty)* | Set `1` to require tokens for reads |
| `CVCPKG_RELEASE` | `dev` | Release tag for OCI labels |
| `TIMEZONE` | `UTC` | Container timezone |
| `CVCPKG_MAX_UPLOAD_BYTES` | `4294967296` | Max bundle upload size (4 GiB). Accepts `8GB`/`512MB`; same as `cvcpkg-server run --max-upload-bytes`. |
| `CVCPKG_RATE_LIMIT_RPM` | `300` | Rate limit: requests/min per client IP on write endpoints (publish, upload, register, telemetry); `0` disables. `docker-compose.production.yml` passes the same `300` default. |
| `CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES` | `100GiB` | Cap on the total size of all non-yanked bundles; a publish past it gets 413. `0` = unlimited. Accepts `250GB`. Yanked bundles still use disk until nuked, so size the disk above the cap. A value an admin stores with `cvcpkg server settings set` wins over this. |
| `CVCPKG_ORG_STORAGE_LIMIT_BYTES` | `10GiB` | Storage quota given to each new organization. Accepts `50GB`. A value an admin stores with `cvcpkg server settings set` wins over this. |
| `CVCPKG_YANK_RETENTION_DAYS` | `0` | Purge a yanked bundle's row and archive this many days after its yank; `0` never purges. Goes by yank age, not by use. |
| `CVCPKG_YANK_GC_INTERVAL` | `21600` | Seconds between yank-retention GC runs. |
| `CVCPKG_CORS_ORIGINS` | *(empty)* | Comma-separated allowed CORS origins, for every endpoint and with `Authorization`. Any origin may already GET or HEAD the public reads (`/v1/catalog`, `/v1/packages...`, `/v1/download/...`) and the OAuth metadata (`/.well-known/...`) without credentials. A browser page that signs in (cypkg's, `https://cy-pca.github.io`) must be listed: it calls the token endpoint and the API with `fetch`. |
| `CVCPKG_LOG_JSON` | *(empty)* | Set `1` for structured JSON logs |
| `CVCPKG_OIDC_ISSUER` | *(empty)* | OIDC provider, e.g. `https://tx.wtf`. **All four of ISSUER/CLIENT_ID/CLIENT_SECRET/REDIRECT_URL must be set together**; with any missing, `/admin/oidc/login` answers 404 and the dashboard keeps bearer-token login. |
| `CVCPKG_OIDC_CLIENT_ID` | *(empty)* | Relying-party client id issued by the provider |
| `CVCPKG_OIDC_CLIENT_SECRET` | *(empty)* | Client secret — set it in `.env.production`, never in the compose file |
| `CVCPKG_OIDC_REDIRECT_URL` | *(empty)* | Must byte-match a URI registered with the provider, e.g. `https://cvcpkg.org/admin/oidc/callback` |
| `CVCPKG_OIDC_SCOPES` | `openid email profile` | Add `groups` to receive the group claim |
| `CVCPKG_OIDC_GROUPS_CLAIM` | `groups` | Claim holding the user's groups |
| `CVCPKG_OIDC_ADMIN_GROUPS` | *(empty)* | Comma-separated groups granted `admin` |
| `CVCPKG_OIDC_PUBLISHER_GROUPS` | *(empty)* | Comma-separated groups granted `publisher` |
| `CVCPKG_OIDC_READER_GROUPS` | *(empty)* | Comma-separated groups granted `reader` |
| `CVCPKG_OIDC_ADMIN_EMAILS` | *(empty)* | Emails granted `admin`, for providers that emit no groups |
| `CVCPKG_OIDC_DEFAULT_ROLE` | *(empty)* | Role for a user who authenticates but matches no group. Empty refuses the login; `reader` gives them a named identity an org owner can add to a private org by handle. `admin` is refused at startup. |
| `CVCPKG_COOKIE_SECURE` | `1` | Session cookies carry `Secure`. Set `0` only for a deployment genuinely reached over plain http. |
| `CVCPKG_SESSION_TTL_SECONDS` | `28800` | Admin session lifetime (8h) |

> **The group map is a security boundary.** The server **refuses to start** if
> `CVCPKG_OIDC_ADMIN_GROUPS` or `CVCPKG_OIDC_PUBLISHER_GROUPS` names a group
> every account on the provider already holds (`user`, `users`, `everyone`,
> `authenticated`) — that would make "can sign up on the IdP" equivalent to
> holding the role, and it would look healthy until someone tried it. Create
> dedicated groups (`cvcpkg-admin`, `cvcpkg-publisher`, `cvcpkg-reader`).

Register the relying party with the provider first. For a tx.wtf issuer:

```bash
txwtf register-oidc-client --name "cvcpkg.org" \
    --redirect-uri https://cvcpkg.org/admin/oidc/callback \
    --scopes "openid profile email groups"
```

It prints the `client_id`, and the `client_secret` **once**. Verify with:

```bash
curl -o /dev/null -w '%{http_code}\n' https://cvcpkg.org/admin/oidc/login
```

`404` means OIDC is still dormant; `303` means it is live and redirecting to
the provider.

### Server branding

The landing pages can be re-branded without code changes:

| Variable | Default | Description |
|---|---|---|
| `CVCPKG_SITE_TITLE` | `cvcpkg` | Site name — page `<title>` and hero heading |
| `CVCPKG_SITE_TAGLINE` | `Package Archive` | Appended to the page title (`cvcpkg — Package Archive`) |
| `CVCPKG_SITE_HERO` | *(built-in blurb)* | Hero paragraph on the landing page |
| `CVCPKG_SITE_URL` | `https://cvcpkg.org` | Public origin of the site: used in social-preview (Open Graph / Twitter) image URLs and the install commands shown on the site, and baked into the served installers as the registry they install from (see [Installer](#installer-installsh-installps1)) |
| `CVCPKG_SITE_LOGO` | *(bundled gears logo)* | Favicon and social image: an `http(s)://` URL (linked directly) or a path to a local image file (png/svg/ico/jpg/gif/webp, served by the backend). Missing or unreadable files fall back to the bundled logo |
| `CVCPKG_GITHUB_REPO` | `cy-pca/cvcpkg` | `owner/repo` slug behind the GitHub links in the navbar and footer, and whose releases the served installers fall back to |

`docker-compose.production.yml` does not forward these, so for Compose
deployments add the ones you set to the `backend` service's `environment:`
block (they are read by the server process, not baked at build time).

### Installer (`/install.sh`, `/install.ps1`)

The server serves the one-line installers
(`curl -fsSL <site>/install.sh | sh`, `irm <site>/install.ps1 | iex`) with
this deployment's `CVCPKG_SITE_URL` and `CVCPKG_GITHUB_REPO` baked in. Each
asks this registry for the newest stable, unscoped (no org) `release` bundle
of the package **`cvcpkg`** for the caller's platform and arch
(`GET /v1/packages/cvcpkg/latest`), checks its recorded sha256, and installs
the `bin/cvcpkg` (Windows: `bin\cvcpkg.exe`) inside it. So to hand your users
your own build, publish a `cvcpkg` package per platform whose archive holds
that self-contained executable.

Only when there is no such bundle for the caller's platform (or pinned
version) do the installers fall back to the standalone binaries attached to
the GitHub releases of `CVCPKG_GITHUB_REPO`. A fork that leaves
`CVCPKG_SITE_URL` at its default hands out installers pointing at
cvcpkg.org, so set it to the fork's public origin.

## TLS Configuration

The backend container binds to `127.0.0.1:8420`. Configure your reverse
proxy to terminate TLS and proxy to `localhost:8420`.

The proxy must also **forward WebSocket upgrades**.  Builders hold a
WebSocket open to `/v1/builders/{id}/ws` for job dispatch, force-cancel and
`builder.update` pushes.  A proxy that does not pass the `Upgrade` handshake
through hands the backend a plain `GET` on a WebSocket-only route, which
answers `404` — builders then fall back to HTTP long-poll, and
`POST /v1/admin/update-builders` (run by every production deploy) reaches no
builder at all.  The `/activity` and `/builders` pages also update over a
WebSocket, `/v1/live/ws`; without upgrades they fall back to polling.  Both
snippets below forward upgrades on every path; the check after them confirms
it.

### Apache2 (with Let's Encrypt)

Apache **2.4.47 or newer** tunnels WebSockets through `mod_proxy_http`
itself with `upgrade=websocket` on the worker (`apache2 -v` shows the
version):

```apache
<VirtualHost *:443>
    ServerName pkg.example.com
    SSLEngine on
    SSLCertificateFile    /etc/letsencrypt/live/pkg.example.com/fullchain.pem
    SSLCertificateKeyFile /etc/letsencrypt/live/pkg.example.com/privkey.pem

    ProxyPreserveHost On
    # upgrade=websocket: tunnel the builder WebSocket (/v1/builders/{id}/ws)
    # and the pages' live updates (/v1/live/ws).
    # retry=0: after a failed connect (the backend restarting in a deploy),
    # try it again on the next request instead of answering 503 for 60s more.
    ProxyPass / http://127.0.0.1:8420/ upgrade=websocket retry=0
    ProxyPassReverse / http://127.0.0.1:8420/

    Header always set Strict-Transport-Security "max-age=63072000"
</VirtualHost>
```

On an older Apache, enable `mod_proxy_wstunnel` and `mod_rewrite`
(`a2enmod proxy_wstunnel rewrite`) and route upgrade requests to a `ws://`
backend ahead of the plain `ProxyPass`:

```apache
    RewriteEngine on
    RewriteCond %{HTTP:Upgrade} websocket [NC]
    RewriteCond %{HTTP:Connection} upgrade [NC]
    RewriteRule ^/(.*) ws://127.0.0.1:8420/$1 [P,L]

    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:8420/ retry=0
    ProxyPassReverse / http://127.0.0.1:8420/
```

Run `apache2ctl configtest` before `systemctl reload apache2`: a vhost that
fails the test takes every site on the server down at the next restart.

### Nginx

```nginx
# Forward the client's Upgrade intent; plain requests keep a normal
# keep-alive Connection header.
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 443 ssl;
    server_name pkg.example.com;

    ssl_certificate     /etc/letsencrypt/live/pkg.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/pkg.example.com/privkey.pem;

    client_max_body_size 512M;

    location / {
        proxy_pass http://127.0.0.1:8420;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # WebSocket upgrade for the builder socket (/v1/builders/{id}/ws).
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        # A builder socket is idle between heartbeats; do not let nginx's
        # default 60s read timeout cut it.
        proxy_read_timeout 3600s;
    }
}
```

### Checking the WebSocket route

Send an RFC 6455 handshake with no token through the public URL:

```bash
curl --http1.1 -sS -o /dev/null -w '%{http_code}\n' --max-time 15 \
  -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
  -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' \
  https://pkg.example.com/v1/builders/0/ws
```

`403` (or `401`) is correct: the handshake reached the WebSocket route,
which refuses it for the missing token.  `404` means the upgrade never
reached it — the proxy is not forwarding upgrades, or the server image has
no WebSocket library (`websockets`; it is part of the `server` and
`production` extras).  The production deploy (cy-pca/ops `cvcpkg-deploy.yml`)
runs this check after every deploy.

## Database Migrations

Schema changes are managed with Alembic:

```bash
# Check current migration version
CVCPKG_DATABASE_URL=postgresql+asyncpg://... cvcpkg-server migrate current

# Apply all pending migrations
CVCPKG_DATABASE_URL=postgresql+asyncpg://... cvcpkg-server migrate upgrade head

# Rollback one migration
CVCPKG_DATABASE_URL=postgresql+asyncpg://... cvcpkg-server migrate downgrade -1

# Show history
CVCPKG_DATABASE_URL=postgresql+asyncpg://... cvcpkg-server migrate history
```

For Docker Compose deployments, run inside the container:

```bash
docker compose -f docker-compose.production.yml exec backend \
    cvcpkg-server migrate upgrade head
```

## Backups

### Manual Backup

```bash
./scripts/run-production.sh --backup
# Creates: backups/cvcpkg-20260525T120000Z.sql.gz
```

### Manual Restore

```bash
./scripts/run-production.sh --restore backups/cvcpkg-20260525T120000Z.sql.gz
```

### Automated Backups

Add a cron job:

```cron
0 3 * * * cd /path/to/cvcpkg && ./scripts/run-production.sh --backup
0 4 * * 0 find /path/to/cvcpkg/backups -name '*.gz' -mtime +30 -delete
```

## Monitoring

### Health Check

```bash
curl https://pkg.example.com/healthz
```

Returns JSON with `version`, `storage_scheme`, `packages_count`, `uptime_seconds`.

### Prometheus Metrics

Scrape `https://pkg.example.com/metrics` for:

- `cvcpkg_up` — always 1 if the server is running
- `cvcpkg_uptime_seconds` — process uptime
- `cvcpkg_packages_total` — published package count
- `cvcpkg_requests_total` — total HTTP requests
- `cvcpkg_requests_by_method{method="GET|POST|DELETE"}` — by HTTP method
- `cvcpkg_responses{status="2xx|4xx|5xx"}` — by response class
- `cvcpkg_publishes_total` — successful publish count
- `cvcpkg_bytes_uploaded_total` — total bytes uploaded

### Prometheus scrape config

```yaml
scrape_configs:
  - job_name: cvcpkg
    static_configs:
      - targets: ['pkg.example.com:443']
    scheme: https
```

## Updating

```bash
# from the repo root
git pull
./scripts/run-production.sh --build
./scripts/run-production.sh --down
./scripts/run-production.sh --detach
```

## Security Checklist

- [ ] `POSTGRES_PASSWORD` is a strong random value (≥32 chars)
- [ ] TLS is configured with a valid certificate
- [ ] Backend is only accessible via `127.0.0.1` (not exposed externally)
- [ ] `CVCPKG_CORS_ORIGINS` is set to your frontend domain (or empty)
- [ ] Rate limiting is enabled (`CVCPKG_RATE_LIMIT_RPM`)
- [ ] Upload size limit is appropriate for your bundles
- [ ] Admin token is stored securely
- [ ] Automated backups are configured
- [ ] Firewall blocks direct access to ports 5432, 8420 from the internet
