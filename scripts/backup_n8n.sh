#!/usr/bin/env bash
# Back up the n8n Docker volume (workflows, credentials, execution history) to a dated folder
# OUTSIDE the container. n8n is stopped during the copy so SQLite is consistent, then restarted.
# Never deletes anything. Restore needs the same N8N_ENCRYPTION_KEY (kept in this repo's .env,
# not copied here).
#   scripts/backup_n8n.sh [backup_root]      default: D:/backups/viit-n8n
set -euo pipefail
export MSYS_NO_PATHCONV=1
VOLUME=viit-nocode_n8n_data
CONTAINER=viit-n8n
ROOT="${1:-D:/backups/viit-n8n}"
TS=$(date +%Y%m%d-%H%M%S)
OUT="$ROOT/$TS"
mkdir -p "$OUT"

echo "stopping $CONTAINER"
docker stop "$CONTAINER" >/dev/null
trap 'docker start "$CONTAINER" >/dev/null' EXIT   # always start again, even on error

docker run --rm -v "$VOLUME":/data:ro -v "$OUT":/backup alpine:3.20 \
  sh -c 'cd /data && tar czf /backup/n8n_data.tar.gz . && sha256sum /backup/n8n_data.tar.gz > /backup/SHA256SUMS && tar tzf /backup/n8n_data.tar.gz | wc -l > /backup/file_count'

docker start "$CONTAINER" >/dev/null
trap - EXIT
for _ in $(seq 1 60); do curl -s http://127.0.0.1:5678/healthz | grep -q ok && break; sleep 3; done

{
  echo "created: $TS"
  echo "volume: $VOLUME"
  echo "n8n image: $(docker inspect -f '{{.Config.Image}}' "$CONTAINER")"
  echo "repo commit: $(git -C "$(dirname "$0")/.." rev-parse --short HEAD)"
  echo "files in archive: $(cat "$OUT/file_count")"
  echo "restore: docker compose down; docker run --rm -v $VOLUME:/data -v <this folder>:/backup alpine:3.20 sh -c 'cd /data && tar xzf /backup/n8n_data.tar.gz'; docker compose up -d"
  echo "note: needs the same N8N_ENCRYPTION_KEY as .env at backup time"
} > "$OUT/MANIFEST.txt"
echo "backup: $OUT"
