"""M2: Question paper. AI fills blueprint slots; a blind second call tags Bloom/CO;
Code validates marks/coverage/duplicates; repair loop (max 3); papers only in the RESTRICTED
Drive folder; Sheets and mails carry ids and counts, never question text."""

from __future__ import annotations

import json
import uuid

from n8nlib import CFG, DB, JS_TABLES, WF, WF_IDS, append_url, batchget_url, llm_input_js

DRIVE = "https://www.googleapis.com/drive/v3/files"
FORM = "$('Faculty: new question paper')"

SCHEMA_FILL = {
    "type": "object", "required": ["slots"],
    "properties": {"slots": {"type": "array", "items": {
        "type": "object", "required": ["slot", "source", "q_id", "question"],
        "properties": {"slot": {"type": "string"},
                       "source": {"type": "string", "enum": ["bank", "new"]},
                       "q_id": {"type": "string"}, "question": {"type": "string"}}}}}}
SCHEMA_TAG = {
    "type": "object", "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "required": ["id", "bloom", "co", "unit"],
        "properties": {"id": {"type": "string"},
                       "bloom": {"type": "string", "enum": ["L1", "L2", "L3", "L4", "L5", "L6"]},
                       "co": {"type": "string"}, "unit": {"type": "integer"}}}}}}


def _wid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "m2" + name))


def form_page(w: WF, name: str, title: str, html_expr: str, options: list[str]) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "formFields": {"values": [
            {"fieldType": "html", "elementName": "info", "html": html_expr},
            {"fieldLabel": "Decision", "fieldType": "dropdown", "requiredField": True,
             "fieldOptions": {"values": [{"option": o} for o in options]}}]},
        "options": {"formTitle": title, "buttonLabel": "Continue"}}, webhookId=_wid(name))


def form_end(w: WF, name: str, title: str, msg: str) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "operation": "completion", "completionTitle": title, "completionMessage": msg,
        "options": {}}, webhookId=_wid(name))


def build_m2() -> WF:
    # Exam text must not be kept in n8n's execution history (successful runs).
    w = WF("m2", "M2 Question Paper (RESTRICTED)", settings={
        "saveDataSuccessExecution": "none", "saveDataErrorExecution": "none",
        "saveManualExecutions": False, "saveExecutionProgress": False})
    w.add("Faculty: new question paper", "n8n-nodes-base.formTrigger", 2.3, {
        "formTitle": "VIIT Question Paper Generator (synthetic demo, RESTRICTED)",
        "formDescription": "Blueprint-driven. AI fills slots, code validates, HoD approves. "
                           "The paper is stored only in the restricted Drive folder.",
        "formFields": {"values": [
            {"fieldLabel": "Faculty email", "fieldType": "email", "requiredField": True},
            {"fieldLabel": "Course code", "fieldType": "dropdown", "requiredField": True,
             "fieldOptions": {"values": [{"option": "SYN-CS301"}]}},
            {"fieldLabel": "Exam", "fieldType": "dropdown", "requiredField": True,
             "fieldOptions": {"values": [{"option": "End semester (synthetic)"}]}}]},
        "options": {}}, webhookId=_wid("trigger"))
    w.sub("Get config", "config")
    w.http("Load blueprint + bank", "GET", batchget_url(
        ["courses", "syllabus", "course_outcomes", "blueprint", "question_bank"]), "sheets")
    w.code("Build slots", JS_TABLES + f"""
const F = {FORM}.first().json; const code = F['Course code'];
const T = tables($json);
const course = T.courses.find(c => c.course_code === code);
if (!course) throw new Error('Unknown course');
const bank = T.question_bank.filter(q => q.course_code === code);
const units = Object.fromEntries(T.syllabus.filter(r => r.course_code === code).map(r => [r.unit_no, r.unit_title]));
const slots = T.blueprint.map(b => ({{ slot: b.slot, part: b.part, group: b.choice_group, marks: Number(b.marks),
  bloom: b.bloom, co: b.co, unit: Number(b.unit) }}));
const now = new Date();
const stamp = now.toISOString().slice(0, 16).replace(/[-:T]/g, '');
return [{{ json: {{ course, bank, units, cos: T.course_outcomes.filter(c => c.course_code === code), slots,
  paper_id: `${{code}}-QP-${{stamp}}`, faculty_email: String(F['Faculty email']).trim().toLowerCase(), exam: F['Exam'] }} }}];""")
    fill_user = (
        "const B = $('Build slots').first().json; const c = $json.ctx || {};"
        "const want = c.wanted || B.slots.map(s => s.slot);"
        "return 'Course: ' + B.course.course_code + ' ' + B.course.course_name + '\\n' + "
        "B.slots.filter(s => want.includes(s.slot)).map(s => {"
        "  const cands = B.bank.filter(q => Number(q.unit) === s.unit && Number(q.marks) === s.marks);"
        "  return 'SLOT ' + s.slot + (s.group ? ' (either/or pair ' + s.group + ')' : '') + ' | unit ' + s.unit + ' ' + B.units[s.unit] + "
        "  ' | ' + s.co + ' | ' + s.bloom + ' | ' + s.marks + ' marks' + "
        "  (c.reasons && c.reasons[s.slot] ? '\\n  PREVIOUS ATTEMPT FAILED: ' + c.reasons[s.slot].join('; ') : '') + "
        "  '\\n  bank candidates:\\n' + cands.map(q => '   ' + q.q_id + ' [' + q.bloom + '] ' + q.question).join('\\n');"
        "}).join('\\n') + (c.filled ? '\\n\\nAlready used elsewhere in the paper (do not repeat):\\n' + "
        "Object.entries(c.filled).filter(([k]) => !want.includes(k)).map(([k, v]) => '- ' + v.question).join('\\n') : '');")
    w.code("Fill call", llm_input_js(
        "paper_slot_fill", 1, fill_user, SCHEMA_FILL, sensitive=True, workflow="M2",
        ctx_js="{ wanted: $('Build slots').first().json.slots.map(s => s.slot), filled: {}, tags: {}, round: 0 }"))
    w.sub("LLM: fill slots", "llm_exam")
    w.code("Store fill + tag call", llm_input_js(
        "bloom_co_tag", 1,
        "const B = $('Build slots').first().json;"
        "const ctx = $json.ctx; const filled = { ...ctx.filled };"
        "const got = ($json.ok && $json.data) ? $json.data.slots : [];"
        "for (const g of got) if (ctx.wanted.includes(g.slot)) {"
        "  const bq = g.source === 'bank' ? B.bank.find(q => q.q_id === g.q_id) : null;"
        "  filled[g.slot] = { source: bq ? 'bank' : 'new', q_id: bq ? bq.q_id : '', question: bq ? bq.question : String(g.question || '').trim(), bank_claimed: g.source === 'bank' }; }"
        "$json.__filled = filled;"
        "const sh = ctx.wanted.filter(s => filled[s]).map(s => [Math.random(), s]).sort((a, b) => a[0] - b[0]).map(x => x[1]);"
        "const order = sh.map((s, i) => [s, 'X' + String(i + 1).padStart(2, '0')]);"
        "$json.__blind = Object.fromEntries(order.map(([s, x]) => [x, s]));"
        "return 'Course outcomes:\\n' + B.cos.map(c => c.co_id + ': ' + c.statement).join('\\n') + "
        "'\\nUnits:\\n' + Object.entries(B.units).map(([u, t]) => u + ': ' + t).join('\\n') + "
        "'\\n\\nQuestions:\\n' + order.sort((a, b) => a[1].localeCompare(b[1])).map(([s, x]) => x + ': ' + filled[s].question).join('\\n');",
        SCHEMA_TAG, sensitive=True, workflow="M2",
        ctx_js="{ ...$json.ctx, filled: $json.__filled, blind: $json.__blind, fill_ok: $json.ok, fill_error: $json.error }"))
    w.sub("LLM: blind tag", "llm_exam")
    w.code("Validate paper", r"""
// Code decides: every slot filled once, bank ids real and in-unit, blind tags agree, no repeats.
const B = $('Build slots').first().json;
const ctx = $json.ctx; const tags = { ...ctx.tags };
for (const s of ctx.wanted) delete tags[s];   // re-filled slots need fresh blind tags
if ($json.ok && $json.data) for (const it of $json.data.items) { const s = ctx.blind[it.id]; if (s) tags[s] = it; }
const lv = b => Number(String(b).replace('L', ''));
const norm = t => String(t).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const failing = [], reasons = {}, warnings = [], seen = new Map();
const fail = (s, r) => { (reasons[s] ||= []).push(r); if (!failing.includes(s)) failing.push(s); };
for (const s of B.slots) {
  const f = ctx.filled[s.slot];
  if (!f || f.question.length < 15) { fail(s.slot, 'slot empty or question too short'); continue; }
  if (f.bank_claimed && f.source !== 'bank') fail(s.slot, 'q_id is not a real bank question id');
  if (f.source === 'bank') {
    const q = B.bank.find(x => x.q_id === f.q_id);
    if (Number(q.unit) !== s.unit) fail(s.slot, `bank question ${q.q_id} is from unit ${q.unit}, slot needs unit ${s.unit}`);
    if (Number(q.marks) !== s.marks) fail(s.slot, `bank question ${q.q_id} is a ${q.marks}-mark question, slot is ${s.marks} marks`);
  }
  const k = f.q_id || norm(f.question);
  if (seen.has(k)) fail(s.slot, `same question as slot ${seen.get(k)}`); else seen.set(k, s.slot);
  const t = tags[s.slot];
  if (!t) { fail(s.slot, 'not tagged'); continue; }
  if (t.co !== s.co) fail(s.slot, `independent tagger mapped it to ${t.co}, slot needs ${s.co}`);
  if (Number(t.unit) !== s.unit) fail(s.slot, `independent tagger mapped it to unit ${t.unit}, slot needs unit ${s.unit}`);
  const d = Math.abs(lv(t.bloom) - lv(s.bloom));
  if (d > 1) fail(s.slot, `independent tagger rated it ${t.bloom}, slot needs ${s.bloom}`);
  else if (d === 1) warnings.push(`${s.slot}: tagger rated ${t.bloom}, blueprint ${s.bloom}`);
}
// Marks + coverage are computed from the blueprint by code (the model never sets marks).
const groups = {}; let total = 0;
for (const s of B.slots) { if (s.group) groups[s.group] = s.marks; else total += s.marks; }
total += Object.values(groups).reduce((a, b) => a + b, 0);
const unitsCovered = [...new Set(B.slots.map(s => s.unit))].sort();
const cosCovered = [...new Set(B.slots.map(s => s.co))].sort();
const missingCo = B.cos.map(c => c.co_id).filter(c => !cosCovered.includes(c));
if (missingCo.length) warnings.push('Blueprint does not cover ' + missingCo.join(', '));
const round = ctx.round + 1;
return [{ json: { ctx: { ...ctx, tags, round, failing, reasons, wanted: failing },
  needs_repair: failing.length > 0 && round <= 3, warnings, total, unitsCovered, cosCovered } }];""")
    w.if_true("Needs repair?", "={{ $json.needs_repair }}")
    w.code("Repair fill call", llm_input_js(
        "paper_slot_fill", 1, fill_user, SCHEMA_FILL, sensitive=True, workflow="M2",
        ctx_js="$json.ctx"))
    w.code("Render paper", JS_TABLES + f"""
// Template v1 (layout = code). TODO(VIIT): real paper header, instructions, duration.
const B = $('Build slots').first().json; const V = $json; const cfg = {CFG};
const ok = V.ctx.failing.length === 0;
const td = 'style="border:1px solid #444;padding:6px;vertical-align:top"';
const row = s => {{ const f = V.ctx.filled[s.slot] || {{ question: '(unfilled)' }};
  return `<tr><td ${{td}}>${{s.slot}}</td><td ${{td}}>${{esc(f.question)}}</td><td ${{td}}>${{s.co}}</td><td ${{td}}>${{s.bloom}}</td><td ${{td}}>${{s.marks}}</td></tr>`; }};
const A = B.slots.filter(s => s.part === 'A').map(row).join('');
const groups = [...new Set(B.slots.filter(s => s.part === 'B').map(s => s.group))];
const Bp = groups.map(g => B.slots.filter(s => s.group === g).map(row).join(`<tr><td ${{td}} colspan="5" style="text-align:center"><b>OR</b></td></tr>`)).join('');
const head = `<tr><th ${{td}}>Q</th><th ${{td}}>Question</th><th ${{td}}>CO</th><th ${{td}}>Bloom</th><th ${{td}}>Marks</th></tr>`;
const now = new Date().toISOString();
const html = `<html><body style="font-family:Arial;font-size:11pt">
<p style="color:#b00;font-size:9pt">CONFIDENTIAL - ${{B.paper_id}} - generated for ${{esc(B.faculty_email)}} at ${{now}} - do not copy or forward</p>
<h2 style="text-align:center">${{esc(cfg.institution)}}</h2>
<h3 style="text-align:center">${{esc(B.exam)}}: ${{esc(B.course.course_code)}} ${{esc(B.course.course_name)}}</h3>
<p>Max. marks: ${{V.total}} &nbsp;&nbsp; Time: TODO(VIIT) &nbsp;&nbsp; Answer all of Part A and one question from each pair in Part B.</p>
<h3>Part A</h3><table style="border-collapse:collapse;width:100%">${{head}}${{A}}</table>
<h3>Part B</h3><table style="border-collapse:collapse;width:100%">${{head}}${{Bp}}</table>
<p style="color:#b00;font-size:9pt">CONFIDENTIAL - ${{B.paper_id}} - template v1</p></body></html>`;
const meta = {{ name: B.paper_id + ' (DRAFT, CONFIDENTIAL)', mimeType: 'application/vnd.google-apps.document',
  parents: [cfg.folder_papers], copyRequiresWriterPermission: true, writersCanShare: false }};
const BD = 'viit_boundary_qp';
const multipart = `--${{BD}}\\r\\nContent-Type: application/json; charset=UTF-8\\r\\n\\r\\n${{JSON.stringify(meta)}}\\r\\n--${{BD}}\\r\\nContent-Type: text/html; charset=UTF-8\\r\\n\\r\\n${{html}}\\r\\n--${{BD}}--`;
const summary = `<p><b>${{B.paper_id}}</b>: ${{B.slots.length}} slots, total ${{V.total}} marks, units ${{V.unitsCovered.join(',')}}, ${{V.cosCovered.join(',')}}. Repair rounds used: ${{V.ctx.round - 1}}.</p>` +
  (ok ? '<p style="color:#070"><b>All rules pass.</b></p>' : '<p style="color:#b00"><b>Still failing after 3 repairs:</b><br>' + V.ctx.failing.map(s => s + ': ' + V.ctx.reasons[s].map(esc).join('; ')).join('<br>') + '</p>') +
  (V.warnings.length ? '<p>Notes for HoD: ' + V.warnings.map(esc).join('; ') + '</p>' : '');
return [{{ json: {{ multipart, ok, summary, total: V.total, rounds: V.ctx.round - 1, failing: V.ctx.failing.length, warnings: V.warnings }} }}];""")
    w.http("Save to RESTRICTED folder", "POST",
           "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
           "&fields=id,webViewLink", "drive", raw_body="={{ $json.multipart }}",
           raw_type="multipart/related; boundary=viit_boundary_qp")
    w.http("Log paper (DRAFT)", "POST", append_url("papers"), "sheets", json_body=(
        "={{ JSON.stringify({ values: [[ $('Build slots').first().json.paper_id, "
        "$('Build slots').first().json.course.course_code, $('Build slots').first().json.exam, "
        "$('Render paper').first().json.ok ? 'DRAFT' : 'DRAFT_FAILING', new Date().toISOString(), "
        "$('Save to RESTRICTED folder').first().json.id, $('Render paper').first().json.total, "
        "$('Build slots').first().json.slots.length, $('Render paper').first().json.rounds, "
        "$('Render paper').first().json.failing + ' failing slots' ]] }) }}"))
    form_page(w, "Review paper", "Review the draft paper", (
        "={{ $('Render paper').first().json.summary + '<p>Open the draft (restricted folder): "
        "<a target=\"_blank\" href=\"' + $('Save to RESTRICTED folder').first().json.webViewLink + "
        "'\">' + $('Build slots').first().json.paper_id + '</a></p>' + "
        "($('Render paper').first().json.ok ? '<p>Submit sends the HoD a mail with the paper id and folder link only. Cancel keeps it as DRAFT; nothing is sent.</p>' : '<p>The paper cannot go to the HoD until all rules pass. Start a new paper.</p>') }}"),
        ["Submit to HoD", "Cancel"])
    w.if_true("Submit and rules pass?",
              "={{ $json.Decision === 'Submit to HoD' && $('Render paper').first().json.ok }}")
    w.add("HoD approval (Gmail)", "n8n-nodes-base.gmail", 2.1, {
        "operation": "sendAndWait",
        "sendTo": f"={{{{ {CFG}.hod_email }}}}",
        "subject": "={{ 'Approval needed: question paper ' + $('Build slots').first().json.paper_id }}",
        "message": ("={{ 'A question paper draft is waiting for approval.\\nPaper id: ' + "
                    "$('Build slots').first().json.paper_id + '\\nFaculty: ' + "
                    "$('Build slots').first().json.faculty_email + '\\nRule checks: passed (' + "
                    "$('Render paper').first().json.rounds + ' repair rounds)\\n"
                    "Open (restricted, sign-in required): ' + "
                    "$('Save to RESTRICTED folder').first().json.webViewLink }}"),
        "approvalOptions": {"values": {"approvalType": "double", "approveLabel": "Approve",
                                       "disapproveLabel": "Reject"}},
        "options": {"appendAttribution": False}}, creds=["gmail"], webhookId=_wid("gmail"))
    w.if_true("Approved?", "={{ $json.data.approved }}")
    doc = "$('Save to RESTRICTED folder').first().json.id"
    w.http("Mark APPROVED", "PATCH", f"={DRIVE}/{{{{ {doc} }}}}?fields=id", "drive",
           json_body="={{ JSON.stringify({ name: $('Build slots').first().json.paper_id + "
                     "' (APPROVED, CONFIDENTIAL)', copyRequiresWriterPermission: true }) }}")
    w.http("Export PDF", "GET", f"={DRIVE}/{{{{ {doc} }}}}/export?mimeType=application/pdf",
           "drive", file_response=True)
    w.add("Save PDF (RESTRICTED)", "n8n-nodes-base.googleDrive", 3, {
        "name": "={{ $('Build slots').first().json.paper_id + ' (APPROVED, CONFIDENTIAL).pdf' }}",
        "driveId": {"__rl": True, "value": "My Drive", "mode": "list",
                    "cachedResultName": "My Drive"},
        "folderId": {"__rl": True, "value": f"={{{{ {CFG}.folder_papers }}}}", "mode": "id"},
        "inputDataFieldName": "data", "options": {}}, creds=["drive"])
    for status, node in (("APPROVED", "Log paper (APPROVED)"), ("REJECTED", "Log paper (REJECTED)")):
        w.http(node, "POST", append_url("papers"), "sheets", json_body=(
            "={{ JSON.stringify({ values: [[ $('Build slots').first().json.paper_id, "
            "$('Build slots').first().json.course.course_code, $('Build slots').first().json.exam, "
            f"'{status}', new Date().toISOString(), "
            f"{'$(' + chr(39) + 'Save PDF (RESTRICTED)' + chr(39) + ').first().json.id' if status == 'APPROVED' else doc}, "
            "$('Render paper').first().json.total, $('Build slots').first().json.slots.length, "
            "$('Render paper').first().json.rounds, '' ]] }) }}"))
        w.http(f"Log {status.lower()} decision", "POST", append_url("approvals"), "sheets",
               json_body=(f"={{{{ JSON.stringify({{ values: [[ new Date().toISOString(), "
                          f"'question_paper', $('Build slots').first().json.paper_id, "
                          f"$('Build slots').first().json.faculty_email, {CFG}.hod_email, "
                          f"'{status}', '' ]] }}) }}}}"))

    w.chain("Faculty: new question paper", "Get config", "Load blueprint + bank", "Build slots",
            "Fill call", "LLM: fill slots", "Store fill + tag call", "LLM: blind tag",
            "Validate paper", "Needs repair?")
    w.link("Needs repair?", "Repair fill call", 0)
    w.link("Repair fill call", "LLM: fill slots")
    w.link("Needs repair?", "Render paper", 1)
    w.chain("Render paper", "Save to RESTRICTED folder", "Log paper (DRAFT)", "Review paper",
            "Submit and rules pass?")
    w.link("Submit and rules pass?", "HoD approval (Gmail)", 0)
    w.chain("HoD approval (Gmail)", "Approved?")
    w.link("Approved?", "Mark APPROVED", 0)
    w.chain("Mark APPROVED", "Export PDF", "Save PDF (RESTRICTED)", "Log paper (APPROVED)",
            "Log approved decision")
    w.link("Approved?", "Log paper (REJECTED)", 1)
    w.chain("Log paper (REJECTED)", "Log rejected decision")
    for n, dy in (("Log paper (REJECTED)", 220),
                  ("Log rejected decision", 220), ("Repair fill call", 220)):
        w.nudge(n, dy)
    _split_generation(w)
    return w


GEN_NODES = ["Get config", "Load blueprint + bank", "Build slots", "Fill call", "LLM: fill slots",
             "Store fill + tag call", "LLM: blind tag", "Validate paper", "Needs repair?",
             "Repair fill call", "Render paper", "Save to RESTRICTED folder", "Log paper (DRAFT)"]
# Only these fields ever leave the generation sub-workflow (ids, counts, rules summary).
SAFE = {
    "Get config": "{ db_id: g.db_id, cfg: g.cfg }",
    "Build slots": "{ paper_id: b.paper_id, exam: b.exam, faculty_email: b.faculty_email, "
                   "course: { course_code: b.course.course_code }, "
                   "slots: b.slots.map(s => ({ slot: s.slot, part: s.part, marks: s.marks, co: s.co, bloom: s.bloom, unit: s.unit })) }",
    "Render paper": "{ ok: r.ok, summary: r.summary, total: r.total, rounds: r.rounds, failing: r.failing }",
    "Save to RESTRICTED folder": "{ id: d.id, webViewLink: d.webViewLink }",
}


def _inline_llm(g: WF, exec_name: str, prefix: str) -> None:
    """Replace an Execute-Workflow call to the LLM sub-workflow with a renamed copy of its nodes."""
    import copy
    import re

    from wf_core import build_llm
    llm = build_llm(exam=True)
    names = {n["name"] for n in llm.nodes if n["type"] != "n8n-nodes-base.executeWorkflowTrigger"}
    ren = lambda s: prefix + s  # noqa: E731
    ex = next(n for n in g.nodes if n["name"] == exec_name)
    x0, y0 = ex["position"]
    for n in llm.nodes:
        if n["name"] not in names:
            continue
        m = copy.deepcopy(n)
        m["name"] = ren(n["name"])
        m["id"] = str(uuid.uuid5(uuid.NAMESPACE_URL, "m2gen" + m["name"]))
        txt = json.dumps(m["parameters"])
        for nm in names:
            txt = txt.replace(f"$('{nm}')", f"$('{ren(nm)}')")
        m["parameters"] = json.loads(txt)
        m["position"] = [x0 + n["position"][0] - 240, y0 + 300 + (60 if prefix == "Tag " else 0)]
        g.nodes.append(m)
    for a, c in llm.conns.items():
        if a in names:
            g.conns[ren(a)] = {"main": [[{**e, "node": ren(e["node"])} for e in outs]
                                        for outs in c["main"]]}
    # rewire: incoming -> Prep, Return -> old outgoing
    for a, c in g.conns.items():
        for outs in c["main"]:
            for e in outs:
                if e["node"] == exec_name:
                    e["node"] = ren("Prep")
    g.conns[ren("Return")] = g.conns.pop(exec_name)
    g.nodes.remove(ex)
    del re


def _split_generation(w: WF) -> None:
    """n8n stores the whole run whenever it pauses on a form page, so the paper text must never
    be in the main M2 run. Generation (all question text) runs in a no-history sub-workflow with
    no pauses; it returns only SAFE fields, re-exposed by same-named stub nodes."""
    WF_IDS["m2_gen"] = "viitM2generate00"
    g = WF("m2_gen", "M2 Question Paper: generate (sub-workflow, no history)", settings={
        "saveDataSuccessExecution": "none", "saveDataErrorExecution": "none",
        "saveManualExecutions": False, "saveExecutionProgress": False})
    trig = "Faculty: new question paper"
    g.add("From M2", "n8n-nodes-base.executeWorkflowTrigger", 1.1, {"inputSource": "passthrough"})
    g.code(trig, "return [{ json: $('From M2').first().json }];")
    moved = [n for n in w.nodes if n["name"] in GEN_NODES]
    g.nodes += moved
    g.conns.update({a: c for a, c in w.conns.items() if a in GEN_NODES})
    g.conns.pop("Log paper (DRAFT)", None)
    g.chain("From M2", trig, "Get config")
    g.code("Safe result", f"""
const g = $('Get config').first().json, b = $('Build slots').first().json;
const r = $('Render paper').first().json, d = $('Save to RESTRICTED folder').first().json;
return [{{ json: {{ {', '.join(f'{json.dumps(k)}: {v}' for k, v in SAFE.items())} }} }}];""")
    g.link("Log paper (DRAFT)", "Safe result")
    # Nested sub-workflow runs keep their data regardless of settings: inline the model calls.
    _inline_llm(g, "LLM: fill slots", "Fill ")
    _inline_llm(g, "LLM: blind tag", "Tag ")
    # main: trigger -> generate (wait) -> stubs -> Review paper
    w.nodes = [n for n in w.nodes if n["name"] not in GEN_NODES]
    for a in GEN_NODES:
        w.conns.pop(a, None)
    w.conns[trig] = {"main": [[]]}
    w.sub("Generate paper (no history)", "m2_gen")
    w.link(trig, "Generate paper (no history)")
    prev = "Generate paper (no history)"
    for k in SAFE:
        w.code(k, f"return [{{ json: $('Generate paper (no history)').first().json[{json.dumps(k)}] }}];")
        w.link(prev, k)
        prev = k
    w.link(prev, "Review paper")
    w.extra = [g]
