# S1 Syllabus Extraction + S2 Lesson Plan Generation (new, separate from M1)

Both workflows are **imported but NOT activated** (no Drive polling, webhook or form is live) and
**no email is sent** (`notify_mode = dry_run`: messages go to the `notifications_outbox` tab).
M1–M4 and the shared sub-workflows are untouched (verified by comparing nodes, connections,
settings and versionId with the committed export).

| | Workflow 1 | Workflow 2 |
|---|---|---|
| id | `viitS1syllabus00` | `viitS2lessonpln0` |
| build | `build/wf_s1.py` → `workflows/s1.json` | `build/wf_s2.py` → `workflows/s2.json` |
| prompt | `prompts/syllabus_full_extract/v2.md` (v1 kept) | `prompts/s2_session_draft/v1.md` |
| tabs (DB sheet) | faculty_directory, ingest_log, syllabus_extractions, syllabus_gaps, syllabus_verifications, notifications_outbox | s2_lesson_plans, s2_sessions, s2_run_log |

Reused unchanged: credentials (VIIT Gemini/Groq/Sheets/Drive/Gmail), `01 Get config`, `02 LLM call`
(Gemini → Gemini → Groq, every call logged to `llm_calls`), `05 HoD decision form`.
New credential: `VIIT S1 webhook token` (header `X-VIIT-Token`; value only in `.env`).

## Workflow 1: syllabus extraction
Drive Trigger (Syllabus Inbox) | Webhook (header token) | manual test → one pipeline:
identity (email in `faculty_directory`) → duplicate guard (Drive file id; a FAILED file may be
retried) → download → PDF check → Gemini PDF extraction (all fields; `null` + `missing_fields` +
`ambiguities`, never guessed) → **code** validation (required fields, hours arithmetic, CO references,
duplicate topics) → save `syllabus_extractions` + `syllabus_gaps` → notification (outbox) →
verification form: one-time signed link, **expires after 48 h**, the registered faculty email must be
typed (3 wrong tries lock it) → `syllabus_verifications` = VERIFIED or NEEDS_CORRECTION.
Every step is an `ingest_log` row (RECEIVED, EXTRACTED, DUPLICATE, REJECTED_IDENTITY, FAILED,
IDENTITY_MISMATCH "attempt n of 3", LOCKED with reason, ATTEMPT_AFTER_LOCK, EXPIRED, VERIFIED,
NEEDS_CORRECTION). After the lock the same link stays open showing "LOCKED" until it expires; it
never verifies and every submission is logged as ATTEMPT_AFTER_LOCK.

## Workflow 2: lesson plan
Form trigger (inactive) | manual test → **gate in code**: proceeds only if the extraction's latest
decision is VERIFIED by the same faculty who submitted it and is requesting now, no plan for it is
still open, and the course is in the `courses` tab. Blocking gaps (no CO for a unit and none supplied
by the faculty; topic hours not printed; hours ≠ printed total ≠ course lecture hours; too few class
slots) stop the run; nothing is split or guessed.

**Calendar allocation (code):** class slots = `calendar` rows of type `teaching` on the course's
`class_days`; holidays/exams excluded. Topics expand to sessions in syllabus order (one
`hours_per_session` = 1 h session per class day; TODO(VIIT): confirm this rule) and fill the slots in
order. **Generation:** Gemini writes only objective / methodology (fixed list) / activity /
assessment; numbers, dates, units, topics, COs are set by code and are not in the model schema;
failing sessions are repaired (max 2 rounds). **Review:** draft saved (`s2_sessions`, plan DRAFT) →
expiring, identity-checked faculty form (Submit / re-check after editing the sheet / withdraw; every
rule re-run from the sheet) → PENDING_HOD → HoD decides on the shared HoD form (Approve; Request
changes or Reject need a comment ≥ 5 chars; label and comment re-checked) → **Approve:** the decision
is stored first (`HOD_APPROVED` + `approvals` row), then **S2b** (`viitS2docgen0000`) creates the
Google Doc `<plan_id> Lesson Plan (APPROVED)` in Released → `APPROVED` (doc link) or `DOC_FAILED`.

**States:** DRAFT → PENDING_HOD → HOD_APPROVED → APPROVED | DOC_FAILED; DOC_FAILED → (retry) → APPROVED.
Also CHANGES_REQUESTED, REJECTED, WITHDRAWN, EXPIRED, HOD_EXPIRED, LOCKED (closed). HOD_APPROVED and
DOC_FAILED count as open (a new plan for the same syllabus waits until the Doc exists).

**Doc retry (no new HoD decision):** open S2b in n8n, set the plan id in *Retry input*, run *Retry
Doc generation*. It only acts if the latest status is HOD_APPROVED or DOC_FAILED **and** `approvals`
has the HoD APPROVED row. **Idempotent:** every Doc carries the Drive appProperty `viit_plan_id`;
S2b looks it up before creating, never blind-retries the create call, and after a create error looks
again (the Doc may exist) → DOC_CREATED / DOC_REUSED / DOC_RECOVERED / DOC_ALREADY_EXISTS. S2b is
published (as all sub-workflows must be to be called); it has no webhook, form or polling trigger.

**Versions:** `TST101-S2-v<n>`; every run reserves n by appending a unique token to `s2_versions`
(Sheets applies appends in order; n = the token's position for that course). A failed run keeps its
number; numbers are never reused. Status rows are append-only; each version has at most one Doc.
**Nobody edits `s2_versions` by hand**: the tab is protected (Sheets protected range, editor = the
owner account only); a manual edit would shift version numbers.

**Scheduled retry S2c** (`viitS2docretry00`, active, every 15 min): for each plan whose latest status
is DOC_FAILED it calls S2b (DOC_RETRY_ATTEMPT n of 3 in `s2_run_log`); after 3 failed attempts it sends
one alert mail to the HoD/ops address, logs DOC_RETRY_GAVE_UP and stops for that plan (fix the cause,
then run S2b manually).

**After any re-import of S2b or S2c, publish them again** (`n8n publish:workflow --id=…` + restart):
an import unpublishes a workflow, and S2 can only call a published S2b.

**Mail modes** (`notify_mode` in the *Request* node of S1/S2): `dry_run` (default: only a
`notifications_outbox` row), `test_redirect` (real Gmail, but every mail goes only to the HoD/test
address with "[TEST, intended for …]" in the subject), `live` (real recipients; only after go-live).

## Testing (synthetic only)
Run a test copy (see `workflows/_viitS1t*`, `_viitS2t*`, git-ignored) with
`docker exec -e N8N_RUNNERS_BROKER_PORT=5699 -e N8N_PORT=5698 viit-n8n n8n execute --id=<id>`;
read results with utils `79 Util: read S1 tabs` / `78 Util: read S2 tabs`. Import only through
`scripts/safe_import.sh` (refuses non-S1/S2 ids). Results: see `docs/s1-s2-test-report.md`.

## Manual steps still needing your approval
1. Activate S1 (Drive trigger + webhook) and S2 (form trigger).
2. Switch `notify_mode` to `live` (real Gmail to faculty / HoD).
3. Add real faculty to `faculty_directory`; add real courses (class_days, lecture_hours) to `courses`.
4. TODO(VIIT): confirm the session-length rule and the lesson-plan Doc template.
