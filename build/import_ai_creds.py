"""Create VIIT Gemini + VIIT Groq in n8n from .env (values never printed).
Reads GEMINI_API_KEY / GROQ_API_KEY from this repo's .env, or from the file named by AI_ENV_FILE."""
import json, os, re, subprocess, tempfile
CONTAINER = os.environ.get("N8N_CONTAINER", "viit-n8n")  # deploy bootstrap uses its own container
from pathlib import Path
env = {}
for line in open(os.environ.get("AI_ENV_FILE") or Path(__file__).resolve().parents[1] / ".env", encoding="utf-8"):
    m = re.match(r"^(GEMINI_API_KEY|GROQ_API_KEY)=(.*)$", line.strip())
    if m:
        env[m[1]] = m[2].strip().strip('"').strip("'")
data = [{"id": "viitCredGemini01", "name": "VIIT Gemini", "type": "googlePalmApi",
         "data": {"host": "https://generativelanguage.googleapis.com", "apiKey": env["GEMINI_API_KEY"]}},
        {"id": "viitCredGroq0001", "name": "VIIT Groq", "type": "groqApi",
         "data": {"apiKey": env["GROQ_API_KEY"]}}]
fd, tmp = tempfile.mkstemp(suffix=".json")
e = {**os.environ, "MSYS_NO_PATHCONV": "1"}
try:
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    subprocess.run(["docker", "cp", tmp, CONTAINER + ":/home/node/cred_ai.json"], check=True, env=e, capture_output=True)
    r = subprocess.run(["docker", "exec", CONTAINER, "n8n", "import:credentials", "--input=/home/node/cred_ai.json"],
                       env=e, capture_output=True, text=True)
    print([l for l in (r.stdout + r.stderr).splitlines() if "mport" in l][-1:])
finally:
    os.remove(tmp)
    subprocess.run(["docker", "exec", CONTAINER, "rm", "-f", "/home/node/cred_ai.json"], env=e, capture_output=True)
