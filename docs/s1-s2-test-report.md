# S1 / S2 test report (2026-12-02, synthetic data only)

Both workflows imported, **not activated**; all notifications dry-run (`notifications_outbox`), no
email sent. Evidence = rows in the DB sheet tabs named below + n8n execution ids.

## Workflow 1: S1 Syllabus Extraction (`viitS1syllabus00`)
| # | Test | Evidence | Result |
|---|---|---|---|
| 1 | TST101 PDF, prompt v2 (exec 204) | `syllabus_extractions` SX-TST101-20261202043419: TST101, Data Structures (Synthetic), 45 h, 5 units, **15 topics** (3 each, 3 h each), 5 COs, textbook + reference; matches fixture labels | pass |
| 2 | TST301 PDF, prompt v2 (exec 207) | SX-TST301-20261202043451: 48 h, 4 units, **11 topics** (3+3+2+3, was 4 merged with v1), 4 COs, 1 textbook | pass |
| 3 | Missing info flagged, never invented | `syllabus_gaps`: department, semester, unit 1-5 CO (TST101, 7); + reference_books, topic hours x4 (TST301, 11); department/semester cells empty | pass |
| 4 | Faculty verification VERIFIED (registered email) | `syllabus_verifications` SX-TST101-…043419 VERIFIED, notes, exec 204 | pass |
| 5 | Faculty verification NEEDS_CORRECTION | SX-TST301-…043451 NEEDS_CORRECTION, notes, exec 207 | pass |
| 6 | Link is one-time | re-opening a used link shows "already" submitted | pass |
| 7 | Wrong email at verification | `ingest_log` IDENTITY_MISMATCH intruder@example.edu; form stays open | pass |
| 8 | Expiry (1-min test link, exec 196) | `ingest_log` EXPIRED | pass |
| 9 | Duplicate guard (same file again) | DUPLICATE (execs 187, and re-run after verification) | pass |
| 10 | Unknown faculty | REJECTED_IDENTITY (exec 189) | pass |
| 11 | Not a PDF / bad id | FAILED (191, 193); FAILED file re-run allowed (recovery) | pass |
| 12 | M1-M4 + shared workflows unchanged | nodes, connections, settings, versionId identical to commit for all 17 | pass |

Bug found and fixed: NEEDS_CORRECTION was logged as event `VERIFIED` in `ingest_log` (the
`syllabus_verifications` record was correct). Fix imported; **not yet exercised by a live run**.
Test artefact: curl `-F` cuts notes at ";" (not a workflow bug).

## Workflow 2: S2 Lesson Plan Generation (`viitS2lessonpln0`)
| # | Gate test (`s2_run_log`) | Result |
|---|---|---|
| 1 | Verified, but unit-CO not printed and none supplied | BLOCKED: blocking gaps | pass |
| 2 | NEEDS_CORRECTION | BLOCKED: latest decision NEEDS_CORRECTION | pass |
| 3 | Pending verification | BLOCKED: not verified yet | pass |
| 4 | Expired verification link | BLOCKED: link EXPIRED | pass |
| 5 | Unknown extraction id | BLOCKED | pass |
| 6 | Different faculty | BLOCKED: not the submitting/verifying faculty | pass |
| 7 | Unreadable CO mapping | BLOCKED: cannot read mapping | pass |

Happy path (exec 236, TST101 verified + faculty mapping 1:CO1..5:CO5): 45 sessions on unique
Mon/Tue/Thu/Fri teaching days 2027-01-04 → 2027-04-06 (6 spare slots), unit-CO source recorded as
"faculty-supplied mapping"; Gemini draft 1 logged call (`llm_calls`, 1141 in / 3162 out tokens), all
checks pass, 0 repairs; faculty review: wrong email IDENTITY_MISMATCH, re-check RECHECK_OK, submit →
PENDING_HOD; HoD Approve via the shared HoD form (exec 254) → **APPROVED**, Google Doc
`TST101-S2-v1 Lesson Plan (APPROVED)` in Released:
https://docs.google.com/document/d/1iAQ395KjWs6v-jUVFBXa_eLGx6PJ9yx9ss2i-pvjJAY/edit

Note: the Claude app's built-in browser pane blocks form submissions (ERR_BLOCKED_BY_CLIENT); HoD
and faculty links must be opened in a normal browser (as they would be from email).

## Round 2 (2026-12-02): decision paths, expiry, security
Fresh synthetic records: 4 new uploads of the TST101 PDF (r3a-r3d), S1 execs 260 / 263 / 266 / 269
→ SX-TST101-20261202050129 (A), …050200 (B), …050232 (C) VERIFIED; …050301 (D) NEEDS_CORRECTION.
All HoD/faculty submissions scripted against the forms (UTF-8 multipart); dry-run notifications only.

| # | Test | Execution(s) | Evidence | Result |
|---|---|---|---|---|
| R1 | S1 NEEDS_CORRECTION logging fix | 269 | `ingest_log` event NEEDS_CORRECTION (was VERIFIED before the fix); verifications row NEEDS_CORRECTION | pass |
| R2 | HoD decision with empty comment sent straight to the resume URL | 276 | not accepted: plan stayed PENDING_HOD, HoD request re-sent (2nd outbox row) | pass |
| R3 | HoD decision with wrong item label | 276 / form 285 | label arrived garbled (test tool encoding) → refused, re-sent (3rd row); proves the label check | pass |
| R4 | HoD form comment "ok" (< 5 chars) | form 285 | page re-shown "Comment refused" | pass |
| R5 | HoD **Request changes** (A, v2) | 276 | `s2_lesson_plans` DRAFT → PENDING_HOD → CHANGES_REQUESTED + comment; no doc_url; no Doc in Drive | pass |
| R6 | Faculty revision (A, new version v3) | 293 | v3 created (v2 untouched); edited S1 methodology to "Seminar" → RECHECK_FAILED "S1: methodology not allowed"; fixed to "Lecture + demo" → RECHECK_OK; resubmitted → PENDING_HOD (1 HoD request) | pass |
| R7 | HoD **Reject** (A, v3), "no" refused first | 293 | REJECTED + comment; no doc_url; no Doc | pass |
| R8 | Faculty **Withdraw** (B, v4) | 307 | WITHDRAWN + note; 0 HoD requests issued; review link closed ("already") | pass |
| R9 | Old HoD links cannot approve | forms 314, 315 | Approve on v2 (CHANGES_REQUESTED) and v3 (REJECTED) links: form runs end in error ("execution has finished"); statuses unchanged; no Doc | pass |
| R10 | Lock after 3 wrong emails (B, v5) | 318 | 2× IDENTITY_MISMATCH then LOCKED; correct email afterwards changed nothing; 0 HoD requests | pass |
| R11 | Faculty review link expiry, 1 min (C, v6) | 325 | EXPIRED; submit after expiry changed nothing; 0 HoD requests | pass |
| R12 | HoD link expiry, 2 min (C, v7) | 335 | PENDING_HOD → HOD_EXPIRED; Approve on the expired link: form run 348 errors, status unchanged | pass |
| R13 | No duplicates / unintended output | - | each of v1-v7 has exactly 45 `s2_sessions` rows, 0 duplicate rows; Drive: only `TST101-S2-v1 Lesson Plan (APPROVED)` (Released), no S2 items elsewhere; 13 S2 outbox rows all DRY_RUN; S2 has no Gmail node; no S workflow active | pass |
| R14 | M1-M4 + shared workflows unchanged | - | 17 workflows identical to commit (nodes, connections, versionId); S1/S2 live = repo build | pass |

## Round 3 (2026-12-02): audit-gap fix
Change (S2 only): every status change now writes `s2_run_log` (SUBMITTED_TO_HOD, CHANGES_REQUESTED,
REJECTED, APPROVED, HOD_DECISION_REFUSED with reason, WITHDRAWN, EXPIRED, HOD_EXPIRED, LOCKED, and the
3rd IDENTITY_MISMATCH); every HoD decision also writes the shared `approvals` tab
(`item_type = lesson_plan_s2`, approver = HoD email, decision, comment). Re-tested on new plans:

| # | Test | Exec | `s2_run_log` / `approvals` evidence | Result |
|---|---|---|---|---|
| A1 | Refused attempt + Request changes (v8) | 355 | GENERATED → SUBMITTED_TO_HOD → HOD_DECISION_REFUSED "comment shorter than 5 characters (decision: Request changes); HoD request re-sent" → CHANGES_REQUESTED + comment; `approvals`: 1 row CHANGES_REQUESTED + comment (refused attempt not in approvals) | pass |
| A2 | Reject (v9) | 358 | GENERATED → SUBMITTED_TO_HOD → REJECTED + comment; `approvals`: 1 row REJECTED + comment | pass |
| A3 | Lock (v10) | 362 | 3 × IDENTITY_MISMATCH (3rd marked "(3rd attempt, locked)") → LOCKED | pass |
| A4 | Withdraw (v11) | 375 | GENERATED → WITHDRAWN + note | pass |
| A5 | Faculty link expiry, 1 min (v12) | 378 | GENERATED → EXPIRED | pass |
| A6 | HoD link expiry, 2 min (v13) | 381 | GENERATED → SUBMITTED_TO_HOD → HOD_EXPIRED | pass |
| A7 | Side effects | - | no new S2 Doc (Drive still only v1); all S2 outbox rows DRY_RUN; no S workflow active; M1-M4, shared, agent and S1 unchanged | pass |

| A8 | HoD **Approve** in Chrome (v14) | 420 | GENERATED → SUBMITTED_TO_HOD → APPROVED + Doc link; `approvals`: 1 row APPROVED (2026-12-02T05:42:45Z, approver HoD); `s2_lesson_plans` APPROVED; Drive: exactly one new Doc `TST101-S2-v14 Lesson Plan (APPROVED)` in Released (https://docs.google.com/document/d/1WLyCVOdKMowYiaGtYEEPfTrMGt12VSPLZQ4ie-mjORE/edit) | pass |

## Round 4 (2026-12-02): reliability tests
Fault injection only in throwaway test copies (`_viitS2tF*`, git-ignored); production S1/S2 unchanged.
Temporary trigger copies were activated only for their test and deactivated right after.

| # | Test | Exec | Evidence | Result |
|---|---|---|---|---|
| R4-1 | **AI repair, recoverable**: test copy corrupts sessions 1-3 of the first AI answer (methodology "Seminar", objective "Learn things") | 435 | `llm_calls`: 2 S2 calls (draft 1141 in; repair 378 in = only the 3 failing sessions); plan TST101-S2-v15 DRAFT, 45 sessions, S1-S3 now valid (Lecture / Problem solving / Lecture + demo, "Students will be able to …") | pass |
| R4-2 | **AI repair, unrecoverable**: every AI answer corrupted | 439 | exactly 3 calls (draft + 2 repairs = limit); `s2_run_log` DRAFT_FAILED "AI draft still failing after 2 repairs: sessions 1, 2, …"; no plan row, no session rows saved (count per plan unchanged, 0 duplicates) | pass |
| R4-3 | **Google Doc failure**: test copy forces a non-existent parent folder; HoD approval simulated by a test-only code node | 448 | Drive API "File not found: TEST-nonexistent-folder-id" after the node's 3 tries (retryOnFail, 2 s); `s2_run_log` DOC_FAILED; plan stays PENDING_HOD (no APPROVED, no doc_url); no `approvals` row; Drive: no item named TST101-S2-v16 | pass |
| R4-4 | Retry / duplicate after DOC_FAILED: same syllabus run again | 459 | BLOCKED "plan TST101-S2-v16 for this syllabus is still PENDING_HOD"; no second plan, no Doc | pass |
| R4-5 | **S1 three-attempt lock** (fresh copy r4lock) | 465 | `ingest_log` RECEIVED → EXTRACTED → IDENTITY_MISMATCH bad1, bad2 → LOCKED; correct email afterwards: link reports "already" used, no `syllabus_verifications` row | pass |
| R4-6 | **S1 Drive trigger** (temporary copy watching a temporary TEST folder; real uploader identity) | 473 | fresh PDF uploaded after activation → polled within ~60 s; `ingest_log` source `drive`, uploader `<test Drive account>` (the Drive account) → REJECTED_IDENTITY (not in `faculty_directory`), as designed | pass |
| R4-7 | S1 Drive trigger, uploader mapped to the synthetic faculty (test copy only) | 478 | source `drive`, file name `TST101_syllabus_r4drive2.pdf` → RECEIVED → EXTRACTED SX-TST101-20261202055940 (gaps 7); verification pending in outbox | pass |
| R4-8 | **S1 webhook** (temporary copy, test path `viit-s1-syllabus-test`) | 483, 486 | no token → 403; wrong token → 403 (no execution); valid `X-VIIT-Token` → 200 → source `webhook` RECEIVED → EXTRACTED SX-TST101-20261202060109 (15 topics, 7 gaps); identical replay → DUPLICATE | pass |
| R4-9 | Cleanup / side effects | - | temporary copies deactivated (0 S workflows active, 17 total as before; both webhook paths 404); all 39 outbox rows DRY_RUN; M1-M4 + shared unchanged; S1/S2 = repo build, inactive | pass |

New findings (round 4, not fixed: tests only):
4. **DOC_FAILED has no recovery path**: the plan stays PENDING_HOD and blocks new plans for that
   syllabus; the HoD's Approve is recorded only as DOC_FAILED in `s2_run_log` (no `approvals` row).
   Retrying Doc creation after a timeout could create a duplicate Doc (Drive create is not idempotent);
   with a 4xx (as tested) nothing is created.
5. **Version number reuse after DRAFT_FAILED**: v16 appears in `s2_run_log` for exec 439 (failed, no
   plan row) and exec 448 (a later, different plan), because versions are counted from
   `s2_lesson_plans` only.
6. **S1 lock logging**: as in S2 before its fix, the 3rd wrong email appears only as LOCKED (no 3rd
   IDENTITY_MISMATCH row). S1 also has no `approvals`-style audit row (not required so far).
7. **Drive trigger identity**: Drive uploads are attributed to the Drive account that uploads; that
   account must be in `faculty_directory` (with your approval) or uploads are rejected.

Open runs left by tests (expire on their own, synthetic): S1 verifications 478 and 483 (48 h);
plan TST101-S2-v16 (PENDING_HOD, test copy run 448, HoD link 7 days, no real HoD link issued).

## Round 5 (2026-12-02): fixes for the round-4 findings
Changes: S2 records the HoD approval first (`HOD_APPROVED`, `approvals`) and hands Doc creation to the
new **S2b** (`viitS2docgen0000`, idempotent via Drive appProperty `viit_plan_id`, retryable without a
new HoD decision); S2 versions are reserved in the new `s2_versions` tab (seeded with v1-v16 already
used); S1 logs every wrong email, the lock reason and every attempt after the lock. Fresh records:
uploads r5a-r5e, S1 execs 501 / 504 / 507 (VERIFIED), 510, 524. Fault injection and simulated HoD
approvals only in git-ignored test copies.

| # | Test | Exec | Evidence | Result |
|---|---|---|---|---|
| R5-1 | Version reserved by a failed run (persistent AI fault) | 535 | `s2_versions` v17 = token 535-…; DRAFT_FAILED; no plan rows for v17 | pass |
| R5-2 | Concurrent runs (separate runner ports, started together) | 553, 554 | v19 (r5a) and v20 (r5b), distinct; v18 (546) before; failed v17 not reused by r5a's later run (v19) | pass |
| R5-3 | HoD approval preserved when the Doc step crashes | 546, 553, 554 | S2b call failed ("Workflow is not active": S2b not yet published) after HOD_APPROVED was written: plans stayed HOD_APPROVED with `approvals` APPROVED | pass |
| R5-4 | Drive create fails (bad folder), then retry | 601 / retries | S2b test copy → DOC_FAILED (approval kept); retry (no HoD) → DOC_CREATED → APPROVED; 2nd retry → DOC_ALREADY_EXISTS | pass |
| R5-5 | Doc created, response lost (simulated timeout) | v18 | lookup after error finds it → DOC_RECOVERED → APPROVED; retry → DOC_ALREADY_EXISTS | pass |
| R5-6 | Doc created, response lost, lookup empty | 618, 620, 622 | DOC_FAILED (logged); retry finds the existing Doc by `viit_plan_id` → DOC_REUSED → APPROVED; again → DOC_ALREADY_EXISTS | pass |
| R5-7 | Retry refused when not allowed | - | CHANGES_REQUESTED plan (v8) → DOC_RETRY_REFUSED "plan status is CHANGES_REQUESTED…"; unknown plan → refused | pass |
| R5-8 | End to end S2 → S2b (published) | 605 / 614 | v21: HOD_APPROVED → S2b sub-run 614 DOC_CREATED → APPROVED | pass |
| R5-9 | Only one Doc per version | - | Drive: v18, v19, v20, v21, v22 each count 1, tagged `viit_plan_id`; `approvals`: exactly 1 APPROVED row each | pass |
| R5-10 | S1 lock audit (fixed version) | 524 | IDENTITY_MISMATCH "attempt 1/2/3 of 3" → LOCKED "link locked after 3 wrong emails (last: bad3@…)" → ATTEMPT_AFTER_LOCK for faculty@example.edu and intruder@example.edu; no verification row; responses ~0.3 s | pass |
| R5-11 | Side effects | - | M1-M4 + shared unchanged; S1/S2 = repo build, inactive; S2b published (sub-workflow, no external trigger); 54 outbox rows all DRY_RUN | pass |

Issues found and fixed during round 5:
- A first S1 lock design used a second "locked" form node; n8n then held the browser's response
  after a wrong email (treated it as a next form page). Replaced by reusing the same form with a
  "LOCKED" description (run 510 still shows the old behaviour; it was started before the fix).
- S2b's DOC_FAILED log expression could fail after a lost response; made it fail-safe (R5-6 re-run).
- The S2b call requires S2b to be published (n8n runs only published sub-workflows).

Test-harness notes: two CLI runs at once need different `N8N_RUNNERS_BROKER_PORT`; the CLI starts
S2b from its "From S2" trigger, so retry test copies disable that trigger (production unchanged).

## Round 6 (2026-12-02): hardening + one real-mail test
| # | Test | Exec | Evidence | Result |
|---|---|---|---|---|
| R6-1 | `s2_versions` protected | - | Sheets protected range "VIIT: allocator-only…", editors = owner account only, not warning-only | pass |
| R6-2 | S2c scheduled retry, persistent failure (v23, S2c test copy → failing S2b copy) | 644-656 | DOC_RETRY_ATTEMPT 1/2/3 of 3 each followed by DOC_FAILED; 4th run: one alert mail + DOC_RETRY_GAVE_UP; 5th run: nothing (no second mail) | pass |
| R6-3 | S2c real recovery (v24, real S2c → real S2b) | 669-677 | retry 1: genuine transient Drive error ("connection closed") → DOC_FAILED; retry 2: DOC_CREATED → APPROVED; Drive: 1 Doc | pass |
| R6-4 | Real mail, S1 (test copy, `test_redirect`) | 683 | Gmail to the owner address only; verified from the mail link in Chrome → VERIFIED | pass |
| R6-5 | Real mail, S2 review + HoD (test copy, `test_redirect`, real HoD form) | 690 / 696 | both mails SENT (test_redirect) to the owner address; faculty submit + HoD Approve from Chrome → HOD_APPROVED → S2b DOC_CREATED → APPROVED; Drive: exactly 1 Doc `TST101-S2-v25 Lesson Plan (APPROVED)` in Released; 1 `approvals` row | pass |
| R6-6 | Import guard | - | re-import of S2b → `safe_import.sh` exits 2 "required workflow(s) NOT PUBLISHED: viitS2docgen0000" + fix commands; after republish → "all OK", exit 0 | pass |

Production S1/S2 stay `notify_mode = dry_run` and inactive; S2b and S2c are published.

## Findings
1. ~~Audit gap~~: fixed in round 3 (see above).
4-6. ~~DOC_FAILED recovery, duplicate Docs, version reuse, S1 lock logging~~: fixed in round 5.
2. **Design limits:** Request changes closes the version; revision = a new version (v2 → v3), not an
   edit of the same version. A plan cannot be withdrawn once it is with the HoD (only before submit).
3. **Test tooling:** Git Bash `curl -F` mangles non-ASCII (em dash) and cuts at ";"; scripted tests now
   use a Python UTF-8 multipart submitter. Browsers are unaffected.

## Not tested yet
- Real email (dry-run only, by instruction); production activation of S1/S2 triggers (only temporary
  test copies were activated).
- A real Gemini quota error (429) in S2 (the shared LLM sub's fallback is unchanged).
