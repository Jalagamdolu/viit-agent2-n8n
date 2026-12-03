# 10-minute demo (synthetic data)

Before: n8n running (`docker compose up -d` in this folder), signed in, all 7 credentials connected,
Gmail open in another tab, Drive folder *VIIT Agent2 (no-code)* and the *VIIT Agent2 DB* sheet open.

| Min | Step | URL / action | Point to show |
|---|---|---|---|
| 0–1 | Intro + **VIIT Agent chat** | http://localhost:5678/webhook/345ef600-7dc7-5caf-8674-c090d3e3e278/chat · type "I need a lesson plan for TST101", then your email | agent picks the tool, asks for missing details, returns the pre-filled M1 form; later ask "status of TST101-LP-v5?" for status + HoD comment. Then the Drive folder + DB sheet tabs (Sheets = database, Drive = documents, restricted folder for papers) |
| 1–4 | **M1** lesson plan | http://localhost:5678/form/9b084d97-ca73-5091-b67f-a5b69259ac38 · course TST101 + upload `data/fixtures/TST101_syllabus.pdf` | AI extracts units/hours from the PDF; code checks total = 45 h; 45 sessions on calendar dates; CO–PO averages by code; edit a cell in `lesson_plan_sessions`, submit, rules re-run |
| 4–6 | **M2** question paper | http://localhost:5678/form/05c459ac-5921-5ac3-b9be-4afc05590082 | 20 slots / 70 marks, blind Bloom/CO tagger, repair rounds; paper only in the RESTRICTED folder; `papers` tab has ids + counts only |
| 6–8 | **M3** lecture + quiz | http://localhost:5678/form/9a6f91bd-d7cb-5c91-9f2f-1bdca387626f · unit 2, topic "Postfix evaluation" | each MCQ shows the exact source quote; notes Doc has no answers, separate *Answer Key (faculty+HoD only)* Doc, graded Google Forms quiz (hide *Correct answers* in Settings > Quizzes before sharing) |
| 8–9 | **M4** resources | http://localhost:5678/form/4761263a-c691-50f0-a7ca-673b453bb2be · unit 3 | AI returns ids only; titles/links come from the search APIs |
| 9–10 | **HoD** | Gmail → "Approval needed: <module> — <course> — <id/version> — <faculty>" → *Respond for: …* link (form shows the same label in a yellow box) → HoD decision form (http://localhost:5678/form/ab9b2e50-2746-5923-a87d-cb12911ad1af, opened from the mail). Approve = one step. Request changes / Reject → second page, comment required (≥ 5 chars; try "ok" to show it refused) | Approve: outputs released (PDF in Released / restricted folder, Form link in `quizzes`). Request changes: red "Changes Requested by HoD" section appended to the draft Doc, stays in Drafts. `approvals` + `llm_calls` tabs as the audit trail |

Tip: start M1 first (it takes ~1 min for 45 sessions), then run M2–M4 while it drafts.
