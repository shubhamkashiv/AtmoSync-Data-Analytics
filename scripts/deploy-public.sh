#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

env_file="$repo_root/.env.public"
example_file="$repo_root/deployment/public/env.public.example"
if [[ ! -f "$env_file" ]]; then
  install -m 600 "$example_file" "$env_file"
  printf 'Created .env.public with placeholders. Edit it, then rerun this script.\n'
  exit 2
fi

python3 "$repo_root/scripts/public_env.py" validate "$env_file"
domain="$(python3 "$repo_root/scripts/public_env.py" domain "$env_file")"
if ! getent ahosts "$domain" >/dev/null 2>&1; then
  printf 'DNS for SUPERSET_DOMAIN does not resolve yet. Set its A record, then rerun.\n' >&2
  exit 2
fi

compose=(
  docker compose
  --project-directory "$repo_root"
  -p atmosync-public
  -f "$repo_root/compose.yaml"
  -f "$repo_root/compose.public.yaml"
  --env-file "$env_file"
)

"${compose[@]}" config --quiet
"${compose[@]}" up -d --build caddy superset-worker superset-worker-beat

python3 "$repo_root/scripts/public_env.py" payload "$env_file" \
  | "${compose[@]}" exec -T superset python /app/atmosync/superset_register.py
"${compose[@]}" exec -T superset python /app/atmosync/create_snowflake_dashboard.py

public_health_url="https://${domain}/health"
for attempt in {1..18}; do
  if curl --fail --silent --output /dev/null "$public_health_url"; then
    printf 'Dashboard: https://%s/superset/dashboard/shipment-climate-overview/\n' "$domain"
    exit 0
  fi
  sleep 5
done

printf 'Superset started, but the HTTPS health check did not pass. Check DNS, firewall ports 80/443, and Caddy logs.\n' >&2
"${compose[@]}" logs --tail 50 caddy superset
exit 1
