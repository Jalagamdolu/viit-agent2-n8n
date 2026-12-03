"""S2 Lesson Plan Generation (Workflow 2, new, separate from M1).

Starts ONLY from a syllabus extraction whose latest faculty decision is VERIFIED (S1).
Code owns: gate, gap blocking, calendar allocation, every check, versioning. Gemini (via the
existing, unmodified 02 LLM sub-workflow) only writes objective / methodology / activity /
assessment text per session. Faculty review (expiring, identity-checked) -> HoD decision via the
existing, unmodified shared HoD form (05) -> Google Doc only after Approve.
"""

from __future__ import annotations

import json
import uuid

from n8nlib import CFG, HOD_FORM_URL, JS_TABLES, WF, WF_IDS, batchget_url, prompt

WF_IDS.update(s2="viitS2lessonpln0", s2_setup="viit78s2setup000")
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
METHODS = ["Lecture", "Lecture + demo", "Problem solving", "Think-pair-share",
           "Flipped / discussion", "Quiz"]
TABS = {
    "s2_lesson_plans": ["plan_id", "version", "ts", "extraction_id", "course_code", "faculty_email",
                        "status", "unit_co_source", "doc_url", "note", "execution_id"],
    "s2_sessions": ["plan_id", "session_no", "date", "unit_no", "topic", "co", "objective",
                    "methodology", "activity", "assessment"],
    "s2_run_log": ["ts", "execution_id", "extraction_id", "plan_id", "faculty_email", "event", "detail"],
    "s2_versions": ["course_code", "reservation", "execution_id", "ts", "note"],
}
SCHEMA = {"type": "object", "required": ["sessions"], "properties": {"sessions": {"type": "array", "items": {
    "type": "object", "required": ["session_no", "objective", "methodology", "activity", "assessment"],
    "properties": {"session_no": {"type": "integer"}, "objective": {"type": "string"},
                   "methodology": {"type": "string", "enum": METHODS},
                   "activity": {"type": "string"}, "assessment": {"type": "string"}}}}}}
DB = "$('Get config').first().json.db_id"


def _wid(n: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "s2" + n))


def append(w: WF, name: str, tab: str, values_expr: str, **kw) -> str:
    return w.http(name, "POST", f"={SHEETS}{{{{ {DB} }}}}/values/{tab}!A1:append"
                  "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
                  json_body=f"={{{{ JSON.stringify({{ values: {values_expr} }}) }}}}", **kw)


def runlog(event: str, detail: str = "''", plan: str = "($('Gate (code)').isExecuted && $('Gate (code)').first().json.plan_id) || ''") -> str:
    return (f"[[ new Date().toISOString(), $execution.id, $('Request').first().json.extraction_id, {plan}, "
            f"$('Request').first().json.faculty_email, {event}, {detail} ]]")


def plan_row(status: str, doc: str = "''", note: str = "''") -> str:
    return ("[[ $('Gate (code)').first().json.plan_id, $('Gate (code)').first().json.version, "
            "new Date().toISOString(), $('Request').first().json.extraction_id, "
            "$('Gate (code)').first().json.course_code, $('Request').first().json.faculty_email, "
            f"{status}, $('Gate (code)').first().json.unit_co_source, {doc}, {note}, $execution.id ]]")


def notify(w: WF, name: str, to: str, subject: str, body: str, link: str, link_text: str) -> None:
    """Message -> (real mail unless dry_run; test_redirect sends only to the test address) -> outbox row.
    Entry node keeps `name`; the outbox record node is `name + ' (record)'` (rewired after edges)."""
    w.add(name, "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid(name + k), "name": k, "type": "string", "value": "={{ " + v + " }}"}
        for k, v in (("to", to), ("subject", subject), ("body", body), ("link", link))]}, "options": {}})
    w.if_true(name + " send?", "={{ $('Request').first().json.notify_mode !== 'dry_run' }}")
    w.add(name + " mail", "n8n-nodes-base.gmail", 2.1, {
        "sendTo": "={{ ($('Request').first().json.notify_mode === 'test_redirect' ? $('Get config').first().json.cfg.hod_email : $json.to) }}", "subject": "={{ (($('Request').first().json.notify_mode === 'test_redirect' ? '[TEST, intended for ' + $json.to + '] ' : '') + $json.subject) }}", "emailType": "html",
        "message": ("={{ '<p>' + $json.body + '</p><p><a href=\"' + $json.link + '\">" + link_text + "</a></p>' }}"),
        "options": {"appendAttribution": False}}, creds=["gmail"], retryOnFail=True, maxTries=3, waitBetweenTries=3000)
    w.add(name + " (record)", "n8n-nodes-base.httpRequest", 4.2, {
        "method": "POST", "url": f"={SHEETS}{{{{ {DB} }}}}/values/notifications_outbox!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "googleSheetsOAuth2Api",
        "sendBody": True, "specifyBody": "json",
        "jsonBody": "={{ JSON.stringify({ values: [[ new Date().toISOString(), $('" + name + "').first().json.to, "
                    "$('" + name + "').first().json.subject, $('" + name + "').first().json.body, $('" + name + "').first().json.link, "
                    "($('Request').first().json.notify_mode === 'dry_run' ? 'DRY_RUN (not sent)' : 'SENT (' + $('Request').first().json.notify_mode + ') to ' + "
                    "($('Request').first().json.notify_mode === 'test_redirect' ? $('Get config').first().json.cfg.hod_email : $('" + name + "').first().json.to)) ]] }) }}",
        "options": {}}, creds=["sheets"], retryOnFail=True, maxTries=3, waitBetweenTries=2000)
    NOTIFY.append(name)


NOTIFY: list[str] = []


def _rewire_notify(w: WF) -> None:
    for name in NOTIFY:
        outs = w.conns.pop(name)                       # the chain linked name -> next; move to record
        w.conns[name + " (record)"] = outs
        w.conns[name] = {"main": [[{"node": name + " send?", "type": "main", "index": 0}]]}
        w.conns[name + " send?"] = {"main": [[{"node": name + " mail", "type": "main", "index": 0}],
                                             [{"node": name + " (record)", "type": "main", "index": 0}]]}
        w.conns[name + " mail"] = {"main": [[{"node": name + " (record)", "type": "main", "index": 0}]]}
    NOTIFY.clear()


def build_s2() -> WF:
    w = WF("s2", "S2 Lesson Plan Generation (Workflow 2)")
    w.add("Faculty: start from verified syllabus", "n8n-nodes-base.formTrigger", 2.3, {
        "formTitle": "Lesson plan from a verified syllabus (S2)",
        "formDescription": "Only syllabus extractions you VERIFIED can be used. If your syllabus does not "
                           "print the unit-to-CO mapping, enter it (e.g. 1:CO1, 2:CO2).",
        "formFields": {"values": [
            {"fieldLabel": "Faculty email", "fieldType": "email", "requiredField": True},
            {"fieldLabel": "Extraction id", "fieldType": "text", "requiredField": True},
            {"fieldLabel": "Unit to CO mapping (only if not printed)", "fieldType": "text"}]},
        "options": {}}, webhookId=_wid("trigger"), pos=[0, -160])
    w.add("Test run", "n8n-nodes-base.manualTrigger", 1, {}, pos=[0, 160])
    w.add("Test input", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("t1"), "name": "Faculty email", "type": "string", "value": "faculty@example.edu"},
        {"id": _wid("t2"), "name": "Extraction id", "type": "string", "value": "SET_BY_TEST"},
        {"id": _wid("t3"), "name": "Unit to CO mapping (only if not printed)", "type": "string", "value": ""}]},
        "options": {}}, pos=[240, 160])
    w._x = 480
    w.add("Request", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("r1"), "name": "faculty_email", "type": "string",
         "value": "={{ String($json['Faculty email'] || '').trim().toLowerCase() }}"},
        {"id": _wid("r2"), "name": "extraction_id", "type": "string", "value": "={{ String($json['Extraction id'] || '').trim() }}"},
        {"id": _wid("r3"), "name": "unit_co_map", "type": "string",
         "value": "={{ String($json['Unit to CO mapping (only if not printed)'] || '').trim() }}"},
        {"id": _wid("r4"), "name": "review_expires_at", "type": "string", "value": "={{ $now.toUTC().plus({ hours: 48 }).toISO() }}"},
        {"id": _wid("r5"), "name": "hod_expires_at", "type": "string", "value": "={{ $now.toUTC().plus({ days: 7 }).toISO() }}"},
        {"id": _wid("r6"), "name": "notify_mode", "type": "string", "value": "dry_run"},
        {"id": _wid("r7"), "name": "hours_per_session", "type": "number", "value": 1}]}, "options": {}})
    w.sub("Get config", "config")
    w.http("Read inputs", "GET", "=" + batchget_url(
        ["syllabus_extractions", "syllabus_verifications", "ingest_log", "courses", "calendar",
         "s2_lesson_plans"], db="$json.db_id")[1:], "sheets")
    w.code("Gate checks (code)", JS_TABLES + r"""
// Deterministic gate + gap blocking + calendar allocation. Nothing here is decided by AI.
const R = $('Request').first().json; const T = tables($json);
const block = reason => [{ json: { ok: false, reason } }];
const X = T.syllabus_extractions.find(r => r.extraction_id === R.extraction_id);
if (!X) return block('unknown extraction id');
const V = T.syllabus_verifications.filter(r => r.extraction_id === R.extraction_id).sort((a, b) => a.ts < b.ts ? -1 : 1);
const last = V[V.length - 1];
if (!last) {
  const expired = T.ingest_log.some(r => r.file_id === X.file_id && r.event === 'EXPIRED');
  return block(expired ? 'verification link EXPIRED unused; re-upload the syllabus' : 'syllabus not verified yet (PENDING_VERIFICATION)');
}
if (last.decision !== 'VERIFIED') return block(`latest faculty decision is ${last.decision}, not VERIFIED`);
if (last.faculty_email !== X.faculty_email || X.faculty_email !== R.faculty_email)
  return block('requesting faculty is not the faculty who submitted and verified this syllabus');
const plans = T.s2_lesson_plans.filter(r => r.extraction_id === R.extraction_id);
const lastByPlan = {}; for (const p of plans) lastByPlan[p.plan_id] = p.status;
const open = Object.entries(lastByPlan).find(([, s]) => ['DRAFT', 'IN_REVIEW', 'PENDING_HOD', 'HOD_APPROVED', 'DOC_FAILED'].includes(s));
if (open) return block(`plan ${open[0]} for this syllabus is still ${open[1]}; finish or withdraw it first`);
const course = T.courses.find(c => c.course_code === X.course_code);
if (!course) return block(`course ${X.course_code} is not in the courses tab (class days / lecture hours unknown)`);
const units = JSON.parse(X.units_json); const cos = JSON.parse(X.course_outcomes_json).map(c => c.co_id);
// faculty-supplied unit->CO mapping (only used where the syllabus prints none)
const map = {}; let mapErr = null;
for (const part of R.unit_co_map.split(',').map(s => s.trim()).filter(Boolean)) {
  const m = part.match(/^(\d+)\s*:\s*(CO\d+)$/i); if (!m) { mapErr = `cannot read mapping "${part}" (use 1:CO1, 2:CO2)`; break; }
  map[Number(m[1])] = m[2].toUpperCase();
}
if (mapErr) return block(mapErr);
const gaps = []; let usedMap = false;
for (const u of units) {
  if (!u.co) { if (map[u.unit_no]) { u.co = map[u.unit_no]; usedMap = true; } else gaps.push(`unit ${u.unit_no}: no CO printed and none supplied`); }
  if (u.co && !cos.includes(u.co)) gaps.push(`unit ${u.unit_no}: ${u.co} is not a course outcome of this syllabus`);
  for (const t of u.topics) if (!Number.isInteger(t.hours_printed) || t.hours_printed < 1) gaps.push(`unit ${u.unit_no} "${t.topic}": topic hours not printed`);
}
if (gaps.length) return block('blocking gaps: ' + gaps.join('; '));
const total = units.reduce((s, u) => s + u.topics.reduce((a, t) => a + t.hours_printed, 0), 0);
if (X.total_hours_printed !== '' && Number(X.total_hours_printed) !== total) return block(`topic hours add up to ${total}, syllabus prints ${X.total_hours_printed}`);
if (Number(course.lecture_hours) !== total) return block(`topic hours ${total} differ from course lecture hours ${course.lecture_hours} (courses tab)`);
// allocation: one session of hours_per_session per class day, syllabus order. TODO(VIIT): confirm rule.
const hps = Number(R.hours_per_session) || 1;
const days = String(course.class_days).split(',').map(s => s.trim());
const slots = T.calendar.filter(r => r.type === 'teaching' && days.includes(r.day)).map(r => r.date);
const sessions = []; let n = 0;
for (const u of units) for (const t of u.topics) {
  const k = Math.ceil(t.hours_printed / hps);
  for (let h = 1; h <= k; h++) { n++; sessions.push({ session_no: n, date: slots[n - 1] || null, unit_no: u.unit_no, co: u.co,
    topic: t.topic + (k > 1 ? ` (part ${h}/${k})` : '') }); }
}
if (n > slots.length) return block(`needs ${n} class slots, calendar has only ${slots.length} teaching ${course.class_days} days`);
// version is NOT decided here: it is reserved atomically in s2_versions after the gate (never reused)
return [{ json: { ok: true, reservation: `${$execution.id}-${Math.random().toString(36).slice(2, 10)}`, course_code: X.course_code,
  course_name: X.course_name, department: X.department, semester: X.semester, cos: JSON.parse(X.course_outcomes_json),
  units, sessions, slots, spare_slots: slots.length - n, class_days: course.class_days,
  unit_co_source: usedMap ? 'faculty-supplied mapping' : 'printed in syllabus' } }];""")
    w.if_true("Gate passed?", "={{ $json.ok }}")
    # Atomic version reservation: Sheets applies appends in order; our number = position of our
    # unique token among this course's rows. Failed runs keep their number (never reused).
    append(w, "Reserve version", "s2_versions",
           "[[ $('Gate checks (code)').first().json.course_code, $('Gate checks (code)').first().json.reservation, "
           "$execution.id, new Date().toISOString(), 'reserved' ]]")
    w.http("Read versions", "GET", f"={SHEETS}{{{{ {DB} }}}}/values/s2_versions", "sheets")
    w.code("Gate (code)", r"""
const G = $('Gate checks (code)').first().json;
const rows = ($json.values || []).slice(1).filter(r => r[0] === G.course_code);
const idx = rows.findIndex(r => r[1] === G.reservation);
if (idx < 0) throw new Error('version reservation not found');
const version = idx + 1;
return [{ json: { ...G, version, plan_id: `${G.course_code}-S2-v${version}` } }];""")
    append(w, "Log BLOCKED", "s2_run_log", runlog("'BLOCKED'", "$('Gate checks (code)').first().json.reason", "''"))
    w.code("Draft call", f"""
const G = $('Gate (code)').first().json;
const SYSTEM = {json.dumps(prompt('s2_session_draft', 1))};
return [{{ json: {{ db_id: {DB}, cfg: {CFG}, workflow: 'S2', prompt_name: 's2_session_draft', prompt_version: 1,
  system: SYSTEM, schema: {json.dumps(SCHEMA)}, sensitive: false, pdf_b64: null,
  user: 'Course: ' + G.course_code + ' ' + G.course_name + '\\nSessions:\\n' + G.sessions.map(s => 'S' + s.session_no + ' | Unit ' + s.unit_no + ' | ' + s.topic + ' | ' + s.co).join('\\n'),
  ctx: {{ wanted: G.sessions.map(s => s.session_no), drafts: {{}}, round: 0 }} }} }}];""")
    w.sub("Gemini draft (logged)", "llm")
    w.code("Check drafts (code)", f"""
const METHODS = {json.dumps(METHODS)}; const G = $('Gate (code)').first().json;
const ctx = $json.ctx; const drafts = {{ ...ctx.drafts }};
for (const d of (($json.ok && $json.data && $json.data.sessions) || [])) if (ctx.wanted.includes(Number(d.session_no))) drafts[d.session_no] = d;
const failing = [], reasons = {{}};
for (const s of G.sessions) {{
  const d = drafts[s.session_no], p = [];
  if (!d) p.push('missing');
  else {{
    if (!METHODS.includes(d.methodology)) p.push('methodology must be one of: ' + METHODS.join(' | '));
    if (!/^Students will be able to\\s+\\w+/i.test(String(d.objective || ''))) p.push('objective must start with "Students will be able to <verb>"');
    for (const f of ['activity', 'assessment']) if (!String(d[f] || '').trim()) p.push(f + ' empty');
    if (String(d.activity || '').split(/\\s+/).length > 40) p.push('activity over 40 words');
  }}
  if (p.length) {{ failing.push(s.session_no); reasons[s.session_no] = p; }}
}}
const round = ctx.round + 1;
return [{{ json: {{ ctx: {{ ...ctx, drafts, round, failing, reasons, wanted: failing }}, repair: failing.length > 0 && round <= 2, llm_ok: $json.ok }} }}];""")
    w.if_true("Needs repair?", "={{ $json.repair }}")
    w.code("Repair call", f"""
const G = $('Gate (code)').first().json; const c = $json.ctx;
const SYSTEM = {json.dumps(prompt('s2_session_draft', 1))};
return [{{ json: {{ db_id: {DB}, cfg: {CFG}, workflow: 'S2', prompt_name: 's2_session_draft', prompt_version: 1,
  system: SYSTEM, schema: {json.dumps(SCHEMA)}, sensitive: false, pdf_b64: null, ctx: c,
  user: 'Redo ONLY these sessions; the previous answer failed the checks given.\\n' + G.sessions.filter(s => c.failing.includes(s.session_no))
    .map(s => 'S' + s.session_no + ' | Unit ' + s.unit_no + ' | ' + s.topic + ' | ' + s.co + ' | failed: ' + c.reasons[s.session_no].join('; ')).join('\\n') }} }}];""")
    w.sub("Gemini repair (logged)", "llm")
    w.code("Draft rows (code)", r"""
const G = $('Gate (code)').first().json; const c = $json.ctx;
if (c.failing.length) return [{ json: { ok: false, reason: 'AI draft still failing after 2 repairs: sessions ' + c.failing.join(', ') } }];
const rows = G.sessions.map(s => { const d = c.drafts[s.session_no];
  return [G.plan_id, s.session_no, s.date, s.unit_no, s.topic, s.co, d.objective, d.methodology, d.activity, d.assessment]; });
return [{ json: { ok: true, rows } }];""")
    w.if_true("Draft ok?", "={{ $json.ok }}")
    append(w, "Log DRAFT_FAILED", "s2_run_log", runlog("'DRAFT_FAILED'", "$json.reason"))
    append(w, "Save sessions", "s2_sessions", "$('Draft rows (code)').first().json.rows")
    append(w, "Plan DRAFT", "s2_lesson_plans", plan_row("'DRAFT'", note="'sessions ' + $('Gate (code)').first().json.sessions.length + ', spare slots ' + $('Gate (code)').first().json.spare_slots"))
    append(w, "Log GENERATED", "s2_run_log", runlog("'GENERATED'", "'sessions ' + $('Gate (code)').first().json.sessions.length"))
    notify(w, "Outbox: faculty review", "$('Request').first().json.faculty_email",
           "'Review lesson plan ' + $('Gate (code)').first().json.plan_id",
           "'Draft saved in tab s2_sessions. Review, edit if needed, then submit to the HoD. Link expires ' + "
           "$('Request').first().json.review_expires_at + ' (UTC).'", "$execution.resumeFormUrl", "Review the draft")
    w.add("Faculty review", "n8n-nodes-base.wait", 1.1, {
        "resume": "form", "formTitle": "Review the AI-drafted lesson plan",
        "formDescription": "Open the DB sheet, tab s2_sessions (your plan id). Edit objective / methodology / "
                           "activity / assessment if needed; dates, topics and COs come from the calendar and the "
                           "verified syllabus. Every rule is re-checked when you continue. Expires in 48 hours.",
        "formFields": {"values": [
            {"fieldLabel": "Your email", "fieldType": "email", "requiredField": True},
            {"fieldLabel": "Decision", "fieldType": "dropdown", "requiredField": True,
             "fieldOptions": {"values": [{"option": "Submit to HoD"}, {"option": "I edited the sheet - re-check"},
                                         {"option": "Withdraw this draft"}]}},
            {"fieldLabel": "Notes", "fieldType": "textarea"}]},
        "limitWaitTime": True, "limitType": "atSpecifiedTime",
        "maxDateAndTime": "={{ $('Request').first().json.review_expires_at }}", "options": {}},
        webhookId=_wid("review"))
    w.if_true("Review submitted?", "={{ !!$json['Your email'] }}")
    append(w, "Plan EXPIRED", "s2_lesson_plans", plan_row("'EXPIRED'", note="'faculty review link expired'"))
    w.if_true("Same faculty?", "={{ String($json['Your email']).trim().toLowerCase() === $('Request').first().json.faculty_email }}")
    w.if_true("Too many attempts?", "={{ $runIndex >= 2 }}")
    append(w, "Plan LOCKED", "s2_lesson_plans", plan_row("'LOCKED'", note="'3 wrong emails at faculty review'"))
    append(w, "Log wrong email", "s2_run_log", runlog("'IDENTITY_MISMATCH'", "$('Faculty review').last().json['Your email']"))
    w.if_true("Withdraw?", "={{ $('Faculty review').last().json.Decision === 'Withdraw this draft' }}")
    append(w, "Plan WITHDRAWN", "s2_lesson_plans", plan_row("'WITHDRAWN'", note="String($('Faculty review').last().json.Notes || '')"))
    w.http("Re-read sessions", "GET", f"={SHEETS}{{{{ {DB} }}}}/values/s2_sessions", "sheets")
    w.code("Re-check (code)", f"""
// Server re-runs every rule on what is in the sheet now (faculty may have edited it).
const METHODS = {json.dumps(METHODS)}; const G = $('Gate (code)').first().json;
const [h, ...rows] = $json.values || [[]];
const S = rows.map(r => Object.fromEntries(h.map((k, i) => [k, r[i] ?? '']))).filter(r => r.plan_id === G.plan_id)
  .sort((a, b) => Number(a.session_no) - Number(b.session_no));
const issues = []; const slots = new Set(G.slots); const seen = new Set();
if (S.length !== G.sessions.length) issues.push(`expected ${{G.sessions.length}} sessions, found ${{S.length}}`);
S.forEach((r, i) => {{
  const want = G.sessions[i] || {{}};
  if (Number(r.session_no) !== i + 1) issues.push(`session numbers must run 1..${{G.sessions.length}}`);
  if (!slots.has(r.date)) issues.push(`S${{r.session_no}}: ${{r.date}} is not a ${{G.class_days}} teaching day`);
  if (seen.has(r.date)) issues.push(`S${{r.session_no}}: date ${{r.date}} used twice`); seen.add(r.date);
  if (String(r.topic) !== want.topic || Number(r.unit_no) !== want.unit_no || r.co !== want.co) issues.push(`S${{r.session_no}}: unit/topic/CO differ from the verified syllabus`);
  if (!METHODS.includes(r.methodology)) issues.push(`S${{r.session_no}}: methodology not allowed`);
  if (!/^Students will be able to\\s+\\w+/i.test(r.objective)) issues.push(`S${{r.session_no}}: objective format`);
  for (const f of ['activity', 'assessment']) if (!String(r[f]).trim()) issues.push(`S${{r.session_no}}: ${{f}} empty`);
}});
const submit = $('Faculty review').last().json.Decision === 'Submit to HoD';
return [{{ json: {{ ok: issues.length === 0, submit, issues: issues.slice(0, 30), sessions: S }} }}];""")
    w.if_true("Pass and submit?", "={{ $json.ok && $json.submit }}")
    append(w, "Log RECHECK", "s2_run_log", runlog("$json.ok ? 'RECHECK_OK' : 'RECHECK_FAILED'", "$json.issues.join(' | ') || 'all rules pass'"))
    append(w, "Plan PENDING_HOD", "s2_lesson_plans", plan_row("'PENDING_HOD'", note="'faculty submitted; rules pass'"))
    label = ("('Lesson plan (S2) — ' + $('Gate (code)').first().json.course_code + ' — ' + "
             "$('Gate (code)').first().json.plan_id + ' — ' + $('Request').first().json.faculty_email)")
    hod_link = (f"'{HOD_FORM_URL}?item=' + encodeURIComponent({label}) + '&resume=' + "
                "encodeURIComponent($execution.resumeUrl)")
    notify(w, "Outbox: HoD", f"{CFG}.hod_email", f"'Approval needed: ' + {label}",
           "'All rules pass. Sessions in tab s2_sessions. Respond via the link (HoD only).'", hod_link,
           "Respond: Approve / Request changes / Reject")
    w.add("Wait for HoD", "n8n-nodes-base.wait", 1.1, {
        "resume": "webhook", "httpMethod": "POST", "limitWaitTime": True, "limitType": "atSpecifiedTime",
        "maxDateAndTime": "={{ $('Request').first().json.hod_expires_at }}", "options": {}},
        webhookId=_wid("hod"))
    w.code("HoD decision (code)", f"""
const b = $json.body || {{}}; const label = {label};
if (!$json.body) return [{{ json: {{ expired: true, valid: false }} }}];
const D = String(b.Decision || ''), C = String(b.Comment || '').trim();
const sameItem = String(b.item || '').trim() === label;
const okDecision = D === 'Approve' || (['Request changes', 'Reject'].includes(D) && C.length >= 5);
const valid = sameItem && okDecision;
const reason = !sameItem ? 'item label does not match this plan' : !['Approve', 'Request changes', 'Reject'].includes(D) ? 'unknown decision' : 'comment shorter than 5 characters';
return [{{ json: {{ expired: false, valid, decision: D, comment: C, reason: valid ? '' : reason }} }}];""")
    w.if_true("HoD expired?", "={{ $json.expired }}")
    append(w, "Plan HOD_EXPIRED", "s2_lesson_plans", plan_row("'HOD_EXPIRED'", note="'no HoD decision within 7 days'"))
    w.if_true("Valid HoD decision?", "={{ $json.valid }}")
    w.if_true("HoD approved?", "={{ $json.decision === 'Approve' }}")
    append(w, "Plan HOD_APPROVED", "s2_lesson_plans",
           plan_row("'HOD_APPROVED'", note="'HoD approved; Doc generation follows (S2b)'"))
    append(w, "Log HOD_APPROVED", "s2_run_log", runlog("'HOD_APPROVED'", "$('HoD decision (code)').last().json.comment || 'approved'"))
    w.add("Generate Doc (S2b)", "n8n-nodes-base.executeWorkflow", 1.2, {
        "workflowId": {"__rl": True, "value": "viitS2docgen0000", "mode": "id"},
        "options": {"waitForSubWorkflow": True}})
    w.add("Doc request", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("dq"), "name": "plan_id", "type": "string", "value": "={{ $('Gate (code)').first().json.plan_id }}"}]},
        "options": {}})
    append(w, "Plan HoD decision", "s2_lesson_plans",
           plan_row("($('HoD decision (code)').last().json.decision === 'Request changes' ? 'CHANGES_REQUESTED' : 'REJECTED')",
                    note="$('HoD decision (code)').last().json.comment"))

    # ---- audit trail: every status change -> s2_run_log; every HoD decision -> shared approvals tab
    def approvals(name: str, decision: str, note: str) -> str:
        return append(w, name, "approvals",
                      "[[ new Date().toISOString(), 'lesson_plan_s2', $('Gate (code)').first().json.plan_id, "
                      f"$('Request').first().json.faculty_email, {CFG}.hod_email, {decision}, {note} ]]")
    append(w, "Log final wrong email", "s2_run_log",
           runlog("'IDENTITY_MISMATCH'", "$('Faculty review').last().json['Your email'] + ' (3rd attempt, locked)'"))
    append(w, "Log LOCKED", "s2_run_log", runlog("'LOCKED'", "'3 wrong emails at faculty review'"))
    append(w, "Log EXPIRED", "s2_run_log", runlog("'EXPIRED'", "'faculty review link expired unused'"))
    append(w, "Log WITHDRAWN", "s2_run_log", runlog("'WITHDRAWN'", "String($('Faculty review').last().json.Notes || '')"))
    append(w, "Log SUBMITTED", "s2_run_log", runlog("'SUBMITTED_TO_HOD'", "'rules pass; HoD request sent (dry run)'"))
    append(w, "Log HOD_EXPIRED", "s2_run_log", runlog("'HOD_EXPIRED'", "'no HoD decision before the link expired'"))
    append(w, "Log HoD refused", "s2_run_log",
           runlog("'HOD_DECISION_REFUSED'", "$('HoD decision (code)').last().json.reason + ' (decision: ' + "
                  "$('HoD decision (code)').last().json.decision + '); HoD request re-sent'"))
    append(w, "Log HoD decision", "s2_run_log",
           runlog("($('HoD decision (code)').last().json.decision === 'Request changes' ? 'CHANGES_REQUESTED' : 'REJECTED')",
                  "$('HoD decision (code)').last().json.comment"))
    approvals("Approvals: decision",
              "($('HoD decision (code)').last().json.decision === 'Request changes' ? 'CHANGES_REQUESTED' : 'REJECTED')",
              "$('HoD decision (code)').last().json.comment")
    approvals("Approvals: APPROVED", "'APPROVED'", "$('HoD decision (code)').last().json.comment || ''")

    # edges
    w.link("Faculty: start from verified syllabus", "Request")
    w.chain("Test run", "Test input", "Request")
    w.chain("Request", "Get config", "Read inputs", "Gate checks (code)", "Gate passed?")
    w.link("Gate passed?", "Reserve version", 0)
    w.chain("Reserve version", "Read versions", "Gate (code)", "Draft call")
    w.link("Gate passed?", "Log BLOCKED", 1)
    w.chain("Draft call", "Gemini draft (logged)", "Check drafts (code)", "Needs repair?")
    w.link("Needs repair?", "Repair call", 0)
    w.chain("Repair call", "Gemini repair (logged)", "Check drafts (code)")
    w.link("Needs repair?", "Draft rows (code)", 1)
    w.chain("Draft rows (code)", "Draft ok?")
    w.link("Draft ok?", "Save sessions", 0)
    w.link("Draft ok?", "Log DRAFT_FAILED", 1)
    w.chain("Save sessions", "Plan DRAFT", "Log GENERATED", "Outbox: faculty review", "Faculty review",
            "Review submitted?")
    w.link("Review submitted?", "Same faculty?", 0)
    w.link("Review submitted?", "Plan EXPIRED", 1)
    w.link("Plan EXPIRED", "Log EXPIRED")
    w.link("Same faculty?", "Withdraw?", 0)
    w.link("Same faculty?", "Too many attempts?", 1)
    w.link("Too many attempts?", "Log final wrong email", 0)
    w.chain("Log final wrong email", "Plan LOCKED", "Log LOCKED")
    w.link("Too many attempts?", "Log wrong email", 1)
    w.link("Log wrong email", "Faculty review")
    w.link("Withdraw?", "Plan WITHDRAWN", 0)
    w.link("Plan WITHDRAWN", "Log WITHDRAWN")
    w.link("Withdraw?", "Re-read sessions", 1)
    w.chain("Re-read sessions", "Re-check (code)", "Pass and submit?")
    w.link("Pass and submit?", "Plan PENDING_HOD", 0)
    w.link("Pass and submit?", "Log RECHECK", 1)
    w.link("Log RECHECK", "Faculty review")
    w.chain("Plan PENDING_HOD", "Log SUBMITTED", "Outbox: HoD", "Wait for HoD", "HoD decision (code)", "HoD expired?")
    w.link("HoD expired?", "Plan HOD_EXPIRED", 0)
    w.link("Plan HOD_EXPIRED", "Log HOD_EXPIRED")
    w.link("HoD expired?", "Valid HoD decision?", 1)
    w.link("Valid HoD decision?", "HoD approved?", 0)
    w.link("Valid HoD decision?", "Log HoD refused", 1)
    w.link("Log HoD refused", "Outbox: HoD")
    w.link("HoD approved?", "Plan HOD_APPROVED", 0)
    w.link("HoD approved?", "Plan HoD decision", 1)
    w.chain("Plan HoD decision", "Log HoD decision", "Approvals: decision")
    w.chain("Plan HOD_APPROVED", "Log HOD_APPROVED", "Approvals: APPROVED", "Doc request", "Generate Doc (S2b)")
    for n, dy in (("Log BLOCKED", 260), ("Log DRAFT_FAILED", 260), ("Plan EXPIRED", 260),
                  ("Too many attempts?", 260), ("Plan LOCKED", 400), ("Log wrong email", 260),
                  ("Plan WITHDRAWN", -260), ("Log RECHECK", 260), ("Plan HOD_EXPIRED", -260),
                  ("Plan HoD decision", 260), ("Repair call", 260),
                  ("Gemini repair (logged)", 260)):
        w.nudge(n, dy)
    _rewire_notify(w)
    return w


def build_s2_setup() -> WF:
    w = WF("s2_setup", "78 Util: S2 setup (tabs)")
    w.add("Run", "n8n-nodes-base.manualTrigger", 1, {})
    w.sub("Get config", "config")
    w.http("Sheet tabs", "GET", f"={SHEETS}{{{{ $json.db_id }}}}?fields=sheets.properties.title", "sheets")
    w.code("Missing tabs", f"""
const TABS = {json.dumps(TABS)};
const have = new Set($json.sheets.map(s => s.properties.title));
const add = Object.keys(TABS).filter(t => !have.has(t));
return [{{ json: {{ add, req: {{ requests: add.map(title => ({{ addSheet: {{ properties: {{ title, gridProperties: {{ frozenRowCount: 1 }} }} }} }})) }},
  values: {{ valueInputOption: 'RAW', data: add.map(t => ({{ range: t + '!A1', values: [TABS[t]] }})) }} }} }}];""")
    w.if_true("Any to add?", "={{ $json.add.length > 0 }}")
    w.http("Add tabs", "POST", f"={SHEETS}{{{{ {DB} }}}}:batchUpdate", "sheets",
           json_body="={{ JSON.stringify($('Missing tabs').first().json.req) }}")
    w.http("Write headers", "POST", f"={SHEETS}{{{{ {DB} }}}}/values:batchUpdate", "sheets",
           json_body="={{ JSON.stringify($('Missing tabs').first().json.values) }}")
    w.code("Result", "return [{ json: { result: JSON.stringify({ tabs_added: $('Missing tabs').first().json.add }) } }];")
    w.chain("Run", "Get config", "Sheet tabs", "Missing tabs", "Any to add?")
    w.link("Any to add?", "Add tabs", 0)
    w.link("Any to add?", "Result", 1)
    w.chain("Add tabs", "Write headers", "Result")
    return w


def build_s2_seed_versions() -> WF:
    """One-off: reserve every version number already used (in s2_lesson_plans OR s2_run_log) so the
    new allocator never hands one out again. Idempotent: only adds numbers not yet reserved."""
    WF_IDS["s2_seed"] = "viit78s2seedver0"
    w = WF("s2_seed", "78 Util: seed s2_versions with already-used versions")
    w.add("Run", "n8n-nodes-base.manualTrigger", 1, {})
    w.sub("Get config", "config")
    w.http("Read", "GET", "=" + batchget_url(["s2_lesson_plans", "s2_run_log", "s2_versions"], db="$json.db_id")[1:], "sheets")
    w.code("Missing versions", JS_TABLES + r"""
const T = tables($json); const used = {};
for (const r of [...T.s2_lesson_plans, ...T.s2_run_log]) { const m = String(r.plan_id || '').match(/^(.+)-S2-v(\d+)$/); if (m) used[m[1]] = Math.max(used[m[1]] || 0, Number(m[2])); }
const rows = [];
for (const [c, max] of Object.entries(used)) {
  const have = T.s2_versions.filter(v => v.course_code === c).length;
  for (let n = have + 1; n <= max; n++) rows.push([c, `LEGACY-v${n}`, '', new Date().toISOString(), 'used before the allocator existed']);
}
return [{ json: { rows, result: JSON.stringify({ used, added: rows.length }) } }];""")
    w.if_true("Any?", "={{ $json.rows.length > 0 }}")
    append(w, "Append", "s2_versions", "$('Missing versions').first().json.rows")
    w.code("Result", "return [{ json: { result: $('Missing versions').first().json.result } }];")
    w.chain("Run", "Get config", "Read", "Missing versions", "Any?")
    w.link("Any?", "Append", 0)
    w.link("Any?", "Result", 1)
    w.link("Append", "Result")
    return w


if __name__ == "__main__":
    print(build_s2_setup().dump(), build_s2().dump(), build_s2_seed_versions().dump())
