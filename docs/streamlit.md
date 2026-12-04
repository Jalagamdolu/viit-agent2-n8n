# Streamlit chat demo (hybrid)

`streamlit_app/` is a public chat page for the VIIT Agent. **Synthetic data only.**

| Mode | When | Who answers |
|---|---|---|
| Live n8n | `N8N_CHAT_WEBHOOK` is set to an https n8n chat URL and it answers | the real n8n "VIIT Agent" (`workflows/agent.json`); badge *Answered by the live n8n agent* |
| Demo | no webhook, or it is unreachable or fails | `streamlit_app/agent.py`, a Python port; badge *Demo mode* |

Without any AI key the app still works: code picks the tool from keywords (status, lesson plan,
question paper, resources, syllabus S1/S2, quiz, refusals, HoD approval). Without a model the quiz is
made by code: fill-in-the-blank MCQs from the notes' key terms, each cited, distractors from the same unit. Requests to write exam questions, show a question paper or approve something are refused by a
code check before any model sees them, in both modes.

## The Python agent (demo mode)
Gemini `gemini-3.5-flash-lite` with Groq `openai/gpt-oss-120b` as the fallback, both through their
OpenAI-compatible endpoints (`llm.py`). Prompts are versioned like the n8n ones:
`prompts/streamlit_agent/v1.md`, `prompts/streamlit_plan_notes/v1.md`, `prompts/streamlit_quiz/v1.md`.

The model only picks one of the seven tools and passes what the faculty typed. Code then:
- checks the email against the faculty directory (and that the faculty actually typed it), the
  course and the unit, and asks for **one** missing detail at a time;
- **M1 lesson plan:** allocates sessions from `data/seed/syllabus.csv` and `calendar.csv` on the
  course's class days, checks hours, teaching days and CO coverage; the AI only adds an objective
  and activity per topic (keyed by topic number, so it cannot change topics, dates or counts);
- **M2 question paper:** records a sealed request and shows the blueprint check only (parts,
  marks, CO/unit coverage, Bloom's mix); no question text exists in the chat app;
- **M3 lecture + quiz:** retrieves sections of `data/sources/unit<N>.md`, the AI writes MCQs, and
  code keeps only questions whose evidence sentence is an exact quote of the cited section and
  whose answer is in it (repeated options are dropped);
- **M4 resources:** Wikipedia search, keyword ranking, and a link check that allows https only
  and refuses private, loopback and metadata addresses on every redirect;
- **S1 / S2 / status:** the same logic as the n8n sub-workflows, on demo records in
  `streamlit_app/demo_data.json`; times in IST.

Drafts start as DRAFT. The faculty submits (only if the rule checks pass); switching *Act as* to
HoD in the sidebar simulates the HoD's Approve / Request changes (comment required). Nobody
approves their own work. The sidebar shows the AI call log (model, prompt and version, tokens;
never text) and the audit log.

**Limits:** 10 requests per session and 100 per IST day for the whole app, with a friendly
message when reached (with a key: each AI call; without: each message that runs a tool; refusals
are free). HoD can Approve, Request changes or Reject (comment required for the last two);
approved items download as CSV (lesson plan, resources, the question paper's slot plan, never its
text) or Markdown (quiz with answer key).

## Run locally
```powershell
python -m venv .venv-st
.venv-st\Scripts\pip install -r streamlit_app/requirements.txt pytest
$env:GEMINI_API_KEY = "<your key>"   # optional; GROQ_API_KEY too
.venv-st\Scripts\streamlit run streamlit_app/app.py
.venv-st\Scripts\python -m pytest streamlit_app/tests
```

## Deploy on Streamlit Community Cloud
1. https://share.streamlit.io → **Create app** → *Deploy a public app from GitHub*.
2. Repository `Jalagamdolu/viit-agent2-n8n`, branch `main`, main file `streamlit_app/app.py`,
   app URL `viit-agent-n8n`.
3. **Advanced settings:** Python 3.12; Secrets:
   ```toml
   GEMINI_API_KEY = "..."
   GROQ_API_KEY = "..."
   # optional: the n8n chat URL, e.g. https://<host>/webhook/345ef600-7dc7-5caf-8674-c090d3e3e278/chat
   # N8N_CHAT_WEBHOOK = "..."
   ```
4. **Deploy.** Use keys made for this demo (separate from production) so the quota stays apart.
