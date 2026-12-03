"""M1: Lesson plan & course file. AI drafts text; Code nodes own every number and check."""

from __future__ import annotations

import json
import uuid

from n8nlib import CFG, DB, JS_TABLES, WF, append_url, batchget_url, llm_input_js

METHODS = ["Lecture", "Lecture + demo", "Problem solving", "Think-pair-share",
           "Flipped / discussion", "Quiz"]
POS = [f"PO{i}" for i in range(1, 13)]
DRIVE = "https://www.googleapis.com/drive/v3/files"

SCHEMA_EXTRACT = {
    "type": "object", "required": ["units", "course_outcomes"],
    "properties": {
        "units": {"type": "array", "items": {"type": "object",
                  "required": ["unit_no", "unit_title", "topics", "co"],
                  "properties": {
                      "unit_no": {"type": "integer"}, "unit_title": {"type": "string"},
                      "co": {"type": "string"},
                      "topics": {"type": "array", "items": {"type": "object",
                                 "required": ["topic", "hours"],
                                 "properties": {"topic": {"type": "string"},
                                                "hours": {"type": "integer"},
                                                "hours_estimated": {"type": "boolean"}}}}}}},
        "course_outcomes": {"type": "array", "items": {"type": "object",
                            "required": ["co_id", "statement"],
                            "properties": {"co_id": {"type": "string"},
                                           "statement": {"type": "string"}}}}}}
SCHEMA_SESSIONS = {
    "type": "object", "required": ["sessions"],
    "properties": {"sessions": {"type": "array", "items": {
        "type": "object",
        "required": ["session_no", "learning_outcome", "teaching_method", "activity",
                     "assessment"],
        "properties": {"session_no": {"type": "integer"},
                       "learning_outcome": {"type": "string"},
                       "teaching_method": {"type": "string", "enum": METHODS},
                       "activity": {"type": "string"}, "assessment": {"type": "string"}}}}}}
SCHEMA_COPO = {
    "type": "object", "required": ["rows"],
    "properties": {"rows": {"type": "array", "items": {
        "type": "object", "required": ["co_id", *POS, "justification"],
        "properties": {"co_id": {"type": "string"}, "justification": {"type": "string"},
                       **{p: {"type": "integer", "minimum": 0, "maximum": 3} for p in POS}}}}}}

FORM = "$('Faculty: start lesson plan')"


def field(label: str, ftype: str, **kw) -> dict:
    f = {"fieldLabel": label, "fieldType": ftype, **kw}
    if ftype == "dropdown":
        f["fieldOptions"] = {"values": [{"option": o} for o in kw.pop("opts")]}
        f.pop("opts", None)
    return f


def html_field(expr: str) -> dict:
    return {"fieldType": "html", "elementName": "info", "html": expr}


def form_page(w: WF, name: str, title: str, html_expr: str, options: list[str]) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "formFields": {"values": [html_field(html_expr),
                                  field("Decision", "dropdown", opts=options,
                                        requiredField=True)]},
        "options": {"formTitle": title, "buttonLabel": "Continue"}},
        webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "m1" + name)))


def form_end(w: WF, name: str, title: str, msg_expr: str) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "operation": "completion", "completionTitle": title, "completionMessage": msg_expr,
        "options": {}}, webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "m1" + name)))


def build_m1() -> WF:
    w = WF("m1", "M1 Lesson Plan & Course File")
    w.add("Faculty: start lesson plan", "n8n-nodes-base.formTrigger", 2.3, {
        "formTitle": "VIIT Lesson Plan & Course File (synthetic demo)",
        "formDescription": "AI drafts, rules check, you edit, HoD approves. Synthetic data only.",
        "formFields": {"values": [
            field("Faculty email", "email", requiredField=True),
            field("Course code", "dropdown", opts=["SYN-CS301", "TST101"], requiredField=True),
            field("Syllabus PDF (optional; leave empty to use the stored syllabus)", "file",
                  acceptFileTypes=".pdf", multipleFiles=False)]},
        "options": {}}, webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "m1trigger")))

    w.code("Read upload", r"""
const item = $input.first();
const keys = Object.keys(item.binary || {});
let pdf_b64 = null;
if (keys.length) {
  const buf = await this.helpers.getBinaryDataBuffer(0, keys[0]);
  if (buf.length > 8 * 1024 * 1024) throw new Error('PDF over 8 MB');
  if (buf.subarray(0, 5).toString() !== '%PDF-') throw new Error('Not a PDF file');
  pdf_b64 = buf.toString('base64');
}
return [{ json: { faculty_email: item.json['Faculty email'].trim().toLowerCase(),
                  course_code: item.json['Course code'], pdf_b64 } }];""")
    w.sub("Get config", "config")
    w.http("Load course data", "GET", batchget_url(
        ["courses", "syllabus", "course_outcomes", "program_outcomes", "calendar",
         "lesson_plans"]), "sheets")
    w.code("Prepare data", JS_TABLES + r"""
const up = $('Read upload').first().json;
const T = tables($json);
const code = up.course_code;
const course = T.courses.find(c => c.course_code === code);
if (!course) throw new Error('Unknown course ' + code);
const units = {};
for (const r of T.syllabus.filter(r => r.course_code === code)) {
  const u = units[r.unit_no] ||= { unit_no: Number(r.unit_no), unit_title: r.unit_title, co: r.co, topics: [] };
  u.topics.push({ topic: r.topic, hours: Number(r.hours) });
}
const versions = new Set(T.lesson_plans.filter(r => r.course_code === code).map(r => r.plan_id));
return [{ json: {
  course, faculty_email: up.faculty_email, need_extract: !!up.pdf_b64,
  stored_units: Object.values(units).sort((a, b) => a.unit_no - b.unit_no),
  cos: T.course_outcomes.filter(r => r.course_code === code),
  pos: T.program_outcomes, calendar: T.calendar, version: versions.size + 1 } }];""")
    w.if_true("PDF uploaded?", "={{ $json.need_extract }}")
    w.code("Extraction call", llm_input_js(
        "syllabus_extract", 1,
        "return 'Extract the syllabus of course ' + $json.course.course_code + ' (' + "
        "$json.course.course_name + '). Contact hours in total: ' + $json.course.lecture_hours;",
        SCHEMA_EXTRACT, workflow="M1", pdf_js="$('Read upload').first().json.pdf_b64"))
    w.sub("LLM: extract syllabus", "llm")
    w.code("Syllabus checks", JS_TABLES + r"""
// Rules (code decides): structure, hours total, CO references.
const P = $('Prepare data').first().json;
const fromPdf = 'ok' in $json;
let units = P.stored_units, cos = P.cos, issues = [];
if (fromPdf) {
  if (!$json.ok) issues.push('AI extraction failed (' + $json.error + '). Leave the PDF empty to use the stored syllabus.');
  else {
    units = $json.data.units.map(u => ({ ...u, topics: u.topics.map(t => ({ topic: t.topic, hours: Number(t.hours) })) }));
    if ($json.data.course_outcomes.length) cos = $json.data.course_outcomes;
  }
}
const coIds = new Set(cos.map(c => c.co_id));
const notes = [];
// Syllabus prints no unit->CO map: default unit N -> CO N only when counts match; shown for confirmation.
if (units.some(u => !u.co) && units.length === cos.length) {
  units.forEach((u, i) => { if (!u.co) { u.co = cos[i].co_id; notes.push(`Unit ${u.unit_no} -> ${u.co} assumed by position (not printed in the PDF): confirm or cancel`); } });
}
let total = 0;
for (const u of units) {
  if (!u.topics.length) issues.push(`Unit ${u.unit_no} has no topics`);
  for (const t of u.topics) {
    if (!Number.isInteger(t.hours) || t.hours < 1) issues.push(`Unit ${u.unit_no} "${t.topic}": hours must be a whole number >= 1`);
    total += t.hours || 0;
  }
  if (!coIds.has(u.co)) issues.push(`Unit ${u.unit_no}: CO "${u.co}" is not in the course outcomes`);
}
const want = Number(P.course.lecture_hours);
if (total !== want) issues.push(`Topic hours add up to ${total}, course has ${want} lecture hours`);
const rows = units.map(u => `<tr><td>${u.unit_no}</td><td>${esc(u.unit_title)}</td><td>${esc(u.co)}</td><td>${u.topics.map(t => esc(t.topic) + ' (' + t.hours + 'h)').join('<br>')}</td></tr>`).join('');
const html = `<p><b>${esc(P.course.course_code)} ${esc(P.course.course_name)}</b>, source: ${fromPdf ? 'your PDF (AI extracted)' : 'stored syllabus'}, total ${total}h</p>
<table border="1" cellpadding="4" style="border-collapse:collapse;font-size:13px"><tr><th>Unit</th><th>Title</th><th>CO</th><th>Topics</th></tr>${rows}</table>
${notes.length ? '<p style="color:#a60">' + notes.map(esc).join('<br>') + '</p>' : ''}
<p>${issues.length ? '<b style="color:#b00">Rule check failed:</b><br>' + issues.map(esc).join('<br>') : '<b style="color:#070">All syllabus rules pass.</b>'}</p>`;
return [{ json: { units, cos, total, issues, html, ok: issues.length === 0 } }];""")
    form_page(w, "Confirm syllabus", "Step 1 of 3: confirm the syllabus",
              "={{ $json.html }}", ["Confirm syllabus", "Cancel"])
    w.if_true("Confirmed and rules pass?",
              "={{ $json.Decision === 'Confirm syllabus' && $('Syllabus checks').first().json.ok }}")
    form_end(w, "Stopped", "Stopped",
             "Nothing was saved. Fix the syllabus (or leave the PDF empty) and start again.")

    w.code("Allocate sessions", r"""
// Rules: one 1-hour session per class day, in syllabus order, from the academic calendar.
const P = $('Prepare data').first().json;
const S = $('Syllabus checks').first().json;
const days = String(P.course.class_days).split(',').map(s => s.trim());
const slots = P.calendar.filter(r => r.type === 'teaching' && days.includes(r.day)).map(r => r.date);
const sessions = []; let n = 0;
for (const u of S.units) for (const t of u.topics) for (let h = 1; h <= t.hours; h++) {
  n++;
  sessions.push({ session_no: n, date: slots[n - 1] || '', unit_no: u.unit_no, co: u.co,
                  topic: t.topic + (t.hours > 1 ? ` (part ${h}/${t.hours})` : '') });
}
if (n > slots.length) throw new Error(`Need ${n} class slots, calendar has only ${slots.length}`);
return [{ json: { sessions, spare_slots: slots.length - n, slots } }];""")
    w.code("Sessions call", llm_input_js(
        "lesson_plan_draft", 1,
        "const P = $('Prepare data').first().json;"
        "return 'Course: ' + P.course.course_code + ' ' + P.course.course_name + '\\nSessions:\\n' + "
        "$json.sessions.map(s => 'S' + s.session_no + ' | Unit ' + s.unit_no + ' | ' + s.topic + ' | ' + s.co).join('\\n');",
        SCHEMA_SESSIONS, workflow="M1",
        ctx_js="{ sessions: $json.sessions, wanted: $json.sessions.map(s => s.session_no), drafts: {}, round: 0 }"))
    w.sub("LLM: draft sessions", "llm")
    w.code("Merge + check sessions", f"""
const METHODS = {json.dumps(METHODS)};
const ctx = $json.ctx; const drafts = {{ ...ctx.drafts }};
const got = ($json.ok && $json.data && Array.isArray($json.data.sessions)) ? $json.data.sessions : [];
for (const g of got) if (ctx.wanted.includes(Number(g.session_no))) drafts[g.session_no] = g;
const failing = [], reasons = {{}};
for (const s of ctx.sessions) {{
  const d = drafts[s.session_no]; const p = [];
  if (!d) p.push('missing');
  else {{
    if (!METHODS.includes(d.teaching_method)) p.push('teaching_method must be one of: ' + METHODS.join(' | '));
    for (const f of ['learning_outcome', 'activity', 'assessment']) if (!String(d[f] || '').trim()) p.push(f + ' is empty');
    if (String(d.activity || '').split(/\\s+/).length > 40) p.push('activity over 40 words');
  }}
  if (p.length) {{ failing.push(s.session_no); reasons[s.session_no] = p; }}
}}
const round = ctx.round + 1;
return [{{ json: {{ ctx: {{ ...ctx, drafts, round, failing, reasons }}, needs_repair: failing.length > 0 && round <= 2 }} }}];""")
    w.if_true("Needs repair?", "={{ $json.needs_repair }}")
    w.code("Repair call", llm_input_js(
        "lesson_plan_draft", 1,
        "const c = $json.ctx;"
        "return 'Redo ONLY these sessions; the previous answer failed the checks given.\\n' + "
        "c.sessions.filter(s => c.failing.includes(s.session_no)).map(s => 'S' + s.session_no + "
        "' | Unit ' + s.unit_no + ' | ' + s.topic + ' | ' + s.co + ' | failed: ' + c.reasons[s.session_no].join('; ')).join('\\n');",
        SCHEMA_SESSIONS, workflow="M1",
        ctx_js="{ ...$json.ctx, wanted: $json.ctx.failing }"))
    w.sub("LLM: repair sessions", "llm")

    w.code("CO-PO call", llm_input_js(
        "co_po_suggest", 1,
        "const P = $('Prepare data').first().json; const S = $('Syllabus checks').first().json;"
        "return 'Course outcomes:\\n' + S.cos.map(c => c.co_id + ': ' + c.statement).join('\\n') + "
        "'\\n\\nProgram outcomes:\\n' + P.pos.map(p => p.po_id + ': ' + p.statement).join('\\n');",
        SCHEMA_COPO, workflow="M1", ctx_js="$json.ctx"))
    w.sub("LLM: suggest CO-PO", "llm")
    w.code("Draft rows", JS_TABLES + f"""
// Code decides: CO-PO validity + averages; build the DRAFT rows.
const POS = {json.dumps(POS)};
const P = $('Prepare data').first().json; const S = $('Syllabus checks').first().json;
const ctx = $json.ctx; const issues = [];
const plan_id = `${{P.course.course_code}}-LP-v${{P.version}}`;
const ai = ($json.ok && $json.data) ? $json.data.rows : [];
if (!$json.ok) issues.push('CO-PO suggestion failed; fill the co_po rows yourself');
const copo = S.cos.map(c => {{
  const r = ai.find(x => x.co_id === c.co_id) || {{}};
  return [plan_id, c.co_id, ...POS.map(p => {{
    const v = r[p]; if (Number.isInteger(v) && v >= 0 && v <= 3) return v;
    issues.push(`${{c.co_id}}/${{p}}: no valid level`); return '';
  }}), r.justification || ''];
}});
for (const n of ctx.failing) issues.push(`Session ${{n}}: ${{ctx.reasons[n].join('; ')}}`);
const sessions = ctx.sessions.map(s => {{ const d = ctx.drafts[s.session_no] || {{}};
  return [plan_id, s.session_no, s.date, s.unit_no, s.topic, s.co,
          d.learning_outcome || '', d.teaching_method || '', d.activity || '', d.assessment || '']; }});
const now = new Date().toISOString();
return [{{ json: {{ plan_id, issues, sessions, copo,
  plan_row: [plan_id, P.course.course_code, P.version, 'DRAFT', P.faculty_email, now, '', '', issues.length + ' open issues'],
  sheet_url: 'https://docs.google.com/spreadsheets/d/' + {DB} + '/edit' }} }}];""")
    w.http("Save sessions", "POST", append_url("lesson_plan_sessions"), "sheets",
           json_body="={{ JSON.stringify({ values: $('Draft rows').first().json.sessions }) }}")
    w.http("Save CO-PO", "POST", append_url("co_po"), "sheets",
           json_body="={{ JSON.stringify({ values: $('Draft rows').first().json.copo }) }}")
    w.http("Save plan (DRAFT)", "POST", append_url("lesson_plans"), "sheets",
           json_body="={{ JSON.stringify({ values: [$('Draft rows').first().json.plan_row] }) }}")
    form_page(w, "Review and edit draft", "Step 2 of 3: review and edit the draft", (
        "={{ (() => { const d = $('Draft rows').first().json; return "
        "'<p>Draft <b>' + d.plan_id + '</b> is saved (status DRAFT).</p>"
        "<p>Open the <a target=\"_blank\" href=\"' + d.sheet_url + '\">database sheet</a>. In tab "
        "<b>lesson_plan_sessions</b> edit rows with plan_id ' + d.plan_id + ' (learning outcome, method, "
        "activity, assessment). In tab <b>co_po</b> adjust levels 0-3. Dates and topics come from the "
        "calendar and syllabus: change them only if you must; the rules re-check everything.</p>' + "
        "(d.issues.length ? '<p style=\"color:#b00\"><b>Open issues:</b><br>' + d.issues.join('<br>') + '</p>' "
        ": '<p style=\"color:#070\">AI draft passed all checks.</p>') })() }}"),
        ["Submit to HoD", "Cancel draft"])
    w.if_true("Submit?", "={{ $json.Decision === 'Submit to HoD' }}")
    form_end(w, "Draft kept", "Draft kept",
             "The draft stays in the sheet as DRAFT. Nothing was sent.")
    w.http("Re-read draft", "GET", batchget_url(["lesson_plan_sessions", "co_po"]), "sheets")
    w.code("Re-check rules", JS_TABLES + f"""
const METHODS = {json.dumps(METHODS)}; const POS = {json.dumps(POS)};
const P = $('Prepare data').first().json; const S = $('Syllabus checks').first().json;
const A = $('Allocate sessions').first().json; const cfg = {CFG};
const plan_id = $('Draft rows').first().json.plan_id;
const T = tables($json); const issues = [];
const ses = T.lesson_plan_sessions.filter(r => r.plan_id === plan_id).sort((a, b) => a.session_no - b.session_no);
if (ses.length !== S.total) issues.push(`Expected ${{S.total}} sessions, found ${{ses.length}}`);
const slots = new Set(A.slots); const seen = new Set();
ses.forEach((r, i) => {{
  if (Number(r.session_no) !== i + 1) issues.push(`Session numbers must run 1..${{S.total}} (row ${{i + 1}} has ${{r.session_no}})`);
  if (!slots.has(r.date)) issues.push(`S${{r.session_no}}: ${{r.date}} is not a class day for this course`);
  if (seen.has(r.date)) issues.push(`S${{r.session_no}}: date ${{r.date}} used twice`); seen.add(r.date);
  if (!METHODS.includes(r.teaching_method)) issues.push(`S${{r.session_no}}: method must be one of ${{METHODS.join(' | ')}}`);
  for (const f of ['learning_outcome', 'activity', 'assessment']) if (!String(r[f]).trim()) issues.push(`S${{r.session_no}}: ${{f}} empty`);
}});
// every syllabus topic gets exactly its hours
for (const u of S.units) for (const t of u.topics) {{
  const n = ses.filter(r => String(r.topic).replace(/ \\(part \\d+\\/\\d+\\)$/, '') === t.topic).length;
  if (n !== t.hours) issues.push(`Topic "${{t.topic}}" has ${{n}} sessions, syllabus says ${{t.hours}}`);
}}
const cp = T.co_po.filter(r => r.plan_id === plan_id);
for (const c of S.cos) {{
  const r = cp.find(x => x.co_id === c.co_id);
  if (!r) {{ issues.push(`CO-PO row missing for ${{c.co_id}}`); continue; }}
  for (const p of POS) if (!['0','1','2','3'].includes(String(r[p]).trim())) issues.push(`CO-PO ${{c.co_id}}/${{p}} must be 0-3`);
}}
const avg = Object.fromEntries(POS.map(p => {{
  const v = cp.map(r => Number(r[p])).filter(x => x > 0);
  return [p, v.length ? Math.round(100 * v.reduce((a, b) => a + b, 0) / v.length) / 100 : '-'];
}}));   // TODO(VIIT): confirm the averaging rule (mean of non-zero levels used here)
const self = P.faculty_email === String(cfg.hod_email).toLowerCase();
if (self && cfg.demo_allow_self_approval !== 'TRUE') issues.push('Faculty email equals the HoD email: no self-approval');
const html = issues.length ? '<p style="color:#b00"><b>Rule check failed:</b><br>' + issues.slice(0, 40).map(esc).join('<br>') + (issues.length > 40 ? '<br>...' : '') + '</p>' : '';
return [{{ json: {{ ok: issues.length === 0, issues, html, ses, cp, avg, plan_id }} }}];""")
    w.if_true("Rules pass?", "={{ $json.ok }}")
    form_page(w, "Fix issues", "Rules failed: fix the sheet and re-check",
              "={{ $json.html }}", ["I fixed them: re-check", "Cancel"])
    w.if_true("Re-check?", "={{ $json.Decision === 'I fixed them: re-check' }}")

    w.code("Render course file", JS_TABLES + f"""
// Template v1 (layout = code, AI only filled cells). TODO(VIIT): real course-file template.
const POS = {json.dumps(POS)};
const P = $('Prepare data').first().json; const S = $('Syllabus checks').first().json;
const R = $json; const cfg = {CFG}; const c = P.course;
const th = 'style="border:1px solid #444;padding:4px;background:#eee"', td = 'style="border:1px solid #444;padding:4px"';
const tbl = (head, rows) => `<table style="border-collapse:collapse;width:100%"><tr>${{head.map(h => `<th ${{th}}>${{esc(h)}}</th>`).join('')}}</tr>${{rows.map(r => `<tr>${{r.map(x => `<td ${{td}}>${{esc(x)}}</td>`).join('')}}</tr>`).join('')}}</table>`;
const html = `<html><body style="font-family:Arial;font-size:10pt">
<h2 style="text-align:center">${{esc(cfg.institution)}}</h2>
<h3 style="text-align:center">Course File and Lesson Plan</h3>
${{tbl(['Course', 'Department', 'Semester / Section', 'Academic year', 'Faculty', 'Plan id'],
     [[c.course_code + ' ' + c.course_name, c.department, c.semester + ' / ' + c.section, cfg.academic_year, c.faculty_name + ' (' + P.faculty_email + ')', R.plan_id]])}}
<h3>1. Course outcomes</h3>${{tbl(['CO', 'Statement'], S.cos.map(x => [x.co_id, x.statement]))}}
<h3>2. Syllabus</h3>${{tbl(['Unit', 'Title', 'CO', 'Topics (hours)'], S.units.map(u => [u.unit_no, u.unit_title, u.co, u.topics.map(t => t.topic + ' (' + t.hours + ')').join('; ')]))}}
<h3>3. CO-PO mapping (3 strong, 2 moderate, 1 slight)</h3>
${{tbl(['CO', ...POS], [...R.cp.map(r => [r.co_id, ...POS.map(p => r[p])]), ['Average', ...POS.map(p => R.avg[p])]])}}
<h3>4. Session-wise lesson plan</h3>
${{tbl(['S.No', 'Date', 'Unit', 'Topic', 'CO', 'Learning outcome', 'Method', 'Activity', 'Assessment'],
     R.ses.map(r => [r.session_no, r.date, r.unit_no, r.topic, r.co, r.learning_outcome, r.teaching_method, r.activity, r.assessment]))}}
<p>Prepared by: ${{esc(c.faculty_name)}} &nbsp;&nbsp; Approved by HoD: pending &nbsp;&nbsp; Template v1</p>
</body></html>`;
const meta = {{ name: R.plan_id + ' Course File (DRAFT)', mimeType: 'application/vnd.google-apps.document', parents: [cfg.folder_drafts] }};
const B = 'viit_boundary_7f3a';
const multipart = `--${{B}}\\r\\nContent-Type: application/json; charset=UTF-8\\r\\n\\r\\n${{JSON.stringify(meta)}}\\r\\n--${{B}}\\r\\nContent-Type: text/html; charset=UTF-8\\r\\n\\r\\n${{html}}\\r\\n--${{B}}--`;
return [{{ json: {{ multipart }} }}];""")
    w.http("Create Google Doc", "POST",
           "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
           "&fields=id,webViewLink", "drive", raw_body="={{ $json.multipart }}",
           raw_type="multipart/related; boundary=viit_boundary_7f3a")
    w.http("Save plan (SUBMITTED)", "POST", append_url("lesson_plans"), "sheets", json_body=(
        "={{ JSON.stringify({ values: [[ $('Re-check rules').first().json.plan_id, "
        "$('Prepare data').first().json.course.course_code, $('Prepare data').first().json.version, "
        "'SUBMITTED', $('Prepare data').first().json.faculty_email, new Date().toISOString(), "
        "$('Create Google Doc').first().json.webViewLink, '', 'rules passed' ]] }) }}"))
    form_end(w, "Submitted", "Submitted to HoD",
             "={{ 'Rules passed. ' + $('Re-check rules').first().json.plan_id + "
             "' was sent to the HoD for approval. Draft: ' + "
             "$('Create Google Doc').first().json.webViewLink }}")
    w.add("HoD approval (Gmail)", "n8n-nodes-base.gmail", 2.1, {
        "operation": "sendAndWait",
        "sendTo": f"={{{{ {CFG}.hod_email }}}}",
        "subject": "={{ 'Approval needed: lesson plan ' + $('Re-check rules').first().json.plan_id }}",
        "message": ("={{ 'Faculty: ' + $('Prepare data').first().json.faculty_email + '\\n"
                    "Course: ' + $('Prepare data').first().json.course.course_code + '\\n"
                    "All rule checks passed.\\nDraft course file: ' + "
                    "$('Create Google Doc').first().json.webViewLink }}"),
        "approvalOptions": {"values": {"approvalType": "double", "approveLabel": "Approve",
                                       "disapproveLabel": "Reject"}},
        "options": {"appendAttribution": False}}, creds=["gmail"],
        webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "m1gmail")))
    w.if_true("Approved?", "={{ $json.data.approved }}")
    doc = "$('Create Google Doc').first().json.id"
    w.http("Move to Released", "PATCH",
           f"={DRIVE}/{{{{ {doc} }}}}?addParents={{{{ {CFG}.folder_released }}}}"
           f"&removeParents={{{{ {CFG}.folder_drafts }}}}&fields=id,webViewLink", "drive",
           json_body="={{ JSON.stringify({ name: $('Re-check rules').first().json.plan_id + "
                     "' Course File (APPROVED)' }) }}")
    w.http("Export PDF", "GET", f"={DRIVE}/{{{{ {doc} }}}}/export?mimeType=application/pdf",
           "drive", file_response=True)
    w.add("Upload PDF", "n8n-nodes-base.googleDrive", 3, {
        "name": "={{ $('Re-check rules').first().json.plan_id + ' Course File (APPROVED).pdf' }}",
        "driveId": {"__rl": True, "value": "My Drive", "mode": "list",
                    "cachedResultName": "My Drive"},
        "folderId": {"__rl": True, "value": f"={{{{ {CFG}.folder_released }}}}", "mode": "id"},
        "inputDataFieldName": "data", "options": {}}, creds=["drive"])
    w.http("Save plan (APPROVED)", "POST", append_url("lesson_plans"), "sheets", json_body=(
        "={{ JSON.stringify({ values: [[ $('Re-check rules').first().json.plan_id, "
        "$('Prepare data').first().json.course.course_code, $('Prepare data').first().json.version, "
        "'APPROVED', $('Prepare data').first().json.faculty_email, new Date().toISOString(), "
        "$('Move to Released').first().json.webViewLink, "
        "'https://drive.google.com/file/d/' + $('Upload PDF').first().json.id + '/view', 'locked' ]] }) }}"))
    w.http("Log approval", "POST", append_url("approvals"), "sheets", json_body=(
        f"={{{{ JSON.stringify({{ values: [[ new Date().toISOString(), 'lesson_plan', "
        f"$('Re-check rules').first().json.plan_id, $('Prepare data').first().json.faculty_email, "
        f"{CFG}.hod_email, 'APPROVED', '' ]] }}) }}}}"))
    w.http("Save plan (REJECTED)", "POST", append_url("lesson_plans"), "sheets", json_body=(
        "={{ JSON.stringify({ values: [[ $('Re-check rules').first().json.plan_id, "
        "$('Prepare data').first().json.course.course_code, $('Prepare data').first().json.version, "
        "'REJECTED', $('Prepare data').first().json.faculty_email, new Date().toISOString(), "
        "$('Create Google Doc').first().json.webViewLink, '', 'HoD rejected' ]] }) }}"))
    w.http("Log rejection", "POST", append_url("approvals"), "sheets", json_body=(
        f"={{{{ JSON.stringify({{ values: [[ new Date().toISOString(), 'lesson_plan', "
        f"$('Re-check rules').first().json.plan_id, $('Prepare data').first().json.faculty_email, "
        f"{CFG}.hod_email, 'REJECTED', '' ]] }}) }}}}"))

    # ---- edges ----
    w.chain("Faculty: start lesson plan", "Read upload", "Get config", "Load course data",
            "Prepare data", "PDF uploaded?")
    w.link("PDF uploaded?", "Extraction call", 0)
    w.link("PDF uploaded?", "Syllabus checks", 1)
    w.chain("Extraction call", "LLM: extract syllabus", "Syllabus checks", "Confirm syllabus",
            "Confirmed and rules pass?")
    w.link("Confirmed and rules pass?", "Allocate sessions", 0)
    w.link("Confirmed and rules pass?", "Stopped", 1)
    w.chain("Allocate sessions", "Sessions call", "LLM: draft sessions",
            "Merge + check sessions", "Needs repair?")
    w.link("Needs repair?", "Repair call", 0)
    w.chain("Repair call", "LLM: repair sessions", "Merge + check sessions")
    w.link("Needs repair?", "CO-PO call", 1)
    w.chain("CO-PO call", "LLM: suggest CO-PO", "Draft rows", "Save sessions", "Save CO-PO",
            "Save plan (DRAFT)", "Review and edit draft", "Submit?")
    w.link("Submit?", "Re-read draft", 0)
    w.link("Submit?", "Draft kept", 1)
    w.chain("Re-read draft", "Re-check rules", "Rules pass?")
    w.link("Rules pass?", "Render course file", 0)
    w.link("Rules pass?", "Fix issues", 1)
    w.chain("Fix issues", "Re-check?")
    w.link("Re-check?", "Re-read draft", 0)
    w.link("Re-check?", "Draft kept", 1)
    w.chain("Render course file", "Create Google Doc", "Save plan (SUBMITTED)")
    w.link("Save plan (SUBMITTED)", "Submitted")
    w.link("Save plan (SUBMITTED)", "HoD approval (Gmail)")
    w.chain("HoD approval (Gmail)", "Approved?")
    w.link("Approved?", "Move to Released", 0)
    w.chain("Move to Released", "Export PDF", "Upload PDF", "Save plan (APPROVED)", "Log approval")
    w.link("Approved?", "Save plan (REJECTED)", 1)
    w.chain("Save plan (REJECTED)", "Log rejection")
    for n, dy in (("Submitted", -220), ("Stopped", 220), ("Draft kept", 220), ("Fix issues", 220),
                  ("Re-check?", 220), ("Save plan (REJECTED)", 220), ("Log rejection", 220),
                  ("Repair call", 220), ("LLM: repair sessions", 220)):
        w.nudge(n, dy)
    return w
