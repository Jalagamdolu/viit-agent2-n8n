# Public demo deployment (₹0)

n8n runs on a **Render free web service** (Docker, `deploy/render/Dockerfile`, Singapore) with its
database in a **Supabase free project** (Mumbai, schema `n8n`, **session** pooler port 5432, SSL).
Not the transaction pooler (6543): n8n needs session settings (search_path) to persist. The `n8n_app` role
also needs CREATE on the database, because n8n runs `CREATE SCHEMA IF NOT EXISTS` at start and hangs
(instead of failing) on the permission error.
Google Sheets / Drive / Gmail stay the app's database and document store, exactly as locally.

Why not Hugging Face Spaces: Spaces allow outbound traffic only on ports 80, 443 and 8080, so n8n
there cannot reach Postgres on 5432/6543.

All secrets live in `.env.deploy` (gitignored) and go to Render as environment variables through
its API; none are in this folder or the image.

| Step | Command | What it does |
|---|---|---|
| 1 | `python scripts/deploy/db_role.py` | new `n8n_app` login: password written to `.env.deploy`, prints SQL with only its SCRAM hash; run that SQL in Supabase |
| 2 | `python scripts/deploy/render_service.py` | creates/updates the free service from this public repo, sets env vars, writes the URL to `PUBLIC_BASE_URL` |
| 3 | `AI_ENV_FILE=<file with GEMINI_API_KEY/GROQ_API_KEY> bash scripts/deploy/bootstrap.sh` | from this PC: migrations, import all workflows built with the public URL, credentials from `.env`, publish, required-list guard |
| 4 | `python scripts/deploy/render_service.py --deploy` | deploys (n8n starts with everything published) |
| 5 | open the URL | create the owner account; add `<URL>/rest/oauth2-credential/callback` to the Google OAuth client; *Sign in with Google* on the 5 Google credentials |

Demo safety: the chat agent stops after 100 requests per day (IST) with a friendly message; the
demo faculty is `faculty@example.edu`; question papers stay in the restricted Drive folder and are
never shown in chat. Render's free instance sleeps after 15 minutes idle; the first request then
takes about a minute.
