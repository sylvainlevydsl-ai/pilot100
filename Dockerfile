# One image, three roles (collect / analyse / dashboard) selected at
# runtime by $SERVICE_ROLE — see docker-entrypoint.sh. Deployed as three
# separate Railway services from the same image/repo, each with its own
# start command override, OR relying on $SERVICE_ROLE per service — see
# docs/DEPLOY_RAILWAY.md for the exact steps (Railway project creation,
# env vars, pgvector-enabled Postgres) which must be done by Sylvain
# himself, never from inside a Claude session.
FROM python:3.11-slim

WORKDIR /app

# psycopg[binary] needs libpq at runtime on slim images; build tools kept
# minimal since psycopg's binary wheel avoids compiling against libpq.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY . .

RUN pip install --no-cache-dir .

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
