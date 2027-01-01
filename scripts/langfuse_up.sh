#!/usr/bin/env bash
# Start a local Langfuse stack with throwaway credentials.
# Secrets are written to deploy/langfuse/.env, which is gitignored.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE_DIR="$ROOT/deploy/langfuse"
ENV_FILE="$COMPOSE_DIR/.env"

if [[ ! -f "$ENV_FILE" ]]; then
  PG="$(openssl rand -hex 16)"
  MINIO="$(openssl rand -hex 16)"
  PUBLIC_KEY="pk-lf-$(openssl rand -hex 16)"
  SECRET_KEY="sk-lf-$(openssl rand -hex 16)"
  USER_PASSWORD="$(openssl rand -hex 12)"
  cat > "$ENV_FILE" <<EOF
NEXTAUTH_URL=http://localhost:3000
DATABASE_URL=postgresql://postgres:${PG}@postgres:5432/postgres
POSTGRES_PASSWORD=${PG}
SALT=$(openssl rand -hex 16)
ENCRYPTION_KEY=$(openssl rand -hex 32)
NEXTAUTH_SECRET=$(openssl rand -hex 32)
CLICKHOUSE_PASSWORD=$(openssl rand -hex 16)
REDIS_AUTH=$(openssl rand -hex 16)
MINIO_ROOT_PASSWORD=${MINIO}
LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_INIT_ORG_ID=local-org
LANGFUSE_INIT_ORG_NAME="Local Org"
LANGFUSE_INIT_PROJECT_ID=local-project
LANGFUSE_INIT_PROJECT_NAME="Local Project"
LANGFUSE_INIT_PROJECT_RETENTION=30
LANGFUSE_INIT_PROJECT_PUBLIC_KEY=${PUBLIC_KEY}
LANGFUSE_INIT_PROJECT_SECRET_KEY=${SECRET_KEY}
LANGFUSE_INIT_USER_EMAIL=local-dev@example.test
LANGFUSE_INIT_USER_NAME="Local Developer"
LANGFUSE_INIT_USER_PASSWORD=${USER_PASSWORD}
TELEMETRY_ENABLED=false
EOF
  echo "Wrote throwaway credentials to deploy/langfuse/.env"
fi

DOCKER=(docker)
if ! docker info >/dev/null 2>&1; then
  DOCKER=(sudo docker)
fi

# Use local images when present so a registry rate limit does not block a restart.
"${DOCKER[@]}" compose -f "$COMPOSE_DIR/docker-compose.yml" --env-file "$ENV_FILE" up -d --pull missing

echo "Waiting for Langfuse health..."
ok=""
for _ in $(seq 1 60); do
  if curl -sf http://localhost:3000/api/public/health >/dev/null; then
    ok=1
    break
  fi
  sleep 5
done
if [[ -z "$ok" ]]; then
  echo "Langfuse did not become healthy. Check: docker compose -f deploy/langfuse/docker-compose.yml logs langfuse-web"
  exit 1
fi
curl -sf http://localhost:3000/api/public/health
echo
echo "Langfuse is up at http://localhost:3000"
echo "Export LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY from deploy/langfuse/.env before running the app."
