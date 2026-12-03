# Public demo image: official n8n (same version as local) + the unit notes M3 reads.
# Build context = repository root. Secrets (DB password, encryption key) are NOT here:
# they are set as Render environment variables by scripts/deploy/render_service.py.
FROM n8nio/n8n:3.4.1

COPY --chown=node:node data/sources /files/data/sources

ENV N8N_PORT=10000 \
    N8N_PROTOCOL=https \
    N8N_PROXY_HOPS=1 \
    GENERIC_TIMEZONE=Asia/Kolkata \
    TZ=Asia/Kolkata \
    DB_TYPE=postgresdb \
    DB_POSTGRESDB_SCHEMA=n8n \
    DB_POSTGRESDB_SSL_ENABLED=true \
    DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED=false \
    N8N_RESTRICT_FILE_ACCESS_TO=/files \
    N8N_DIAGNOSTICS_ENABLED=false \
    N8N_PERSONALIZATION_ENABLED=false \
    N8N_VERSION_NOTIFICATIONS_ENABLED=false \
    N8N_HIRING_BANNER_ENABLED=false \
    EXECUTIONS_DATA_PRUNE=true \
    EXECUTIONS_DATA_MAX_AGE=168 \
    NODE_OPTIONS=--max-old-space-size=384

EXPOSE 10000
