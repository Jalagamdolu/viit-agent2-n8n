#!/usr/bin/env bash
# Import ONLY S1/S2 workflows and the VIIT Agent (+ its tool sub-workflows). Refuses any other id
# (M1-M4 and shared sub-workflows are protected). First import of an id must be explicitly allowed
# with --new; later imports update the same workflow.
#   scripts/safe_import.sh workflows/s1_syllabus.json [--new]
set -euo pipefail
export MSYS_NO_PATHCONV=1
FILE="$1"; NEW="${2:-}"
ID=$(python -c "import json,sys;print(json.load(open(sys.argv[1],encoding='utf-8'))['id'])" "$FILE")
case "$ID" in
  viitS1*|viitS2*|viit79s1*|viit78s2*) ;;
  viit06agentchat0|viit07agentstat0|viit08agentlink0|viit09agents1s20) ;;   # VIIT Agent + its tools
  *) echo "REFUSED: $ID is not an S1/S2 workflow id"; exit 1 ;;
esac
EXISTS=$(docker exec viit-n8n n8n list:workflow 2>/dev/null | cut -d'|' -f1 | grep -cx "$ID" || true)
if [ "$EXISTS" = "0" ] && [ "$NEW" != "--new" ]; then echo "REFUSED: $ID does not exist yet; pass --new"; exit 1; fi
if [ "$EXISTS" != "0" ] && [ "$NEW" = "--new" ]; then echo "REFUSED: $ID already exists"; exit 1; fi
docker cp "$FILE" viit-n8n:/home/node/_import.json >/dev/null
docker exec viit-n8n n8n import:workflow --input=/home/node/_import.json 2>&1 | grep -E "Success|rror" || true
docker exec viit-n8n rm -f /home/node/_import.json
echo "imported $ID ($([ "$EXISTS" = "0" ] && echo new || echo update))"

# An import UNPUBLISHES the imported workflow. Fail loudly if any workflow that must stay published
# (scripts/required_published.txt) is now unpublished.
REQ="$(dirname "$0")/required_published.txt"
if [ -f "$REQ" ]; then
  ACTIVE=$(docker exec viit-n8n n8n list:workflow --active=true 2>/dev/null | cut -d'|' -f1)
  MISSING=""
  for R in $(grep -vE '^[[:space:]]*(#|$)' "$REQ" | tr -d '\r'); do
    echo "$ACTIVE" | grep -qx "$R" || MISSING="$MISSING $R"
  done
  if [ -n "$MISSING" ]; then
    echo "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
    echo "ERROR: required workflow(s) NOT PUBLISHED after import:$MISSING"
    echo "S2 cannot call an unpublished S2b, and S2c's schedule does not run. Fix now:"
    for R in $MISSING; do echo "  docker exec viit-n8n n8n publish:workflow --id=$R"; done
    echo "  docker restart viit-n8n"
    echo "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
    exit 2
  fi
  echo "required published workflows: all OK"
fi
