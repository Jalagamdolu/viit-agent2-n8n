#!/usr/bin/env bash
# Load the public demo database (Supabase) from THIS machine, using a temporary local n8n
# container with the deploy settings: runs n8n's migrations, imports every workflow (built with
# the public URL), creates the credentials from .env, publishes the same workflows that are
# published locally, and checks the required list (same guard as scripts/safe_import.sh).
# Secrets go container-side via a temp env file that is deleted at the end; nothing is printed.
#   bash scripts/deploy/bootstrap.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/../.."
C=viit-n8n-deploy
TMP=$(cygpath -m "$(mktemp -d)")  # Windows-style path: usable by bash, python and docker
cleanup() { docker rm -f "$C" >/dev/null 2>&1 || true; rm -rf "$TMP"; }
trap cleanup EXIT

python - "$TMP/n8n.env" <<'EOF'
import re, sys
e = dict(re.findall(r"(?m)^([A-Z0-9_]+)=(.*)$", open(".env.deploy", encoding="utf-8").read()))
for k in ("SUPABASE_DB_HOST", "SUPABASE_DB_PORT", "N8N_DB_USER", "N8N_DB_PASSWORD", "N8N_ENCRYPTION_KEY", "PUBLIC_BASE_URL"):
    if not e.get(k, "").strip():
        raise SystemExit("missing in .env.deploy: " + k)
out = {"DB_TYPE": "postgresdb", "DB_POSTGRESDB_HOST": e["SUPABASE_DB_HOST"], "DB_POSTGRESDB_PORT": e["SUPABASE_DB_PORT"],
       "DB_POSTGRESDB_DATABASE": e.get("SUPABASE_DB_NAME") or "postgres", "DB_POSTGRESDB_USER": e["N8N_DB_USER"],
       "DB_POSTGRESDB_PASSWORD": e["N8N_DB_PASSWORD"], "DB_POSTGRESDB_SCHEMA": "n8n",
       "DB_POSTGRESDB_SSL_ENABLED": "true", "DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED": "false",
       "N8N_ENCRYPTION_KEY": e["N8N_ENCRYPTION_KEY"], "GENERIC_TIMEZONE": "Asia/Kolkata", "TZ": "Asia/Kolkata",
       "N8N_DIAGNOSTICS_ENABLED": "false", "WEBHOOK_URL": e["PUBLIC_BASE_URL"].strip() + "/"}
open(sys.argv[1], "w", encoding="utf-8").write("".join(f"{k}={v.strip()}\n" for k, v in out.items()))
print("base url:", e["PUBLIC_BASE_URL"].strip())
EOF

# Workflows built with the public URL into a temp folder; the committed JSON stays on localhost.
BASE=$(grep -E '^PUBLIC_BASE_URL=' .env.deploy | cut -d= -f2- | tr -d '\r')
mkdir -p "$TMP/wf"
# (S1 is not rebuilt: it takes the Drive folder ids as arguments and has no form links.)
(cd build && export PUBLIC_BASE_URL="$BASE" && python build_all.py hod@example.edu >/dev/null \
  && python wf_s2.py >/dev/null && python wf_s2doc.py >/dev/null)
for f in workflows/*.json; do case "$(basename "$f")" in _*) ;; *) cp "$f" "$TMP/wf/";; esac; done
(cd build && python build_all.py hod@example.edu >/dev/null && python wf_s2.py >/dev/null \
  && python wf_s2doc.py >/dev/null)
git diff --quiet -- workflows || { echo "committed workflow JSON changed by the rebuild; stopping"; exit 1; }
grep -l "localhost:5678" "$TMP"/wf/*.json | grep -vE 'n8n-export' && { echo "localhost link left in deploy build"; exit 1; } || true

docker run -d --name "$C" --env-file "$TMP/n8n.env" -v "$(cygpath -w "$TMP/wf" 2>/dev/null || echo "$TMP/wf"):/deploy:ro" \
  --entrypoint sh n8nio/n8n:3.4.1 -c 'sleep infinity' >/dev/null
docker exec "$C" n8n import:workflow --separate --input=/deploy 2>&1 | grep -E "mport|rror" | tail -2

N8N_CONTAINER=$C python build/import_ai_creds.py
N8N_CONTAINER=$C python build/import_google_creds.py
python - "$TMP/hook.json" <<'EOF'
import json, re, sys
e = dict(re.findall(r"(?m)^([A-Z0-9_]+)=(.*)$", open(".env", encoding="utf-8").read()))
json.dump([{"id": "viitCredS1Hook01", "name": "VIIT S1 webhook token", "type": "httpHeaderAuth",
            "data": {"name": "X-VIIT-Token", "value": e["S1_WEBHOOK_TOKEN"].strip()}}], open(sys.argv[1], "w"))
EOF
docker cp "$TMP/hook.json" "$C:/home/node/hook.json" && rm -f "$TMP/hook.json"
docker exec "$C" sh -c 'n8n import:credentials --input=/home/node/hook.json 2>&1 | grep -i mport | tail -1; rm -f /home/node/hook.json'

# Publish what is published locally (M1-M4 + approvals, shared subs, agent + tools, S2b/S2c).
for id in $(docker exec viit-n8n n8n list:workflow --active=true 2>/dev/null | cut -d'|' -f1 | tr -d '\r'); do
  docker exec "$C" n8n publish:workflow --id="$id" >/dev/null 2>&1 || echo "publish failed: $id"
done
ACTIVE=$(docker exec "$C" n8n list:workflow --active=true 2>/dev/null | cut -d'|' -f1)
bad=0
for R in $(grep -vE '^[[:space:]]*(#|$)' scripts/required_published.txt | tr -d '\r'); do
  echo "$ACTIVE" | grep -qx "$R" || { echo "NOT PUBLISHED: $R"; bad=1; }
done
echo "published: $(echo "$ACTIVE" | grep -c .)"
[ $bad -eq 0 ] && echo "required published workflows: all OK" || { echo "ERROR: required workflows unpublished"; exit 2; }
