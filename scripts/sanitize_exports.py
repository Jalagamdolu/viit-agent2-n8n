"""Strip instance/owner metadata from n8n CLI exports before committing (run after export:workflow).

Removes the `shared` block (owner project name + email) and replaces the HoD address seeded by
Setup with the placeholder. Credential references stay as {id, name}; n8n never exports secrets.
Usage: python scripts/sanitize_exports.py [workflows/n8n-export]"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "workflows" / "n8n-export"
hod = os.environ.get("HOD_EMAIL", "")
envf = ROOT / ".env"
if not hod and envf.exists():
    m = re.search(r"^HOD_EMAIL=(.*)$", envf.read_text(encoding="utf-8"), re.M)
    hod = m[1].strip().strip('"\'') if m else ""
n = 0
for p in sorted(folder.glob("*.json")):
    w = json.loads(p.read_text(encoding="utf-8"))
    w.pop("shared", None)
    s = json.dumps(w, indent=2, ensure_ascii=False) + "\n"
    if hod:
        s = s.replace(hod, "hod@example.edu")
    p.write_text(s, encoding="utf-8")
    n += 1
print(f"sanitized {n} exports in {folder}")
