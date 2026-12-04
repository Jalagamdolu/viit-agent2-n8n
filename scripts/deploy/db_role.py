"""Create the n8n database login without the password ever leaving this machine.

Generates a strong password, writes it to .env.deploy (N8N_DB_PASSWORD) and prints only the
SQL with a SCRAM-SHA-256 verifier (a salted hash), which is what Postgres stores. Run the SQL in
the Supabase project. The role owns schema `n8n`, which the Supabase Data API does not expose.
Usage: python scripts/deploy/db_role.py   (re-running rotates the password)"""
import base64
import hashlib
import hmac
import re
import secrets
from pathlib import Path

ENV = Path(__file__).resolve().parents[2] / ".env.deploy"
ROLE = "n8n_app"


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


pw = secrets.token_urlsafe(32)
salt = secrets.token_bytes(16)
salted = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 4096)
client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
verifier = f"SCRAM-SHA-256$4096:{b64(salt)}${b64(hashlib.sha256(client_key).digest())}:{b64(server_key)}"

s = ENV.read_text(encoding="utf-8")
line = f"N8N_DB_PASSWORD={pw}"
s = re.sub(r"(?m)^N8N_DB_PASSWORD=.*$", line, s) if "N8N_DB_PASSWORD=" in s else s.rstrip() + "\n" + line + "\n"
ENV.write_text(s, encoding="utf-8")

print(f"""do $$ begin
  if not exists (select from pg_roles where rolname = '{ROLE}') then
    create role {ROLE} login;
  end if;
end $$;
alter role {ROLE} with login password '{verifier}';
grant {ROLE} to postgres;                         -- needed to give the role a schema (PG16+)
create schema if not exists n8n authorization {ROLE};
grant create on database postgres to {ROLE};      -- n8n runs CREATE SCHEMA IF NOT EXISTS at start
alter role {ROLE} set search_path = n8n;
alter role {ROLE} set client_min_messages = warning;""")
