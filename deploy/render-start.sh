#!/bin/sh
set -eu

: "${RENDER_EXTERNAL_URL:?Render must provide the public service URL}"
export PUBLIC_ORIGIN="${RENDER_EXTERNAL_URL%/}"
export CORS_ORIGINS="[\"${PUBLIC_ORIGIN}\"]"

case "${DATABASE_URL:-}" in
  postgres://*) export DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgres://}" ;;
  postgresql://*) export DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgresql://}" ;;
esac

cd /app
python backend/scripts/init_db.py
exec python -m uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-10000}" \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips='*' \
  --no-access-log \
  --timeout-graceful-shutdown 25 \
  --limit-concurrency 32
