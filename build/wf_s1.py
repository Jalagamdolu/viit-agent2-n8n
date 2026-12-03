"""S1 Syllabus Extraction (new, separate from M1) + its one-off setup utility.

Entry: Google Drive Trigger (Syllabus Inbox) | Webhook (header token) | Manual test run.
All entries -> one pipeline: identity check -> duplicate guard (Drive file id) -> download ->
Gemini (via the existing, unmodified 02 LLM sub-workflow) -> deterministic validation in code ->
save extraction + gaps to Sheets -> notify (dry run by default) -> expiring verification form.
"""

from __future__ import annotations

import json
import sys
import uuid

from n8nlib import CFG, WF, WF_IDS, prompt

WF_IDS.update(s1="viitS1syllabus00", s1_setup="viit79s1setup000")
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
DRIVE = "https://www.googleapis.com/drive/v3/files"

TABS = {
    "faculty_directory": ["email", "name", "department", "role", "active"],
    "ingest_log": ["ts", "execution_id", "source", "file_id", "file_name", "faculty_email", "event",
                   "detail"],
    "syllabus_extractions": ["extraction_id", "ts", "file_id", "file_name", "faculty_email",
                             "course_code", "course_name", "department", "semester",
                             "total_hours_printed", "units_count", "topics_count", "units_json",
                             "course_outcomes_json", "textbooks", "references", "gaps_count",
                             "status", "execution_id"],
    "syllabus_gaps": ["extraction_id", "ts", "field", "kind", "detail"],
    "syllabus_verifications": ["extraction_id", "ts", "faculty_email", "decision", "notes",
                               "execution_id"],
    "notifications_outbox": ["ts", "to", "subject", "body", "link", "status"],
}
SEED = {"faculty_directory": [["faculty@example.edu", "Synthetic Faculty", "CSE", "faculty", "TRUE"]]}

SCHEMA = {
    "type": "object",
    "required": ["course_code", "course_name", "department", "semester", "total_hours_printed",
                 "units", "course_outcomes", "textbooks", "reference_books", "missing_fields",
                 "ambiguities"],
    "properties": {
        "course_code": {"type": ["string", "null"]},
        "course_name": {"type": ["string", "null"]},
        "department": {"type": ["string", "null"]},
        "semester": {"type": ["string", "null"]},
        "total_hours_printed": {"type": ["integer", "null"]},
        "units": {"type": "array", "items": {"type": "object",
                  "required": ["unit_no", "title", "hours_printed", "topics"],
                  "properties": {"unit_no": {"type": "integer"}, "title": {"type": "string"},
                                 "hours_printed": {"type": ["integer", "null"]},
                                 "co": {"type": ["string", "null"]},
                                 "topics": {"type": "array", "items": {"type": "object",
                                            "required": ["topic", "hours_printed"],
                                            "properties": {"topic": {"type": "string"},
                                                           "hours_printed": {"type": ["integer", "null"]}}}}}}},
        "course_outcomes": {"type": "array", "items": {"type": "object",
                            "required": ["co_id", "statement"],
                            "properties": {"co_id": {"type": "string"}, "statement": {"type": "string"}}}},
        "textbooks": {"type": "array", "items": {"type": "string"}},
        "reference_books": {"type": "array", "items": {"type": "string"}},
        "missing_fields": {"type": "array", "items": {"type": "string"}},
        "ambiguities": {"type": "array", "items": {"type": "object", "required": ["field", "issue"],
                        "properties": {"field": {"type": "string"}, "issue": {"type": "string"}}}},
    },
}


def _wid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "s1" + name))


def append(w: WF, name: str, tab: str, row_expr: str, **kw) -> str:
    """Sheets append (values API) of one row built by an expression returning an array."""
    return w.http(name, "POST",
                  f"={SHEETS}{{{{ $('Get config').first().json.db_id }}}}/values/{tab}!A1:append"
                  "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
                  json_body=f"={{{{ JSON.stringify({{ values: [ {row_expr} ] }}) }}}}", **kw)


def log_row(event: str, detail: str = "''") -> str:
    return ("[ new Date().toISOString(), $execution.id, $('Request').first().json.source, "
            "$('Request').first().json.file_id, $('Request').first().json.file_name, "
            f"$('Request').first().json.faculty_email, '{event}', {detail} ]")


def build_s1(inbox_folder: str = "SET_ME", sample_file_id: str = "SET_BY_TEST") -> WF:
    w = WF("s1", "S1 Syllabus Extraction (Workflow 1)")
    # ---------------- entry points ----------------
    w.add("Drive: new syllabus", "n8n-nodes-base.googleDriveTrigger", 1, {
        "triggerOn": "specificFolder",
        "folderToWatch": {"__rl": True, "value": inbox_folder, "mode": "id"},
        "event": "fileCreated", "pollTimes": {"item": [{"mode": "everyMinute"}]}, "options": {}},
        creds=["drive"], pos=[0, -200])
    w.add("Webhook: new syllabus", "n8n-nodes-base.webhook", 2, {
        "httpMethod": "POST", "path": "viit-s1-syllabus", "authentication": "headerAuth",
        "responseMode": "onReceived", "options": {}}, pos=[0, 0],
        webhookId=_wid("webhook"))
    w.nodes[-1]["credentials"] = {"httpHeaderAuth": {"id": "viitCredS1Hook01",
                                                      "name": "VIIT S1 webhook token"}}
    w.add("Test run", "n8n-nodes-base.manualTrigger", 1, {}, pos=[0, 200])

    def norm(name: str, src: str, fid: str, fname: str, email: str, pos: list) -> None:
        w.add(name, "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": _wid(name + k), "name": k, "type": "string", "value": v} for k, v in
            (("source", src), ("file_id", fid), ("file_name", fname), ("faculty_email", email))]},
            "options": {}}, pos=pos)
    norm("From Drive", "drive", "={{ $json.id }}", "={{ $json.name }}",
         "={{ ($json.lastModifyingUser || {}).emailAddress || (($json.owners || [])[0] || {}).emailAddress || '' }}",
         [240, -200])
    norm("From webhook", "webhook", "={{ $json.body.file_id }}", "={{ $json.body.file_name || '' }}",
         "={{ $json.body.faculty_email }}", [240, 0])
    norm("Test input", "test", sample_file_id, "TST101_syllabus.pdf", "faculty@example.edu", [240, 200])

    w._x = 480
    w.add("Request", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("rq1"), "name": "source", "type": "string", "value": "={{ $json.source }}"},
        {"id": _wid("rq2"), "name": "file_id", "type": "string", "value": "={{ String($json.file_id || '').trim() }}"},
        {"id": _wid("rq3"), "name": "file_name", "type": "string", "value": "={{ $json.file_name }}"},
        {"id": _wid("rq4"), "name": "faculty_email", "type": "string",
         "value": "={{ String($json.faculty_email || '').trim().toLowerCase() }}"},
        {"id": _wid("rq5"), "name": "notify_mode", "type": "string", "value": "dry_run"},
        {"id": _wid("rq6"), "name": "verify_hours", "type": "number", "value": 48},
        {"id": _wid("rq7"), "name": "expires_at", "type": "string",
         "value": "={{ $now.toUTC().plus({ hours: 48 }).toISO() }}"}]}, "options": {}})
    w.sub("Get config", "config")
    w.http("Read directory + log", "GET",
           f"={SHEETS}{{{{ $json.db_id }}}}/values:batchGet?ranges=faculty_directory&ranges=ingest_log",
           "sheets")
    known = ("={{ (($json.valueRanges[0].values || []).slice(1)).some(r => String(r[0]).toLowerCase() === "
             "$('Request').first().json.faculty_email && String(r[4]).toUpperCase() === 'TRUE') "
             "&& /^[A-Za-z0-9_-]{10,}$/.test($('Request').first().json.file_id) }}")
    w.if_true("Known faculty + valid id?", known)
    append(w, "Log REJECTED", "ingest_log", log_row("REJECTED_IDENTITY",
           "'faculty email not in faculty_directory, inactive, or bad file id'"))
    # duplicate guard: the file's latest real event (ignoring DUPLICATE/REJECTED) must be FAILED or none
    dup = ("={{ ((rows) => rows.length > 0 && rows[rows.length - 1][6] !== 'FAILED')("
           "($('Read directory + log').first().json.valueRanges[1].values || []).slice(1).filter(r => "
           "r[3] === $('Request').first().json.file_id && !['DUPLICATE', 'REJECTED_IDENTITY'].includes(r[6]))) }}")
    w.if_true("Already processed?", dup)
    append(w, "Log DUPLICATE", "ingest_log", log_row("DUPLICATE", "'file already processed; skipped'"))
    append(w, "Log RECEIVED", "ingest_log", log_row("RECEIVED"))
    w.add("Download PDF", "n8n-nodes-base.googleDrive", 3, {
        "operation": "download", "fileId": {"__rl": True, "value": "={{ $('Request').first().json.file_id }}",
                                            "mode": "id"}, "options": {}},
        creds=["drive"], retryOnFail=True, maxTries=3, waitBetweenTries=3000,
        onError="continueErrorOutput")
    w.if_true("Is a PDF?", "={{ ($binary.data || {}).mimeType === 'application/pdf' }}")
    w.add("PDF to base64", "n8n-nodes-base.extractFromFile", 1.1, {
        "operation": "binaryToPropery", "destinationKey": "pdf_b64", "options": {}})
    w.add("LLM request", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("l1"), "name": "db_id", "type": "string", "value": "={{ $('Get config').first().json.db_id }}"},
        {"id": _wid("l2"), "name": "cfg", "type": "object", "value": f"={{{{ {CFG} }}}}"},
        {"id": _wid("l3"), "name": "workflow", "type": "string", "value": "S1"},
        {"id": _wid("l4"), "name": "prompt_name", "type": "string", "value": "syllabus_full_extract"},
        {"id": _wid("l5"), "name": "prompt_version", "type": "number", "value": 2},
        {"id": _wid("l6"), "name": "system", "type": "string", "value": prompt("syllabus_full_extract", 2)},
        {"id": _wid("l7"), "name": "user", "type": "string",
         "value": "Extract the syllabus in the attached PDF. Use null and list in missing_fields anything not printed."},
        {"id": _wid("l8"), "name": "schema", "type": "object", "value": "=" + json.dumps(SCHEMA)},
        {"id": _wid("l9"), "name": "sensitive", "type": "boolean", "value": False},
        {"id": _wid("l10"), "name": "pdf_b64", "type": "string", "value": "={{ $json.pdf_b64 }}"},
        {"id": _wid("l11"), "name": "ctx", "type": "object", "value": "={}"}]}, "options": {}})
    w.sub("Gemini extraction (logged)", "llm")
    w.if_true("Extraction ok?", "={{ $json.ok }}")
    w.code("Validate (code)", r"""
// Deterministic checks (no AI): required fields, hours arithmetic, CO references, duplicates.
const R = $('Request').first().json; const x = $json.data; const gaps = [];
const add = (field, kind, detail) => gaps.push({ field, kind, detail });
for (const f of ['course_code', 'course_name', 'department', 'semester', 'total_hours_printed'])
  if (x[f] === null || x[f] === undefined || String(x[f]).trim() === '') add(f, 'missing', 'not printed in the syllabus');
if (!x.units.length) add('units', 'missing', 'no units found');
if (!x.course_outcomes.length) add('course_outcomes', 'missing', 'no course outcomes found');
if (!x.textbooks.length) add('textbooks', 'missing', 'no textbooks listed');
if (!x.reference_books.length) add('reference_books', 'missing', 'no reference books listed');
for (const m of x.missing_fields || []) if (!gaps.some(g => g.field === m)) add(m, 'missing', 'reported missing by extraction');
for (const a of x.ambiguities || []) add(a.field, 'ambiguous', a.issue);
const coIds = new Set(x.course_outcomes.map(c => c.co_id));
let topicHours = 0, unitHours = 0, topics = 0; const seen = new Set();
for (const u of x.units) {
  const th = u.topics.reduce((s, t) => s + (Number.isInteger(t.hours_printed) ? t.hours_printed : 0), 0);
  topics += u.topics.length; topicHours += th;
  if (Number.isInteger(u.hours_printed)) unitHours += u.hours_printed; else add(`unit ${u.unit_no} hours`, 'missing', 'unit hours not printed');
  if (u.topics.some(t => !Number.isInteger(t.hours_printed))) add(`unit ${u.unit_no} topic hours`, 'missing', 'some topic hours not printed');
  else if (Number.isInteger(u.hours_printed) && th !== u.hours_printed) add(`unit ${u.unit_no} hours`, 'rule_failed', `topics add up to ${th} h, unit says ${u.hours_printed} h`);
  if (u.co && !coIds.has(u.co)) add(`unit ${u.unit_no} co`, 'rule_failed', `${u.co} is not a listed course outcome`);
  if (!u.co) add(`unit ${u.unit_no} co`, 'missing', 'unit -> CO mapping not printed');
  for (const t of u.topics) { const k = t.topic.toLowerCase(); if (seen.has(k)) add(`unit ${u.unit_no} topics`, 'rule_failed', `duplicate topic "${t.topic}"`); seen.add(k); }
}
if (Number.isInteger(x.total_hours_printed) && unitHours && unitHours !== x.total_hours_printed)
  add('total_hours_printed', 'rule_failed', `units add up to ${unitHours} h, syllabus says ${x.total_hours_printed} h`);
const id = 'SX-' + (x.course_code || 'UNKNOWN') + '-' + $now.toUTC().toFormat('yyyyLLddHHmmss');
const ts = new Date().toISOString();
const row = [id, ts, R.file_id, R.file_name, R.faculty_email, x.course_code ?? '', x.course_name ?? '',
  x.department ?? '', x.semester ?? '', x.total_hours_printed ?? '', x.units.length, topics,
  JSON.stringify(x.units), JSON.stringify(x.course_outcomes), x.textbooks.join(' ; '), x.reference_books.join(' ; '),
  gaps.length, 'PENDING_VERIFICATION', $execution.id];
return [{ json: { extraction_id: id, row, gaps: gaps.map(g => [id, ts, g.field, g.kind, g.detail]),
  summary: { course: `${x.course_code ?? '?'} ${x.course_name ?? '?'}`, units: x.units.length, topics,
             hours: x.total_hours_printed, cos: x.course_outcomes.length, gaps: gaps.length } } }];""")
    append(w, "Save extraction", "syllabus_extractions", "$('Validate (code)').first().json.row")
    w.http("Save gaps", "POST",
           f"={SHEETS}{{{{ $('Get config').first().json.db_id }}}}/values/syllabus_gaps!A1:append"
           "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
           json_body="={{ JSON.stringify({ values: $('Validate (code)').first().json.gaps.length ? "
                     "$('Validate (code)').first().json.gaps : [[ $('Validate (code)').first().json.extraction_id, "
                     "new Date().toISOString(), '-', 'none', 'no gaps found' ]] }) }}")
    append(w, "Log EXTRACTED", "ingest_log",
           log_row("EXTRACTED", "$('Validate (code)').first().json.extraction_id + ' gaps=' + "
                                "$('Validate (code)').first().json.summary.gaps"))
    w.add("Notification", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("n1"), "name": "to", "type": "string", "value": "={{ $('Request').first().json.faculty_email }}"},
        {"id": _wid("n2"), "name": "subject", "type": "string",
         "value": "={{ 'Please verify syllabus extraction ' + $('Validate (code)').first().json.extraction_id }}"},
        {"id": _wid("n3"), "name": "body", "type": "string",
         "value": "={{ ((s, exp) => `${s.course}: ${s.units} units, ${s.topics} topics, ${s.hours ?? '?'} h, ${s.cos} COs. "
                  "${s.gaps} gap(s) need your attention (see tab syllabus_gaps). This link expires ${exp} (UTC).`)("
                  "$('Validate (code)').first().json.summary, $('Request').first().json.expires_at) }}"},
        {"id": _wid("n4"), "name": "link", "type": "string", "value": "={{ $execution.resumeFormUrl }}"}]},
        "options": {}})
    w.if_true("Send real email?", "={{ $('Request').first().json.notify_mode !== 'dry_run' }}")
    w.add("Email faculty", "n8n-nodes-base.gmail", 2.1, {
        "sendTo": "={{ ($('Request').first().json.notify_mode === 'test_redirect' ? $('Get config').first().json.cfg.hod_email : $json.to) }}", "subject": "={{ (($('Request').first().json.notify_mode === 'test_redirect' ? '[TEST, intended for ' + $json.to + '] ' : '') + $json.subject) }}", "emailType": "html",
        "message": "={{ '<p>' + $json.body + '</p><p><a href=\"' + $json.link + '\">Verify the extraction</a></p>' }}",
        "options": {"appendAttribution": False}}, creds=["gmail"], retryOnFail=True, maxTries=3,
        waitBetweenTries=3000)
    append(w, "Outbox (dry run)", "notifications_outbox",
           "[ new Date().toISOString(), $('Notification').first().json.to, $('Notification').first().json.subject, "
           "$('Notification').first().json.body, $('Notification').first().json.link, "
           "($('Request').first().json.notify_mode === 'dry_run' ? 'DRY_RUN (not sent)' : 'SENT (' + "
           "$('Request').first().json.notify_mode + ') to ' + ($('Request').first().json.notify_mode === 'test_redirect' ? "
           "$('Get config').first().json.cfg.hod_email : $('Notification').first().json.to)) ]")
    w.add("Faculty verification", "n8n-nodes-base.wait", 1.1, {
        "resume": "form", "formTitle": "Verify syllabus extraction",
        "formDescription": "={{ $('Log LOCKED').isExecuted ? 'LOCKED: too many wrong email attempts. This link can no "
                           "longer verify the syllabus; any submission is logged. Ask the department office for a new upload.' : "
                           "'Check the extraction and the gaps in the DB sheet (tabs syllabus_extractions, syllabus_gaps). Only the "
                           "faculty who submitted the syllabus can verify. This link expires after 48 hours.' }}",
        "formFields": {"values": [
            {"fieldLabel": "Your email", "fieldType": "email", "requiredField": True},
            {"fieldLabel": "Decision", "fieldType": "dropdown", "requiredField": True,
             "fieldOptions": {"values": [{"option": "Verified - correct"}, {"option": "Needs correction"}]}},
            {"fieldLabel": "Notes", "fieldType": "textarea"}]},
        "limitWaitTime": True, "limitType": "atSpecifiedTime",
        "maxDateAndTime": "={{ $('Request').first().json.expires_at }}",
        "options": {}}, webhookId=_wid("verify"))
    w.if_true("Submitted before expiry?", "={{ !!$json['Your email'] }}")
    append(w, "Log EXPIRED", "ingest_log", log_row("EXPIRED", "'verification link expired unused'"))
    w.if_true("Same faculty?",
              "={{ String($json['Your email']).trim().toLowerCase() === $('Request').first().json.faculty_email }}")
    w.if_true("Too many attempts?", "={{ $runIndex >= 2 }}")
    append(w, "Log LOCKED", "ingest_log", log_row("LOCKED",
           "'link locked after 3 wrong emails (last: ' + $('Faculty verification').last().json['Your email'] + '); it can no longer verify'"))
    # After the lock the SAME form stays open (a second form node would make n8n hold the browser's
    # response): its description switches to "locked"; it never verifies; every submission is logged.
    w.if_true("Locked?", "={{ $('Log LOCKED').isExecuted }}")
    append(w, "Log ATTEMPT_AFTER_LOCK", "ingest_log", log_row("ATTEMPT_AFTER_LOCK",
           "'submission on a locked link by ' + $('Faculty verification').last().json['Your email'] + ' (refused)'"))
    append(w, "Log wrong email", "ingest_log", log_row("IDENTITY_MISMATCH",
           "'verification email did not match: ' + $('Faculty verification').last().json['Your email'] + ' (attempt ' + ($runIndex + 1) + ' of 3)'"))
    append(w, "Save verification", "syllabus_verifications",
           "[ $('Validate (code)').first().json.extraction_id, new Date().toISOString(), "
           "$('Request').first().json.faculty_email, "
           "$json.Decision === 'Verified - correct' ? 'VERIFIED' : 'NEEDS_CORRECTION', "
           "String($json.Notes || '').slice(0, 500), $execution.id ]")
    append(w, "Log decision", "ingest_log",
           log_row("__DECISION__", "$('Faculty verification').last().json.Decision").replace(
               "'__DECISION__'", "($('Faculty verification').last().json.Decision === 'Verified - correct' "
                                 "? 'VERIFIED' : 'NEEDS_CORRECTION')"))
    # error branches -> FAILED (lets the same file be retried safely)
    append(w, "Log FAILED", "ingest_log",
           log_row("FAILED", "String(($json.error && ($json.error.message || $json.error)) || "
                             "'not a PDF or extraction failed').slice(0, 200)"))

    # ---------------- edges ----------------
    w.link("Drive: new syllabus", "From Drive")
    w.link("Webhook: new syllabus", "From webhook")
    w.link("Test run", "Test input")
    for n in ("From Drive", "From webhook", "Test input"):
        w.link(n, "Request")
    w.chain("Request", "Get config", "Read directory + log", "Known faculty + valid id?")
    w.link("Known faculty + valid id?", "Already processed?", 0)
    w.link("Known faculty + valid id?", "Log REJECTED", 1)
    w.link("Already processed?", "Log DUPLICATE", 0)
    w.link("Already processed?", "Log RECEIVED", 1)
    w.chain("Log RECEIVED", "Download PDF", "Is a PDF?")
    w.link("Download PDF", "Log FAILED", 1)
    w.link("Is a PDF?", "PDF to base64", 0)
    w.link("Is a PDF?", "Log FAILED", 1)
    w.chain("PDF to base64", "LLM request", "Gemini extraction (logged)", "Extraction ok?")
    w.link("Extraction ok?", "Validate (code)", 0)
    w.link("Extraction ok?", "Log FAILED", 1)
    w.chain("Validate (code)", "Save extraction", "Save gaps", "Log EXTRACTED", "Notification",
            "Send real email?")
    w.link("Send real email?", "Email faculty", 0)
    w.link("Send real email?", "Outbox (dry run)", 1)
    w.link("Email faculty", "Outbox (dry run)")
    w.link("Outbox (dry run)", "Faculty verification")
    w.chain("Faculty verification", "Submitted before expiry?")
    w.link("Submitted before expiry?", "Locked?", 0)
    w.link("Locked?", "Log ATTEMPT_AFTER_LOCK", 0)
    w.link("Locked?", "Same faculty?", 1)
    w.link("Submitted before expiry?", "Log EXPIRED", 1)
    w.link("Same faculty?", "Save verification", 0)
    w.link("Same faculty?", "Log wrong email", 1)
    w.link("Log wrong email", "Too many attempts?")
    w.link("Too many attempts?", "Log LOCKED", 0)
    w.link("Too many attempts?", "Faculty verification", 1)
    w.link("Log LOCKED", "Faculty verification")
    w.link("Log ATTEMPT_AFTER_LOCK", "Faculty verification")
    w.chain("Save verification", "Log decision")
    for n, dy in (("Log REJECTED", 260), ("Log DUPLICATE", -260), ("Log FAILED", 300),
                  ("Log EXPIRED", 260), ("Too many attempts?", 260), ("Log LOCKED", 400),
                  ("Log wrong email", 260), ("Email faculty", -200)):
        w.nudge(n, dy)
    w.settings.update({"saveDataErrorExecution": "all", "saveDataSuccessExecution": "all",
                       "saveManualExecutions": True})
    return w


def build_s1_setup() -> WF:
    """One-off: add the S1 tabs (only if missing), create 'Syllabus Inbox' under the root folder
    (only if missing) and upload the synthetic TST101 PDF there (only if missing)."""
    w = WF("s1_setup", "79 Util: S1 setup (tabs, Syllabus Inbox, TST101 sample)")
    w.add("Run", "n8n-nodes-base.manualTrigger", 1, {})
    w.sub("Get config", "config")
    w.http("Sheet tabs", "GET", f"={SHEETS}{{{{ $json.db_id }}}}?fields=sheets.properties.title", "sheets")
    w.code("Missing tabs", f"""
const TABS = {json.dumps(TABS)}; const SEED = {json.dumps(SEED)};
const have = new Set($json.sheets.map(s => s.properties.title));
const add = Object.keys(TABS).filter(t => !have.has(t));
return [{{ json: {{ add, req: {{ requests: add.map(title => ({{ addSheet: {{ properties: {{ title, gridProperties: {{ frozenRowCount: 1 }} }} }} }})) }},
  values: {{ valueInputOption: 'RAW', data: add.map(t => ({{ range: t + '!A1', values: [TABS[t], ...(SEED[t] || [])] }})) }} }} }}];""")
    w.if_true("Any to add?", "={{ $json.add.length > 0 }}")
    w.http("Add tabs", "POST", f"={SHEETS}{{{{ $('Get config').first().json.db_id }}}}:batchUpdate", "sheets",
           json_body="={{ JSON.stringify($('Missing tabs').first().json.req) }}")
    w.http("Write headers", "POST",
           f"={SHEETS}{{{{ $('Get config').first().json.db_id }}}}/values:batchUpdate", "sheets",
           json_body="={{ JSON.stringify($('Missing tabs').first().json.values) }}")
    q = ("\"name='Syllabus Inbox' and mimeType='application/vnd.google-apps.folder' and trashed=false"
         " and '\" + $('Get config').first().json.cfg.folder_root + \"' in parents\"")
    w.http("Find inbox", "GET", f"={DRIVE}?q={{{{ encodeURIComponent({q}) }}}}&fields=files(id)", "drive",
           executeOnce=True)
    w.if_true("Inbox exists?", "={{ ($json.files || []).length > 0 }}")
    w.http("Create inbox", "POST", f"={DRIVE}?fields=id", "drive",
           json_body="={{ JSON.stringify({ name: 'Syllabus Inbox', mimeType: 'application/vnd.google-apps.folder', "
                     "parents: [$('Get config').first().json.cfg.folder_root], "
                     "description: 'S1: new syllabus PDFs dropped here are extracted (trigger activated only with approval).' }) }}")
    w.add("Inbox id", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("ib"), "name": "inbox", "type": "string",
         "value": "={{ $json.id || ($json.files || [])[0].id }}"}]}, "options": {}})
    w.http("Find sample", "GET",
           f"={DRIVE}?q={{{{ encodeURIComponent(\"name='TST101_syllabus.pdf' and trashed=false and '\" + $json.inbox + \"' in parents\") }}}}&fields=files(id,name)",
           "drive")
    w.if_true("Sample exists?", "={{ ($json.files || []).length > 0 }}")
    w.add("Read sample PDF", "n8n-nodes-base.readWriteFile", 1, {
        "fileSelector": "/files/data/fixtures/TST101_syllabus.pdf", "options": {}})
    w.add("Upload sample", "n8n-nodes-base.googleDrive", 3, {
        "name": "TST101_syllabus.pdf",
        "driveId": {"__rl": True, "value": "My Drive", "mode": "list", "cachedResultName": "My Drive"},
        "folderId": {"__rl": True, "value": "={{ $('Inbox id').first().json.inbox }}", "mode": "id"},
        "inputDataFieldName": "data", "options": {}}, creds=["drive"])
    w.code("Result", """
const s = $('Find sample').first().json.files || [];
return [{ json: { result: JSON.stringify({ inbox: $('Inbox id').first().json.inbox,
  sample_file_id: s.length ? s[0].id : $('Upload sample').first().json.id,
  tabs_added: $('Missing tabs').first().json.add }) } }];""")
    w.chain("Run", "Get config", "Sheet tabs", "Missing tabs", "Any to add?")
    w.link("Any to add?", "Add tabs", 0)
    w.link("Any to add?", "Find inbox", 1)
    w.chain("Add tabs", "Write headers", "Find inbox", "Inbox exists?")
    w.link("Inbox exists?", "Inbox id", 0)
    w.link("Inbox exists?", "Create inbox", 1)
    w.chain("Create inbox", "Inbox id", "Find sample", "Sample exists?")
    w.link("Sample exists?", "Result", 0)
    w.link("Sample exists?", "Read sample PDF", 1)
    w.chain("Read sample PDF", "Upload sample", "Result")
    return w


if __name__ == "__main__":
    inbox = sys.argv[1] if len(sys.argv) > 1 else "SET_ME"
    sample = sys.argv[2] if len(sys.argv) > 2 else "SET_BY_TEST"
    print(build_s1_setup().dump(), build_s1(inbox, sample).dump())
