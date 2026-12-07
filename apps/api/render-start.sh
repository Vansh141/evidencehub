#!/bin/sh
# Start command for the public demo on Render (see render.yaml).
# Migrations and the demo-user seed are quick and run first; the sample documents are
# loaded by the API process itself after it starts (BOOTSTRAP_DEMO_DATA=true).
set -e
python -m evidencehub.cli migrate
python -m evidencehub.cli seed
exec uvicorn evidencehub.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips='*'
