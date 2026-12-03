"""Create or update the free Render web service for the public demo (Render REST API).

Reads RENDER_API_KEY and the DB / encryption values from .env.deploy and sends them straight to
Render as environment variables; nothing secret is printed. Prints the service URL and deploy id.
Usage: python scripts/deploy/render_service.py [--deploy]"""
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENVF = ROOT / ".env.deploy"
NAME = "viit-agent2-n8n"
REPO = "https://github.com/Jalagamdolu/viit-agent2-n8n"
API = "https://api.render.com/v1"

env = dict(re.findall(r"(?m)^([A-Z0-9_]+)=(.*)$", ENVF.read_text(encoding="utf-8")))
need = ["RENDER_API_KEY", "SUPABASE_DB_HOST", "SUPABASE_DB_PORT", "SUPABASE_DB_NAME",
        "N8N_DB_USER", "N8N_DB_PASSWORD", "N8N_ENCRYPTION_KEY"]
missing = [k for k in need if not env.get(k, "").strip()]
if missing:
    raise SystemExit("missing in .env.deploy: " + ", ".join(missing))


def call(method: str, path: str, body: object = None) -> object:
    req = urllib.request.Request(API + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + env["RENDER_API_KEY"].strip(),
                                          "Accept": "application/json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            t = r.read().decode()
            return json.loads(t) if t else {}
    except urllib.error.HTTPError as e:  # body has the reason, never our secrets
        raise SystemExit(f"Render API {method} {path}: {e.code} {e.read().decode()[:300]}")


def env_vars(url: str) -> list[dict]:
    host = url.split("://", 1)[-1].rstrip("/")
    v = {"N8N_HOST": host, "N8N_EDITOR_BASE_URL": url + "/", "WEBHOOK_URL": url + "/",
         "DB_POSTGRESDB_HOST": env["SUPABASE_DB_HOST"], "DB_POSTGRESDB_PORT": env["SUPABASE_DB_PORT"],
         "DB_POSTGRESDB_DATABASE": env["SUPABASE_DB_NAME"], "DB_POSTGRESDB_USER": env["N8N_DB_USER"],
         "DB_POSTGRESDB_PASSWORD": env["N8N_DB_PASSWORD"],
         "N8N_ENCRYPTION_KEY": env["N8N_ENCRYPTION_KEY"]}
    return [{"key": k, "value": val.strip()} for k, val in v.items()]


owner = call("GET", "/owners?limit=1")[0]["owner"]["id"]
found = [s["service"] for s in call("GET", f"/services?name={NAME}&limit=5") if s["service"]["name"] == NAME]
if found:
    svc = found[0]
else:
    svc = call("POST", "/services", {
        "type": "web_service", "name": NAME, "ownerId": owner, "repo": REPO, "branch": "main",
        "autoDeploy": "no",
        "serviceDetails": {"runtime": "docker", "plan": "free", "region": "singapore",
                           "healthCheckPath": "/healthz",
                           "envSpecificDetails": {"dockerfilePath": "./deploy/render/Dockerfile",
                                                  "dockerContext": "."}},
        "envVars": env_vars("https://" + NAME + ".onrender.com")})["service"]
url = svc["serviceDetails"]["url"]
call("PUT", f"/services/{svc['id']}/env-vars", env_vars(url))
s = ENVF.read_text(encoding="utf-8")
s = re.sub(r"(?m)^PUBLIC_BASE_URL=.*$", "PUBLIC_BASE_URL=" + url, s)
ENVF.write_text(s, encoding="utf-8")
print("service:", svc["id"], url)
if "--deploy" in sys.argv:
    print("deploy:", call("POST", f"/services/{svc['id']}/deploys", {"clearCache": "do_not_clear"}).get("id"))
