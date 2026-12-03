# Credentials checklist (all free, ₹0)

Use the **exact credential names** below: the workflow JSONs are patched to them after import.
Paste keys only into n8n, never into chat or files.

## A. n8n owner
1. Open http://localhost:5678 and create the owner account (local only).

## B. Gemini (free key)
2. https://aistudio.google.com/apikey → **Create API key** (in a project with **no billing**, so it stays free tier).
   Free-tier prompts may be used by Google for training: synthetic data only.
3. n8n → **Credentials → Add credential → "Google Gemini(PaLM) Api"**
   - Host: leave default · API Key: paste · **Name: `VIIT Gemini`** → Save (should show "Connection tested").

## C. Groq (fallback)
4. https://console.groq.com/keys → **Create API Key**.
5. n8n → Add credential → **"Groq"** → paste key → **Name: `VIIT Groq`** → Save.

## D. Google Cloud OAuth client (one client for all Google services)
6. https://console.cloud.google.com → new project **`viit-agent2-nocode`** (no billing needed).
7. **APIs & Services → Library**, enable: **Google Sheets API, Google Docs API, Google Drive API, Gmail API, Google Forms API**.
8. **Google Auth Platform → Branding / Get started**: app name `VIIT Agent 2 (dev)`, your email as support + contact → Audience **External** → Create.
9. **Audience → Test users → Add users**: your own Google account (the one that will own the Sheets/Drive/Gmail). Leave the app in **Testing**
   (tokens expire every 7 days; just reconnect).
10. **Clients → Create client → Web application**, name `n8n local`.
    Authorised redirect URI: `http://localhost:5678/rest/oauth2-credential/callback` → Create. Copy Client ID + Secret.

## E. Google credentials in n8n (same Client ID/Secret in each)
For each one: Add credential → paste Client ID + Secret → **Sign in with Google** → pick your test account →
"Google hasn't verified this app" → **Continue** → tick all scopes → Save.

11. **"Google Sheets OAuth2 API"** → Name **`VIIT Sheets`**
12. **"Google Docs OAuth2 API"** → Name **`VIIT Docs`**
13. **"Google Drive OAuth2 API"** → Name **`VIIT Drive`**
14. **"Gmail OAuth2 API"** → Name **`VIIT Gmail`**
15. **"Google OAuth2 API"** (generic) → Name **`VIIT Google Forms`**
    Scope field: `https://www.googleapis.com/auth/forms.body https://www.googleapis.com/auth/drive.file`

## F. Tell Claude
16. Say **"credentials done"** and the email address the HoD approval mails should go to (use your own for the demo).
