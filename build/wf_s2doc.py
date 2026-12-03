"""S2b Doc generation (called by S2 after HoD approval; also the manual retry entry).

Works only from persisted data (s2_lesson_plans, s2_sessions, syllabus_extractions, courses,
approvals), so a retry never needs another HoD decision. Idempotent per plan version: the Doc
carries the Drive appProperty viit_plan_id=<plan_id>; an existing Doc is reused, never duplicated.
States written to s2_lesson_plans: APPROVED (doc_url) | DOC_FAILED. Every outcome -> s2_run_log.
"""

from __future__ import annotations

import uuid

from n8nlib import CFG, JS_TABLES, WF, WF_IDS, batchget_url

WF_IDS.update(s2doc="viitS2docgen0000", s2retry="viitS2docretry00")
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
DRIVE = "https://www.googleapis.com/drive/v3/files"
DB = "$('Get config').first().json.db_id"


def _wid(n: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "s2doc" + n))


def append(w: WF, name: str, tab: str, values_expr: str) -> str:
    return w.http(name, "POST", f"={SHEETS}{{{{ {DB} }}}}/values/{tab}!A1:append"
                  "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
                  json_body=f"={{{{ JSON.stringify({{ values: {values_expr} }}) }}}}")


S = "$('State check (code)').first().json"


def log(event: str, detail: str) -> str:
    return (f"[[ new Date().toISOString(), $execution.id, {S}.extraction_id || '', "
            f"$('Request').first().json.plan_id, {S}.faculty_email || '', {event}, {detail} ]]")


def plan(status: str, doc: str, note: str) -> str:
    return (f"[[ {S}.plan_id, {S}.version, new Date().toISOString(), {S}.extraction_id, {S}.course_code, "
            f"{S}.faculty_email, {status}, {S}.unit_co_source, {doc}, {note}, $execution.id ]]")


def build_s2doc() -> WF:
    w = WF("s2doc", "S2b Lesson plan Doc generation (idempotent, retryable)")
    w.add("From S2", "n8n-nodes-base.executeWorkflowTrigger", 1.1, {"inputSource": "passthrough"},
          pos=[0, -160])
    w.add("Retry Doc generation", "n8n-nodes-base.manualTrigger", 1, {}, pos=[0, 160])
    w.add("Retry input", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("ri"), "name": "plan_id", "type": "string", "value": "SET_PLAN_ID"}]}, "options": {}},
        pos=[240, 160])
    w._x = 480
    w.add("Request", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("r1"), "name": "plan_id", "type": "string", "value": "={{ String($json.plan_id || '').trim() }}"},
        {"id": _wid("r2"), "name": "source", "type": "string",
         "value": "={{ $('From S2').isExecuted ? 'S2 after HoD approval' : 'manual retry' }}"}]}, "options": {}})
    w.sub("Get config", "config")
    w.http("Read plan data", "GET", "=" + batchget_url(
        ["s2_lesson_plans", "s2_sessions", "syllabus_extractions", "courses", "approvals"], db="$json.db_id")[1:],
        "sheets")
    w.code("State check (code)", JS_TABLES + f"""
// Only an HoD-approved plan whose Doc is missing may generate one. No new HoD decision needed.
const R = $('Request').first().json; const T = tables($json); const cfg = {CFG};
const rows = T.s2_lesson_plans.filter(r => r.plan_id === R.plan_id);
const last = rows[rows.length - 1];
if (!last) return [{{ json: {{ action: 'refuse', reason: 'unknown plan id', plan_id: R.plan_id }} }}];
const base = {{ plan_id: last.plan_id, version: last.version, extraction_id: last.extraction_id, course_code: last.course_code,
  faculty_email: last.faculty_email, unit_co_source: last.unit_co_source }};
if (last.status === 'APPROVED' && last.doc_url) return [{{ json: {{ ...base, action: 'done', doc_url: last.doc_url }} }}];
if (!['HOD_APPROVED', 'DOC_FAILED'].includes(last.status))
  return [{{ json: {{ ...base, action: 'refuse', reason: `plan status is ${{last.status}}, not HOD_APPROVED or DOC_FAILED` }} }}];
const ok = T.approvals.some(a => a.item_type === 'lesson_plan_s2' && a.item_id === R.plan_id && a.decision === 'APPROVED');
if (!ok) return [{{ json: {{ ...base, action: 'refuse', reason: 'no HoD APPROVED record in approvals' }} }}];
const X = T.syllabus_extractions.find(x => x.extraction_id === last.extraction_id) || {{}};
const course = T.courses.find(c => c.course_code === last.course_code) || {{}};
const S = T.s2_sessions.filter(s => s.plan_id === R.plan_id).sort((a, b) => Number(a.session_no) - Number(b.session_no));
if (!S.length) return [{{ json: {{ ...base, action: 'refuse', reason: 'no sessions saved for this plan' }} }}];
const cos = X.course_outcomes_json ? JSON.parse(X.course_outcomes_json) : [];
// Template (layout in code). TODO(VIIT): real lesson-plan template.
const th = 'style="border:1px solid #444;padding:4px;background:#eee"', td = 'style="border:1px solid #444;padding:4px"';
const tbl = (h, rr) => `<table style="border-collapse:collapse;width:100%"><tr>${{h.map(x => `<th ${{th}}>${{esc(x)}}</th>`).join('')}}</tr>${{rr.map(r => `<tr>${{r.map(x => `<td ${{td}}>${{esc(x)}}</td>`).join('')}}</tr>`).join('')}}</table>`;
const appr = T.approvals.filter(a => a.item_id === R.plan_id && a.decision === 'APPROVED').pop();
const html = `<html><body style="font-family:Arial;font-size:10pt"><h2 style="text-align:center">${{esc(cfg.institution)}}</h2>
<h3 style="text-align:center">Lesson Plan ${{esc(last.plan_id)}} (APPROVED)</h3>
${{tbl(['Course', 'Department', 'Semester', 'Faculty', 'Unit-CO source', 'Version'], [[last.course_code + ' ' + (X.course_name || ''), X.department || 'not printed in syllabus', X.semester || 'not printed in syllabus', last.faculty_email, last.unit_co_source, 'v' + last.version]])}}
<h3>Course outcomes</h3>${{tbl(['CO', 'Statement'], cos.map(c => [c.co_id, c.statement]))}}
<h3>Session plan (${{S.length}} sessions on ${{esc(course.class_days || '')}} teaching days)</h3>
${{tbl(['S.No', 'Date', 'Unit', 'Topic', 'CO', 'Objective', 'Methodology', 'Activity', 'Assessment'], S.map(r => [r.session_no, r.date, r.unit_no, r.topic, r.co, r.objective, r.methodology, r.activity, r.assessment]))}}
<p>Faculty: ${{esc(last.faculty_email)}} | HoD decision: Approve (${{esc(appr && appr.ts)}}) | Source extraction ${{esc(last.extraction_id)}}</p></body></html>`;
const meta = {{ name: last.plan_id + ' Lesson Plan (APPROVED)', mimeType: 'application/vnd.google-apps.document',
  parents: [cfg.folder_released], appProperties: {{ viit_plan_id: last.plan_id, viit_kind: 's2_lesson_plan' }} }};
const B = 'viit_s2doc_boundary';
return [{{ json: {{ ...base, action: 'generate', multipart: `--${{B}}\\r\\nContent-Type: application/json; charset=UTF-8\\r\\n\\r\\n${{JSON.stringify(meta)}}\\r\\n--${{B}}\\r\\nContent-Type: text/html; charset=UTF-8\\r\\n\\r\\n${{html}}\\r\\n--${{B}}--`,
  q: `appProperties has {{ key='viit_plan_id' and value='${{last.plan_id}}' }} and trashed=false` }} }}];""")
    w.add("Route", "n8n-nodes-base.switch", 3.2, {"rules": {"values": [
        {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose", "version": 2},
                        "conditions": [{"id": _wid(f"sw{i}"), "leftValue": "={{ $json.action }}", "rightValue": v,
                                        "operator": {"type": "string", "operation": "equals"}}],
                        "combinator": "and"}, "renameOutput": True, "outputKey": v}
        for i, v in enumerate(("generate", "done", "refuse"))]}, "options": {}})
    find = f"={DRIVE}?q={{{{ encodeURIComponent({S}.q) }}}}&fields=files(id,webViewLink)"
    w.http("Find existing Doc", "GET", find, "drive")
    w.if_true("Doc exists?", "={{ ($json.files || []).length > 0 }}")
    # No blind retry on create (not idempotent); an error is followed by a second lookup instead.
    w.http("Create Doc", "POST",
           "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,webViewLink",
           "drive", raw_body=f"={{{{ {S}.multipart }}}}", raw_type="multipart/related; boundary=viit_s2doc_boundary",
           retry=False, on_error="continueErrorOutput")
    w.http("Find after error", "GET", find, "drive")
    w.if_true("Created despite error?", "={{ ($json.files || []).length > 0 }}")
    w.add("Doc result", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("d1"), "name": "doc_url", "type": "string",
         "value": "={{ $json.webViewLink || (($json.files || [])[0] || {}).webViewLink }}"},
        {"id": _wid("d2"), "name": "how", "type": "string",
         "value": "={{ $json.webViewLink ? 'DOC_CREATED' : ($('Find after error').isExecuted ? 'DOC_RECOVERED' : 'DOC_REUSED') }}"}]},
        "options": {}})
    append(w, "Plan APPROVED", "s2_lesson_plans",
           plan("'APPROVED'", "$('Doc result').first().json.doc_url",
                "$('Doc result').first().json.how + ' (' + $('Request').first().json.source + ')'"))
    append(w, "Log doc outcome", "s2_run_log",
           log("$('Doc result').first().json.how", "$('Doc result').first().json.doc_url"))
    append(w, "Plan DOC_FAILED", "s2_lesson_plans",
           plan("'DOC_FAILED'", "''", "'Doc creation failed; HoD approval kept; retry with S2b'"))
    append(w, "Log DOC_FAILED", "s2_run_log",
           log("'DOC_FAILED'", "(() => { try { return String((($('Create Doc').first().json || {}).error || {}).message "
                              "|| 'Doc creation failed or response lost; no Doc found for this plan'); } "
                              "catch (e) { return 'Doc creation failed or response lost; no Doc found for this plan'; } })().slice(0, 200)"))
    append(w, "Log already done", "s2_run_log", log("'DOC_ALREADY_EXISTS'", f"{S}.doc_url"))
    append(w, "Log refused", "s2_run_log", log("'DOC_RETRY_REFUSED'", f"{S}.reason"))
    w.code("Result", f"""
const s = {S};
const r = $('Doc result').isExecuted ? {{ status: 'APPROVED', how: $('Doc result').first().json.how, doc_url: $('Doc result').first().json.doc_url }}
  : $('Plan DOC_FAILED').isExecuted ? {{ status: 'DOC_FAILED' }}
  : s.action === 'done' ? {{ status: 'APPROVED', how: 'DOC_ALREADY_EXISTS', doc_url: s.doc_url }}
  : {{ status: 'REFUSED', reason: s.reason }};
return [{{ json: {{ plan_id: $('Request').first().json.plan_id, ...r, result: JSON.stringify(r) }} }}];""")

    w.link("From S2", "Request")
    w.chain("Retry Doc generation", "Retry input", "Request")
    w.chain("Request", "Get config", "Read plan data", "State check (code)", "Route")
    w.link("Route", "Find existing Doc", 0)
    w.link("Route", "Log already done", 1)
    w.link("Route", "Log refused", 2)
    w.chain("Find existing Doc", "Doc exists?")
    w.link("Doc exists?", "Doc result", 0)
    w.link("Doc exists?", "Create Doc", 1)
    w.link("Create Doc", "Doc result", 0)
    w.link("Create Doc", "Find after error", 1)
    w.chain("Find after error", "Created despite error?")
    w.link("Created despite error?", "Doc result", 0)
    w.link("Created despite error?", "Plan DOC_FAILED", 1)
    w.chain("Doc result", "Plan APPROVED", "Log doc outcome", "Result")
    w.chain("Plan DOC_FAILED", "Log DOC_FAILED", "Result")
    w.link("Log already done", "Result")
    w.link("Log refused", "Result")
    for n, dy in (("Log already done", 260), ("Log refused", 420), ("Find after error", 260),
                  ("Created despite error?", 260), ("Plan DOC_FAILED", 420), ("Log DOC_FAILED", 420)):
        w.nudge(n, dy)
    return w


def build_s2_retry(target: str = "viitS2docgen0000") -> WF:
    """S2c: every 15 min, retry S2b for plans whose latest status is DOC_FAILED. Max 3 attempts per
    plan (counted in s2_run_log); then one alert mail to the HoD/ops address and no further tries."""
    w = WF("s2retry", "S2c Scheduled Doc retry (every 15 min, max 3 per plan)")
    w.add("Every 15 minutes", "n8n-nodes-base.scheduleTrigger", 1.2,
          {"rule": {"interval": [{"field": "minutes", "minutesInterval": 15}]}}, pos=[0, -160])
    w.add("Run now", "n8n-nodes-base.manualTrigger", 1, {}, pos=[0, 160])
    w._x = 240
    w.sub("Get config", "config")
    w.http("Read status", "GET", "=" + batchget_url(["s2_lesson_plans", "s2_run_log"], db="$json.db_id")[1:], "sheets")
    w.code("Pick plans (code)", JS_TABLES + """
const T = tables($json); const last = {};
for (const r of T.s2_lesson_plans) last[r.plan_id] = r;
const out = [];
for (const [pid, r] of Object.entries(last)) {
  if (r.status !== 'DOC_FAILED') continue;
  const ev = T.s2_run_log.filter(l => l.plan_id === pid);
  const attempts = ev.filter(l => l.event === 'DOC_RETRY_ATTEMPT').length;
  const gaveUp = ev.some(l => l.event === 'DOC_RETRY_GAVE_UP');
  if (gaveUp) continue;
  out.push({ json: { plan_id: pid, extraction_id: r.extraction_id, faculty_email: r.faculty_email,
                     attempt: attempts + 1, give_up: attempts >= 3 } });
}
return out.length ? out : [{ json: { none: true } }];""")
    w.if_true("Anything to do?", "={{ !$json.none }}")
    w.if_true("Give up?", "={{ $json.give_up }}")
    SHEETS_ = SHEETS
    def logrow(name, event, detail):
        return w.http(name, "POST", f"={SHEETS_}{{{{ {DB} }}}}/values/s2_run_log!A1:append"
                      "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
                      json_body=("={{ JSON.stringify({ values: [[ new Date().toISOString(), $execution.id, "
                                 "$json.extraction_id, $json.plan_id, $json.faculty_email, " + event + ", " + detail + " ]] }) }}"))
    logrow("Log attempt", "'DOC_RETRY_ATTEMPT'", "'scheduled retry ' + $json.attempt + ' of 3'")
    w.add("Plan id for S2b", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid("pp"), "name": "plan_id", "type": "string", "value": "={{ $('Give up?').item.json.plan_id }}"}]},
        "options": {}})
    w.add("Run S2b", "n8n-nodes-base.executeWorkflow", 1.2, {
        "workflowId": {"__rl": True, "value": target, "mode": "id"}, "mode": "each",
        "options": {"waitForSubWorkflow": True}}, onError="continueRegularOutput")
    w.add("Alert HoD/ops", "n8n-nodes-base.gmail", 2.1, {
        "sendTo": f"={{{{ {CFG}.hod_email }}}}",
        "subject": "={{ 'VIIT S2: Doc generation failed 3 times for ' + $json.plan_id }}",
        "emailType": "html",
        "message": "={{ '<p>The approved lesson plan <b>' + $json.plan_id + '</b> still has no Google Doc after 3 "
                   "scheduled retries (status DOC_FAILED). The HoD approval is kept.</p><p>Fix the cause (Drive access/"
                   "folder), then run S2b manually with this plan id. No further automatic retries or mails for this plan.</p>' }}",
        "options": {"appendAttribution": False}}, creds=["gmail"])
    w.add("Gave-up row", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
        {"id": _wid(f"g{k}"), "name": k, "type": "string", "value": f"={{{{ $('Give up?').item.json.{k} }}}}"}
        for k in ("plan_id", "extraction_id", "faculty_email")]}, "options": {}})
    logrow("Log gave up", "'DOC_RETRY_GAVE_UP'", "'3 scheduled retries failed; alert mail sent once'")
    w.chain("Every 15 minutes", "Get config")
    w.chain("Run now", "Get config")
    w.chain("Get config", "Read status", "Pick plans (code)", "Anything to do?")
    w.link("Anything to do?", "Give up?", 0)
    w.link("Give up?", "Alert HoD/ops", 0)
    w.chain("Alert HoD/ops", "Gave-up row", "Log gave up")
    w.link("Give up?", "Log attempt", 1)
    w.chain("Log attempt", "Plan id for S2b", "Run S2b")
    return w


if __name__ == "__main__":
    print(build_s2doc().dump(), build_s2_retry().dump())
