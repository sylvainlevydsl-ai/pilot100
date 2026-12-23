#!/bin/sh
# Dispatches to one of the three deployable roles based on $SERVICE_ROLE,
# so a single Railway-built image serves all three services (set
# SERVICE_ROLE as a per-service env var in Railway, not baked into the
# image — see docs/DEPLOY_RAILWAY.md).
set -e

case "$SERVICE_ROLE" in
  collect)
    exec python -m worker.runner collect
    ;;
  analyse)
    exec python -m worker.runner analyse
    ;;
  dashboard)
    exec python -m cli.dashboard
    ;;
  *)
    echo "SERVICE_ROLE must be one of: collect, analyse, dashboard (got: '$SERVICE_ROLE')" >&2
    exit 1
    ;;
esac
