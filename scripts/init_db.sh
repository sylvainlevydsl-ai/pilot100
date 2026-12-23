#!/usr/bin/env bash
# Loads config/.env (never committed — see .gitignore) and applies the schema.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f config/.env ]; then
  echo "config/.env not found — copy config/.env.example to config/.env and fill in your own values first." >&2
  exit 1
fi

set -o allexport
source config/.env
set +o allexport

python -m cli.pilot100 init-db
