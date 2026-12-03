"""00 Setup, 01 Get config (sub-workflow), 02 LLM call (sub-workflow)."""

from __future__ import annotations

import csv
import json

from n8nlib import ROOT, SHEETS, WF

DB_NAME = "VIIT Agent2 DB"
DRIVE = "https://www.googleapis.com/drive/v3/files"

# Tabs created empty (header only) in addition to the seed tabs.
EMPTY_TABS = {
    "lesson_plans": ["plan_id", "course_code", "version", "status", "faculty_email", "ts",
                     "doc_url", "pdf_url", "note"],
    "lesson_plan_sessions": ["plan_id", "session_no", "date", "unit_no", "topic", "co",
                             "learning_outcome", "teaching_method", "activity", "assessment"],
    "co_po": ["plan_id", "co_id"] + [f"PO{i}" for i in range(1, 13)] + ["justification"],
    "approvals": ["ts", "item_type", "item_id", "requested_by", "approver", "decision", "note"],
    "papers": ["paper_id", "course_code", "exam", "status", "ts", "file_id", "total_marks",
               "slots", "repair_rounds", "note"],
    "quizzes": ["quiz_id", "course_code", "unit_no", "status", "ts", "notes_doc_url", "form_url",
                "n_questions", "note"],
    "resources": ["course_code", "unit_no", "topic", "title", "url", "source", "type", "score",
                  "reason", "ts"],
    "llm_calls": ["ts", "workflow", "prompt_name", "prompt_version", "provider", "model",
                  "input_tokens", "output_tokens", "valid", "error"],
}
SEED_TABS = ["config", "courses", "syllabus", "course_outcomes", "program_outcomes", "calendar",
             "blueprint", "question_bank"]


def _num(v: str):
    try:
        return int(v)
    except ValueError:
        return v


def seed_tables(hod_email: str) -> dict[str, list[list]]:
    out: dict[str, list[list]] = {}
    for tab in SEED_TABS:
        with open(ROOT / "data" / "seed" / f"{tab}.csv", encoding="utf-8") as f:
            rows = [[_num(c) for c in r] for r in csv.reader(f)]
        out[tab] = rows
    out["config"] = [r if r[0] != "hod_email" else ["hod_email", hod_email, r[2]]
                     for r in out["config"]]
    out["config"].append(["demo_allow_self_approval", "FALSE",
                          "TRUE only for a one-person demo"])
    for tab, head in EMPTY_TABS.items():
        out[tab] = [head]
    return out


def build_setup(hod_email: str) -> WF:
    w = WF("setup", "00 Setup (run once): Drive folders + Sheets DB")
    w.add("Run setup once", "n8n-nodes-base.manualTrigger", 1, {})
    q = (f"name='{DB_NAME}' and trashed=false and "
         "mimeType='application/vnd.google-apps.spreadsheet'")
    w.http("Already set up?", "GET",
           f"={DRIVE}?q={{{{ encodeURIComponent({json.dumps(q)}) }}}}&fields=files(id,name)",
           "drive")
    w.code("Stop if DB exists", """
if (($json.files || []).length) throw new Error('VIIT Agent2 DB already exists (' + $json.files[0].id + '). Setup runs once only.');
return [{ json: {} }];""")
    w.http("Create root folder", "POST", f"={DRIVE}?fields=id,name", "drive",
           json_body='={{ JSON.stringify({ name: "VIIT Agent2 (no-code)", '
                     'mimeType: "application/vnd.google-apps.folder" }) }}')
    w.code("Subfolders", """
const parent = $json.id;
const names = ['Drafts', 'Released (HoD approved)', 'Question Papers - RESTRICTED', 'Lecture Material'];
return names.map(name => ({ json: { name, parent } }));""")
    w.http("Create subfolder", "POST", f"={DRIVE}?fields=id,name", "drive",
           json_body='={{ JSON.stringify({ name: $json.name, parents: [$json.parent], '
                     'mimeType: "application/vnd.google-apps.folder", '
                     'description: $json.name.includes("RESTRICTED") ? '
                     '"Question papers only. Do not share this folder." : "" }) }}')
    seed = seed_tables(hod_email)
    w.code("Build DB body", f"""
const SEED = {json.dumps(seed)};
const root = $('Create root folder').first().json.id;
const ids = Object.fromEntries($input.all().map(i => [i.json.name, i.json.id]));
SEED.config.push(['folder_root', root, 'Drive folder']);
SEED.config.push(['folder_drafts', ids['Drafts'], 'Drive folder']);
SEED.config.push(['folder_released', ids['Released (HoD approved)'], 'Drive folder (IQAC may view)']);
SEED.config.push(['folder_papers', ids['Question Papers - RESTRICTED'], 'RESTRICTED: never share']);
SEED.config.push(['folder_lecture', ids['Lecture Material'], 'Drive folder']);
const tabs = Object.keys(SEED);
return [{{ json: {{
  root,
  addTabs: {{ requests: [
    ...tabs.map(title => ({{ addSheet: {{ properties: {{ title, gridProperties: {{ frozenRowCount: 1 }} }} }} }})),
    {{ deleteSheet: {{ sheetId: 0 }} }} ] }},
  values: {{ valueInputOption: 'RAW', data: tabs.map(t => ({{ range: t + '!A1', values: SEED[t] }})) }}
}} }}];""")
    w.http("Create DB file", "POST", f"={DRIVE}?fields=id,webViewLink", "drive",
           json_body=f'={{{{ JSON.stringify({{ name: "{DB_NAME}", parents: [$json.root], '
                     'mimeType: "application/vnd.google-apps.spreadsheet" }) }}')
    w.http("Add tabs", "POST", f"={SHEETS}{{{{ $json.id }}}}:batchUpdate", "sheets",
           json_body="={{ JSON.stringify($('Build DB body').first().json.addTabs) }}")
    w.http("Write seed data", "POST",
           f"={SHEETS}{{{{ $('Create DB file').first().json.id }}}}/values:batchUpdate",
           "sheets", json_body="={{ JSON.stringify($('Build DB body').first().json.values) }}")
    w.code("Done", """
return [{ json: { ok: true, db_url: $('Create DB file').first().json.webViewLink,
  cells_written: $json.totalUpdatedCells } }];""")
    w.chain("Run setup once", "Already set up?", "Stop if DB exists", "Create root folder",
            "Subfolders", "Create subfolder", "Build DB body", "Create DB file", "Add tabs",
            "Write seed data", "Done")
    return w


def build_config() -> WF:
    w = WF("config", "01 Get config (sub-workflow)")
    w.add("Called by a module", "n8n-nodes-base.executeWorkflowTrigger", 1.1,
          {"inputSource": "passthrough"})
    q = (f"name='{DB_NAME}' and trashed=false and "
         "mimeType='application/vnd.google-apps.spreadsheet'")
    w.http("Find DB", "GET",
           f"={DRIVE}?q={{{{ encodeURIComponent({json.dumps(q)}) }}}}&fields=files(id)",
           "drive", executeOnce=True)
    w.http("Read config", "GET", f"={SHEETS}{{{{ $json.files[0].id }}}}/values/config!A:B",
           "sheets")
    w.code("Config", """
const db_id = $('Find DB').first().json.files[0].id;
const rows = ($json.values || []).slice(1);
const cfg = Object.fromEntries(rows.map(r => [r[0], r[1] ?? '']));
return [{ json: { db_id, cfg } }];""")
    w.chain("Called by a module", "Find DB", "Read config", "Config")
    return w


def build_doc_comment() -> WF:
    """Append a 'Changes Requested by HoD' section at the END of a draft Google Doc.
    Never edits existing content; skips if this exact decision (timestamp) is already there."""
    w = WF("doc_comment", "03 Add HoD comment to draft Doc (sub-workflow)")
    w.add("Called by approval", "n8n-nodes-base.executeWorkflowTrigger", 1.1,
          {"inputSource": "passthrough"})
    docs = "https://docs.googleapis.com/v1/documents/"
    w.http("Read Doc", "GET", f"={docs}{{{{ $json.doc_id }}}}", "docs")
    w.code("Build append", r"""
const p = $('Called by approval').first().json; const doc = $json;
const content = (doc.body || {}).content || [];
const text = content.map(e => ((e.paragraph || {}).elements || []).map(x => (x.textRun || {}).content || '').join('')).join('');
const heading = 'Changes Requested by HoD';
const body = `Decision: ${p.decision}\nReviewer: ${p.reviewer}\nTimestamp: ${p.ts}\nComment: ${p.comment}`;
if (text.includes(`Timestamp: ${p.ts}`)) return [{ json: { skip: true, requests: [] } }];
const idx = content[content.length - 1].endIndex - 1;      // just before the final newline
const requests = [
  { insertText: { location: { index: idx }, text: '\n' + heading + '\n' + body } },
  { updateParagraphStyle: { range: { startIndex: idx + 1, endIndex: idx + 2 + heading.length },
      paragraphStyle: { namedStyleType: 'HEADING_2' }, fields: 'namedStyleType' } },
  { updateTextStyle: { range: { startIndex: idx + 1, endIndex: idx + 1 + heading.length },
      textStyle: { bold: true, foregroundColor: { color: { rgbColor: { red: 0.75, green: 0, blue: 0 } } } },
      fields: 'bold,foregroundColor' } } ];
return [{ json: { skip: false, requests } }];""")
    w.if_true("Already there?", "={{ $json.skip }}")
    w.http("Append section", "POST",
           f"={docs}{{{{ $('Called by approval').first().json.doc_id }}}}:batchUpdate", "docs",
           json_body="={{ JSON.stringify({ requests: $json.requests }) }}")
    w.code("Result", "return [{ json: { ok: true, appended: $('Build append').first().json.skip === false } }];")
    w.chain("Called by approval", "Read Doc", "Build append", "Already there?")
    w.link("Already there?", "Result", 0)
    w.link("Already there?", "Append section", 1)
    w.link("Append section", "Result")
    return w


def build_backfill(item_id: str = "TST101-LP-v3") -> WF:
    """Test util: put an existing CHANGES_REQUESTED comment (read from the audit rows, not
    retyped) into that item's draft Doc. Read-only on Sheets; append-only on the Doc."""
    from n8nlib import batchget_url
    w = WF("backfill", f"94 Util: add HoD comment to Doc for {item_id} (test only)")
    w.add("Run", "n8n-nodes-base.manualTrigger", 1, {})
    w.sub("Get config", "config")
    w.http("Read audit", "GET", batchget_url(["approvals", "lesson_plans"]), "sheets")
    w.code("Find decision", r"""
const ITEM = %s;
const tab = n => { const vr = $json.valueRanges.find(v => v.range.startsWith(n)); const [h, ...r] = vr.values; return r.map(x => Object.fromEntries(h.map((k, i) => [k, x[i] ?? '']))); };
const a = tab('approvals').filter(r => r.item_id === ITEM && r.decision === 'CHANGES_REQUESTED').pop();
if (!a) throw new Error('No CHANGES_REQUESTED row for ' + ITEM);
const lp = tab('lesson_plans').filter(r => r.plan_id === ITEM && r.doc_url).pop();
const doc_id = (lp.doc_url.match(/\/d\/([^/]+)/) || [])[1];
return [{ json: { doc_id, decision: a.decision, comment: a.note, ts: a.ts, reviewer: 'HoD (' + a.approver + ')' } }];""" % json.dumps(item_id))
    w.sub("Add HoD comment to Doc", "doc_comment")
    w.chain("Run", "Get config", "Read audit", "Find decision", "Add HoD comment to Doc")
    return w


def build_llm(exam: bool = False) -> WF:
    """One place for every model call: Gemini primary -> Gemini secondary -> Groq; logged.
    exam=True: identical copy for question papers that keeps NO execution history."""
    if exam:
        w = WF("llm_exam", "02b LLM call - exam (sub-workflow, no history)", settings={
            "saveDataSuccessExecution": "none", "saveDataErrorExecution": "none",
            "saveManualExecutions": False, "saveExecutionProgress": False})
    else:
        w = WF("llm", "02 LLM call (sub-workflow)")
    w.add("Called by a module", "n8n-nodes-base.executeWorkflowTrigger", 1.1,
          {"inputSource": "passthrough"})
    w.code("Prep", r"""
const p = $input.first().json;
const parts = [];
if (p.pdf_b64) parts.push({ inline_data: { mime_type: 'application/pdf', data: p.pdf_b64 } });
parts.push({ text: p.user });
const gemini = {
  systemInstruction: { parts: [{ text: p.system }] },
  contents: [{ role: 'user', parts }],
  generationConfig: { responseMimeType: 'application/json', responseJsonSchema: p.schema, temperature: 0.4 }
};
const groq = {
  model: p.cfg.groq_model || 'openai/gpt-oss-120b',
  messages: [
    { role: 'system', content: p.system + '\n\nReturn ONLY a JSON object valid against this JSON Schema:\n' + JSON.stringify(p.schema) },
    { role: 'user', content: p.user } ],
  response_format: { type: 'json_object' }, temperature: 0.4
};
return [{ json: { ...p, gemini, groq,
  m1: p.cfg.gemini_model_primary || 'gemini-3.5-flash-lite',
  m2: p.cfg.gemini_model_secondary || 'gemini-3.1-flash-lite',
  groq_ok: !p.pdf_b64 } }];""")
    gurl = "=https://generativelanguage.googleapis.com/v1beta/models/{{ $('Prep').first().json.%s }}:generateContent"
    body = "={{ JSON.stringify($('Prep').first().json.gemini) }}"
    w.http("Gemini primary", "POST", gurl % "m1", "gemini", json_body=body,
           on_error="continueErrorOutput")
    w.http("Gemini secondary", "POST", gurl % "m2", "gemini", json_body=body,
           on_error="continueErrorOutput")
    w.if_true("Groq allowed?", "={{ $('Prep').first().json.groq_ok }}")
    w.http("Groq fallback", "POST", "https://api.groq.com/openai/v1/chat/completions", "groq",
           json_body="={{ JSON.stringify($('Prep').first().json.groq) }}",
           on_error="continueErrorOutput")
    w.code("Normalize", r"""
const p = $('Prep').first().json;
const r = $input.first().json;
let text = null, provider = null, model = null, inTok = 0, outTok = 0, err = null;
if (r.candidates) {
  provider = 'gemini'; model = r.modelVersion || p.m1;
  text = ((r.candidates[0].content || {}).parts || []).map(x => x.text || '').join('');
  inTok = (r.usageMetadata || {}).promptTokenCount || 0;
  outTok = (r.usageMetadata || {}).candidatesTokenCount || 0;
} else if (r.choices) {
  provider = 'groq'; model = r.model;
  text = r.choices[0].message.content;
  inTok = (r.usage || {}).prompt_tokens || 0; outTok = (r.usage || {}).completion_tokens || 0;
} else {
  err = 'all providers failed: ' + JSON.stringify(r.error || r).slice(0, 200);
}
let data = null, valid = false;
if (text) {
  try { data = JSON.parse(text.trim().replace(/^```(json)?\s*/, '').replace(/```$/, '')); valid = true; }
  catch (e) { err = 'invalid JSON'; }
}
if (valid) for (const k of (p.schema.required || [])) if (!(k in data)) { valid = false; err = 'missing key ' + k; }
if (p.sensitive && err) err = err.split(':')[0];   // exam data: never keep provider text
return [{ json: { ok: valid, data: valid ? data : null, provider, model, in_tok: inTok, out_tok: outTok,
  error: valid ? null : err, ctx: p.ctx, db_id: p.db_id,
  log: [new Date().toISOString(), p.workflow, p.prompt_name, p.prompt_version, provider || '', model || '',
        inTok, outTok, valid ? 'TRUE' : 'FALSE', valid ? '' : String(err)] } }];""")
    w.http("Log to llm_calls", "POST",
           f"={SHEETS}{{{{ $json.db_id }}}}/values/llm_calls!A1:append"
           "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
           json_body="={{ JSON.stringify({ values: [$json.log] }) }}")
    w.code("Return", "const r = $('Normalize').first().json; delete r.log; return [{ json: r }];")
    w.chain("Called by a module", "Prep", "Gemini primary", "Normalize", "Log to llm_calls",
            "Return")
    w.link("Gemini primary", "Gemini secondary", 1)
    w.link("Gemini secondary", "Normalize", 0)
    w.link("Gemini secondary", "Groq allowed?", 1)
    w.link("Groq allowed?", "Groq fallback", 0)
    w.link("Groq allowed?", "Normalize", 1)
    w.link("Groq fallback", "Normalize", 0)
    w.link("Groq fallback", "Normalize", 1)
    return w
