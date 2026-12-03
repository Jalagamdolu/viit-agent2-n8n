# VIIT Agent 2 (no-code): user guide

Synthetic demo data only. AI drafts, rules (code) decide, the HoD approves before anything is released.
Forms open at `http://localhost:5678/form/...` on the machine running n8n (links in `docs/demo.md`).

## Faculty

**Easiest start: chat with the VIIT Agent** at http://localhost:5678/webhook/345ef600-7dc7-5caf-8674-c090d3e3e278/chat. Say what you need ("lesson plan for TST101",
"quiz for unit 2 on postfix evaluation", "status of TST101-LP-v5"). It asks for anything missing
(email, course, unit), then gives you the right module form **pre-filled**, or reads the status and
HoD comments from the DB sheet. The agent (Gemini Flash-Lite, a second agent on Groq takes over if
Gemini fails) never writes academic content itself: drafting, rule checks, your review and the HoD
decision happen in the modules below, exactly as before.


| Module | What you do | What you get |
|---|---|---|
| **M1 Lesson plan & course file** | Enter email + course. Upload a syllabus PDF or leave it empty to use the stored syllabus. **Step 1:** check the extracted units/topics/hours/COs and confirm. **Step 2:** edit the draft in the DB sheet (tabs `lesson_plan_sessions`, `co_po`), then *Submit to HoD*. | Sessions allocated from the calendar (1 h per class day), AI-drafted outcome/method/activity/assessment, CO–PO suggestion with averages computed by code, a Google Doc course file in **Drafts**. |
| **M2 Question paper** | Enter email, course, exam. Review the rule summary, open the draft (restricted folder), *Submit to HoD*. | Paper filled slot by slot from the blueprint + question bank; a second AI tags Bloom/CO blind; code checks marks, coverage, duplicates (up to 3 repairs). Stored **only** in *Question Papers - RESTRICTED*, watermarked. |
| **M3 Lecture material & quiz** | Enter email, course, unit, optional topic. Review notes, slides and 10 MCQs (each shows its source quote), *Submit to HoD*. | Notes + slide outline Doc **without answers**, a separate *Answer Key* Doc (faculty + HoD only, not shared), and on approval a **graded** Google Forms quiz (1 point per question, correct answers from the checked key; students do not see answers while answering). Every answer is backed by an exact quote from the unit's notes. |
| **M4 Resources** | Enter email, course, unit (or all). Review the ranked list, *Submit to HoD*. | Wikipedia + OpenAlex results (OpenAlex is skipped automatically when its free limit is hit), ranked by AI, filtered by code (score ≥ 3, max 3 per topic). |

Before sharing the quiz you can turn off **Correct answers** (and *Missed questions*) in the Form's **Settings > Quizzes** so students never see answers after submitting.

If a rule fails you see the exact reasons on the page; fix the sheet and choose *re-check*, or start again.
Nothing leaves draft until the HoD approves. You cannot approve your own work (faculty email ≠ HoD email).

## HoD

1. You get a mail **"Approval needed: <module> — <course> — <item id / version> — <faculty>"** with the rule-check status and Drive links (never the paper text). The Respond link and the form's yellow box repeat exactly what you are deciding on; a response for a different item is refused.
2. Open the draft, then click **Respond** in the mail. Approve submits in one step; Request changes or
   Reject opens a second page where a comment of at least 5 characters is required (checked on the
   server; a shorter comment is refused and the page stays open). Choices:
   - **Approve**: released automatically. M1 moves the course file to *Released* and adds a PDF.
     M2 marks the paper APPROVED and saves the PDF in the restricted folder. M3 creates the Google
     Forms quiz and moves the notes to *Lecture Material*. M4 saves the list and makes a per-course
     sheet in *Released*.
   - **Request changes** (write a comment): status `CHANGES_REQUESTED`, comment saved in `approvals` and
     `lesson_plans`/`papers`/`quizzes`. A red **"Changes Requested by HoD"** section (decision, reviewer,
     timestamp, comment) is appended to the end of the draft Doc; nothing else in the Doc changes and it
     stays in Drafts. Faculty revise by running the module again, which creates the next version
     (e.g. v3 → v4); the old version and its comment stay in the audit history.
   - **Reject** (write a comment): status `REJECTED`.
3. Every decision is logged in the DB sheet tab `approvals` (who, when, decision, comment).

The approval links work only on the machine running n8n (localhost). IQAC may be given view access to the
*Released* folder only.
