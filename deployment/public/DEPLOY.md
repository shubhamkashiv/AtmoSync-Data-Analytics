# Public AtmoSync dashboard deployment

This runbook deploys the single Snowflake dashboard on one Linux cloud VM. It
publishes a public HTTPS endpoint but keeps Superset sign-in required. It does
not create cloud resources or change the current localhost-only deployment.

This is a small-team demo setup, not a highly available production platform.
Superset's Docker Compose quickstart is intended for development and sandbox
use; a larger production service should move metadata storage to managed
PostgreSQL and Redis and use the organization's identity provider, monitoring,
backups, and WAF. See the [Superset production security
guide](https://superset.apache.org/docs/security/securing_superset/) and
[Docker Compose merge
guide](https://docs.docker.com/reference/compose-file/merge/).

## 1. Prepare the host and DNS

Create a Linux LTS VM with a static public IPv4 address. Choose a DNS name you
control, such as `analytics.example.org`, and point its A record to that public
IP. Do not publish an AAAA record unless the VM's IPv6 route and firewall are
also configured.

In the cloud firewall and host firewall, allow inbound TCP 80 and 443 and UDP
443 for Caddy. Restrict SSH to your administrator IP. Do not allow public
access to Superset port 8091, PostgreSQL 5432, or Redis 6379. Caddy needs ports
80/443 and working public DNS to obtain and renew certificates automatically.
See [Caddy automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https).

Install Docker Engine and Docker Compose v2.24.4 or newer using Docker's
[official Linux installation instructions](https://docs.docker.com/engine/install/).
The newer Compose version is needed for the `!reset` and `!override` merge tags
used by the public overlay.

## 2. Get the visualization branch

```bash
git clone --branch "Rushi's/visualization-layer" --single-branch \
  https://github.com/shubhamkashiv/AtmoSync-Data-Analytics.git
cd AtmoSync-Data-Analytics
```

## 3. Create the private deployment environment file

```bash
cp deployment/public/env.public.example .env.public
chmod 600 .env.public
openssl rand -hex 32
```

Edit `.env.public` and replace every `REPLACE_WITH_...` value. Use a different
generated value for the metadata database password, Superset secret key, and
admin password; run `openssl rand -hex 32` separately for each one. The secret
key should be unique to this public instance and must remain stable across
restarts. Set `SUPERSET_DOMAIN` to the DNS name from step 1 and set the Superset
admin email. Enter the Snowflake password for the read-only service account and
retain the supplied read-only role and schema. Quote a password containing
whitespace or `#`; use `$$` to represent a literal dollar sign in a Compose env
file. Keep `.env.public` on the VM and out of Git.

## 4. Deploy the stack

After DNS resolves to the VM and the firewall permits Caddy's ports, run:

```bash
bash scripts/deploy-public.sh
```

The script validates the settings without printing secret values, validates the
merged Compose configuration, builds the pinned Superset image, starts Caddy,
Superset, its metadata database and cache, then registers the five read-only
Snowflake views and creates the dashboard. It checks the public HTTPS health
endpoint and prints the dashboard URL when it succeeds:

```text
https://<SUPERSET_DOMAIN>/superset/dashboard/shipment-climate-overview/
```

Caddy stores certificate state in its persistent Docker volume. Keep that volume
and the Superset/PostgreSQL volumes when updating or restarting the stack.

## 5. Add team viewers and verify access

Sign in to the URL using the admin account from `.env.public`. Create individual
team accounts in Superset; assign viewer access (Gamma or a narrower custom
role) to the dashboard and the datasets it uses. Do not share the admin login.
Do not grant the built-in Public role access: this deployment is intended for
named viewers and does not configure anonymous dashboard access. Superset's
[role and dataset permissions](https://superset.apache.org/docs/security/)
control which data each account can see.

Check the dashboard from a private browser window while signed out: Superset
should send the viewer to its login page. Sign in as a Gamma viewer and confirm
they can see the dashboard charts. The user-facing route is:

```text
https://<SUPERSET_DOMAIN>/superset/dashboard/shipment-climate-overview/
```

The dashboard uses aggregate summary views only; its data does not include live
container telemetry, event timestamps, market prices, or reroute recommendations.

## 6. Operations and recovery

Use the same Compose arguments as the deployment script to inspect the stack:

```bash
docker compose -p atmosync-public \
  -f compose.yaml -f compose.public.yaml \
  --env-file .env.public ps

docker compose -p atmosync-public \
  -f compose.yaml -f compose.public.yaml \
  --env-file .env.public logs -f caddy superset
```

Back up the Superset metadata database and named volumes on a schedule, and
store backups encrypted away from the VM. The metadata database contains
encrypted Snowflake connection details; preserve the `SUPERSET_SECRET_KEY`
separately so Superset can decrypt them after recovery. `docker compose down`
stops this project but preserves its data volumes. Do not use `down --volumes`
unless you intend to delete the dashboard, users, and metadata.

The public link is not ready until a domain and cloud VM are provisioned. This
runbook does not turn on public access when it is committed or when the local
dashboard is run.
