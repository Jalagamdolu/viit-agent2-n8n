"""Create the 5 Google OAuth credentials in n8n from .env (values never printed).
Writes a temp JSON, docker-cp's it, imports, deletes both copies."""
import json, os, re, subprocess, tempfile
CONTAINER = os.environ.get("N8N_CONTAINER", "viit-n8n")  # deploy bootstrap uses its own container
from pathlib import Path

env = {}
for line in Path(__file__).resolve().parents[1].joinpath(".env").read_text(encoding="utf-8").splitlines():
    m = re.match(r"^(GOOGLE_CLIENT_ID|GOOGLE_CLIENT_SECRET)=(.*)$", line.strip())
    if m:
        env[m[1]] = m[2].strip().strip('"').strip("'")
if not env.get("GOOGLE_CLIENT_ID") or not env.get("GOOGLE_CLIENT_SECRET"):
    raise SystemExit("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not set in .env")
base = {"clientId": env["GOOGLE_CLIENT_ID"], "clientSecret": env["GOOGLE_CLIENT_SECRET"]}
creds = [
    ("viitCredSheets01", "VIIT Sheets", "googleSheetsOAuth2Api", {}),
    ("viitCredDocs0001", "VIIT Docs", "googleDocsOAuth2Api", {}),
    ("viitCredDrive001", "VIIT Drive", "googleDriveOAuth2Api", {}),
    ("viitCredGmail001", "VIIT Gmail", "gmailOAuth2", {}),
    ("viitCredForms001", "VIIT Google Forms", "googleOAuth2Api", {
        "scope": "https://www.googleapis.com/auth/forms.body https://www.googleapis.com/auth/drive.file"}),
]
data = [{"id": i, "name": n, "type": t, "data": {**base, **extra}} for i, n, t, extra in creds]
fd, tmp = tempfile.mkstemp(suffix=".json")
try:
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    env_ = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    subprocess.run(["docker", "cp", tmp, CONTAINER + ":/home/node/cred_g.json"], check=True, env=env_,
                   capture_output=True)
    r = subprocess.run(["docker", "exec", CONTAINER, "n8n", "import:credentials",
                        "--input=/home/node/cred_g.json"], env=env_, capture_output=True, text=True)
    print([l for l in (r.stdout + r.stderr).splitlines() if "mport" in l][-1:])
finally:
    os.remove(tmp)
    subprocess.run(["docker", "exec", CONTAINER, "rm", "-f", "/home/node/cred_g.json"],
                   env={**os.environ, "MSYS_NO_PATHCONV": "1"}, capture_output=True)
