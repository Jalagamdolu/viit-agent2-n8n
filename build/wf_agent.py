"""06 VIIT Agent (chat front door) + 07 status sub-workflow.

Faculty chat with an n8n AI Agent (Gemini Flash-Lite, Groq fallback). The agent never drafts
academic content: its tools return the right module form PRE-FILLED (faculty review + HoD
approval stay exactly as in M1-M4) or read status from the DB sheet.
"""

from __future__ import annotations

import json
import os
import uuid

from n8nlib import BASE_URL, CRED_TYPES, JS_TABLES, ROOT, WF, WF_IDS, batchget_url, prompt

WF_IDS.update(agent="viit06agentchat0", status_tool="viit07agentstat0",
              link_tool="viit08agentlink0")
LC = "@n8n/n8n-nodes-langchain."
# Public demo safety: agent runs per day (IST), counted in the workflow's static data.
DAILY_CHAT_LIMIT = int(os.environ.get("VIIT_CHAT_LIMIT", "100"))


def _form_url(key: str) -> str:
    wf = json.loads((ROOT / "workflows" / f"{key}.json").read_text(encoding="utf-8"))
    hook = next(n["webhookId"] for n in wf["nodes"] if n["type"].endswith("formTrigger"))
    return f"{BASE_URL}/form/{hook}"


def _ai(w: WF, a: str, b: str, kind: str, index: int = 0) -> None:
    outs = w.conns.setdefault(a, {}).setdefault(kind, [[]])
    outs[0].append({"node": b, "type": kind, "index": index})


def build_status_tool() -> WF:
    w = WF("status_tool", "07 Agent tool: check status (sub-workflow)")
    w.add("From agent", "n8n-nodes-base.executeWorkflowTrigger", 1.1,
          {"workflowInputs": {"values": [{"name": "query"}]}})
    w.sub("Get config", "config")
    w.http("Read status tabs", "GET",
           batchget_url(["lesson_plans", "papers", "quizzes", "approvals", "s2_lesson_plans",
                         "syllabus_extractions", "syllabus_verifications"]), "sheets")
    w.code("Summarise", JS_TABLES + r"""
// Latest status per item (+ latest HoD comment). Question papers: status only, never text.
const q = String($('From agent').first().json.query || '').trim().toLowerCase();
const T = tables($json);
const items = {};
const put = (id, kind, status, ts, link) => { const k = items[id];
  if (!k || ts >= k.ts) items[id] = { id, kind, status, ts, link: link || (k && k.link) || '' }; };
T.lesson_plans.forEach(r => put(r.plan_id, 'lesson plan', r.status, r.ts, r.pdf_url || r.doc_url));
T.papers.forEach(r => put(r.paper_id, 'question paper', r.status, r.ts, ''));
T.quizzes.forEach(r => put(r.quiz_id, 'lecture material + quiz', r.status, r.ts, r.form_url || r.notes_doc_url));
T.s2_lesson_plans.forEach(r => put(r.plan_id, 'lesson plan (S2)', r.status, r.ts, r.doc_url));
T.syllabus_extractions.forEach(r => put(r.extraction_id, 'syllabus extraction (S1)', r.status, r.ts, ''));
for (const v of T.syllabus_verifications) { const it = items[v.extraction_id]; if (it && v.ts >= it.ts) { it.status = v.decision; it.ts = v.ts; if (v.notes) it.comment = v.notes; } }
for (const a of T.approvals) { const it = items[a.item_id]; if (it && a.note && !/^https?:/.test(a.note)) it.comment = a.note; }
let list = Object.values(items).filter(i => !q || i.id.toLowerCase().includes(q));
list.sort((a, b) => (a.ts < b.ts ? 1 : -1));
list = list.slice(0, 12);
const ist = t => { const d = new Date(t); return isNaN(d) ? String(t) : d.toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }) + ' IST'; };
const res = T.approvals.filter(a => a.item_type === 'resources' && (!q || a.item_id.toLowerCase().includes(q)))
  .slice(-3).map(a => `resources ${a.item_id}: ${a.decision} at ${ist(a.ts)}` + (a.note && !/^https?:/.test(a.note) ? ` (HoD: ${a.note})` : ''));
const lines = list.map(i => `${i.id} (${i.kind}): ${i.status} at ${ist(i.ts)}` + (i.comment ? ` | HoD comment: ${i.comment}` : '') + (i.link ? ` | ${i.link}` : ''));
return [{ json: { response: (lines.concat(res).join('\n')) || 'No matching items.' } }];""")
    w.chain("From agent", "Get config", "Read status tabs", "Summarise")
    return w




def build_link_tool() -> WF:
    """08: validates the agent's arguments and returns a PRE-FILLED module form link.
    (A workflow tool, because Gemini rejects n8n Code tools with a manual input schema.)"""
    spec = {
        "m1": {"url": _form_url("m1"), "fields": {"faculty_email": "Faculty email", "course_code": "Course code"},
               "allowed": {"course_code": ["SYN-CS301", "TST101"]}, "required": ["faculty_email", "course_code"]},
        "m2": {"url": _form_url("m2"), "fields": {"faculty_email": "Faculty email", "course_code": "Course code"},
               "allowed": {"course_code": ["SYN-CS301"]}, "required": ["faculty_email", "course_code"]},
        "m3": {"url": _form_url("m3"), "fields": {"faculty_email": "Faculty email", "course_code": "Course code",
                                                  "unit": "Unit", "topic": "Topic focus (optional)"},
               "allowed": {"course_code": ["SYN-CS301"], "unit": ["1", "2", "3", "4", "5"]},
               "required": ["faculty_email", "course_code", "unit"]},
        "m4": {"url": _form_url("m4"), "fields": {"faculty_email": "Faculty email", "course_code": "Course code",
                                                  "unit": "Unit"},
               "allowed": {"course_code": ["SYN-CS301"], "unit": ["1", "2", "3", "4", "5", "All units"]},
               "required": ["faculty_email", "course_code", "unit"]},
    }
    w = WF("link_tool", "08 Agent tool: pre-filled form link (sub-workflow)")
    w.add("From agent", "n8n-nodes-base.executeWorkflowTrigger", 1.1, {"workflowInputs": {"values": [
        {"name": n} for n in ("module", "faculty_email", "course_code", "unit", "topic")]}})
    w.code("Build link", f"""
const SPEC = {json.dumps(spec)};
const a = $('From agent').first().json; const s = SPEC[a.module];
const dir = (($json.values || []).slice(1)).filter(r => String(r[4]).toUpperCase() === 'TRUE').map(r => String(r[0]).toLowerCase());
if (!s) return [{{ json: {{ response: 'Unknown module' }} }}];
const v = k => String(a[k] ?? '').trim();
const errs = [];
if (!/^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$/.test(v('faculty_email'))) errs.push('a valid faculty email');
else if (!dir.includes(v('faculty_email').toLowerCase())) errs.push('the faculty email as typed by the faculty ("' + v('faculty_email') + '" is not a registered faculty email; never guess one)');
for (const k of s.required) if (k !== 'faculty_email' && !v(k)) errs.push(k);
for (const [k, vals] of Object.entries(s.allowed)) if (v(k) && !vals.includes(v(k))) errs.push(`${{k}} must be one of: ${{vals.join(', ')}}`);
if (errs.length) return [{{ json: {{ response: 'Missing or invalid: ' + errs.join('; ') + '. Ask the faculty for it.' }} }}];
const qs = Object.entries(s.fields).filter(([k]) => v(k)).map(([k, label]) => encodeURIComponent(label) + '=' + encodeURIComponent(v(k))).join('&');
return [{{ json: {{ response: `Pre-filled form (faculty reviews the AI draft there, then it goes to the HoD): ${{s.url}}?${{qs}}` }} }}];""")
    w.sub("Get config", "config")
    w.http("Read directory", "GET",
           "=https://sheets.googleapis.com/v4/spreadsheets/{{ $json.db_id }}/values/faculty_directory", "sheets")
    w.chain("From agent", "Get config", "Read directory", "Build link")
    return w


def build_s1s2_tool() -> WF:
    """09: agent tool for S1/S2. action=s1_status -> extraction status + gaps (no links: the
    verification link is emailed to the faculty only). action=s2_check -> whether the extraction may
    start a lesson plan (VERIFIED by the same faculty, no open plan) + the S2 form link."""
    WF_IDS["s1s2_tool"] = "viit09agents1s20"
    w = WF("s1s2_tool", "09 Agent tool: syllabus (S1) + lesson plan S2 (sub-workflow)")
    w.add("From agent", "n8n-nodes-base.executeWorkflowTrigger", 1.1, {"workflowInputs": {"values": [
        {"name": n} for n in ("action", "extraction_id", "faculty_email")]}})
    w.sub("Get config", "config")
    w.http("Read tabs", "GET", batchget_url(["syllabus_extractions", "syllabus_gaps", "syllabus_verifications",
                                              "s2_lesson_plans"]), "sheets")
    s2_form = _form_url("s2")
    w.code("Answer", JS_TABLES + f"""
const a = $('From agent').first().json; const T = tables($json);
const id = String(a.extraction_id || '').trim(); const email = String(a.faculty_email || '').trim().toLowerCase();
const X = T.syllabus_extractions.find(r => r.extraction_id === id);
const list = T.syllabus_extractions.filter(r => !email || r.faculty_email === email).slice(-5).map(r => r.extraction_id + ' (' + r.file_name + ')');
if (!X) return [{{ json: {{ response: 'No extraction ' + (id || '(none given)') + '. Recent extractions' + (email ? ' for ' + email : '') + ': ' + (list.join(', ') || 'none') +
  '. To add a syllabus, upload the PDF to the Syllabus Inbox (or the webhook); the verification link is emailed to the faculty.' }} }}];
const v = T.syllabus_verifications.filter(r => r.extraction_id === id).pop();
const gaps = T.syllabus_gaps.filter(g => g.extraction_id === id && g.kind !== 'none');
const st = v ? v.decision : 'PENDING_VERIFICATION (link emailed to the faculty)';
if (a.action !== 's2_check')
  return [{{ json: {{ response: `${{id}} (${{X.course_code}} ${{X.course_name}}, ${{X.file_name}}): ${{st}}; ${{X.units_count}} units, ${{X.topics_count}} topics; ` +
    `${{gaps.length}} gap(s): ${{gaps.slice(0, 8).map(g => g.field + ' ' + g.kind).join(', ')}}` }} }}];
const open = T.s2_lesson_plans.filter(p => p.extraction_id === id).map(p => p.plan_id);
const last = {{}}; for (const p of T.s2_lesson_plans) if (p.extraction_id === id) last[p.plan_id] = p.status;
const busy = Object.entries(last).find(([, s]) => ['DRAFT', 'PENDING_HOD', 'HOD_APPROVED', 'DOC_FAILED'].includes(s));
const reasons = [];
if (!v || v.decision !== 'VERIFIED') reasons.push('the syllabus is not VERIFIED (' + st + ')');
if (email && X.faculty_email !== email) reasons.push('it belongs to a different faculty');
if (busy) reasons.push(`plan ${{busy[0]}} is still ${{busy[1]}}`);
return [{{ json: {{ response: reasons.length ? 'Cannot start a lesson plan for ' + id + ': ' + reasons.join('; ') + '.'
  : `${{id}} can start a lesson plan (S2). Form (works after go-live): {s2_form}?Faculty%20email=${{encodeURIComponent(X.faculty_email)}}&Extraction%20id=${{encodeURIComponent(id)}}` +
    '. If the syllabus does not print unit-to-CO mapping, the faculty enters it on the form.' }} }}];""")
    w.chain("From agent", "Get config", "Read tabs", "Answer")
    return w


def _wf_tool(w: WF, name: str, desc: str, target: str, fixed: dict, ai: dict) -> str:
    value = {**fixed, **{k: f"={{{{ $fromAI('{k}', {json.dumps(d)}, 'string') }}}}" for k, d in ai.items()}}
    cols = list(fixed) + list(ai)
    return w.add(name, LC + "toolWorkflow", 2.2, {
        "description": desc,
        "workflowId": {"__rl": True, "value": WF_IDS[target], "mode": "id"},
        "workflowInputs": {
            "mappingMode": "defineBelow", "value": value, "matchingColumns": [],
            "attemptToConvertTypes": False, "convertFieldsToString": False,
            "schema": [{"id": c, "displayName": c, "required": False, "defaultMatch": False,
                        "display": True, "canBeUsedToMatch": True, "type": "string",
                        "removed": False} for c in cols]}})


def build_agent() -> WF:
    """'VIIT Agent': standard n8n AI Agent canvas. Chat trigger -> AI Agent (Gemini, Simple Memory,
    7 workflow tools; Groq as the built-in fallback model). Because the built-in fallback did not
    trigger on every Gemini error in tests, the agent's error output also runs a backup agent on Groq
    (same memory and tools). Every turn is logged to llm_calls."""
    w = WF("agent", "VIIT Agent")
    T, A, B = "When chat message received", "AI Agent", "AI Agent (Groq backup)"
    w.add(T, LC + "chatTrigger", 1.3, {
        "public": True, "mode": "hostedChat",
        "initialMessages": "Hi! I'm the VIIT Academic Content assistant (synthetic demo).\n"
                           "I can start a lesson plan, question paper, lecture material + quiz or "
                           "resource search, check a syllabus or the status of earlier requests.",
        "options": {"title": "VIIT Agent", "subtitle": "AI drafts, rules check, HoD approves",
                    "inputPlaceholder": "e.g. What's the status of TST101-S2-v25?"}},
        webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "viit-agent-chat")), pos=[0, 0])
    opts = {"systemMessage": prompt("agent_chat", 3), "maxIterations": 6}
    chat_in = "={{ $('" + T + "').first().json.chatInput }}"
    w.add(A, LC + "agent", 3.1, {"promptType": "define", "text": chat_in, "needsFallback": True,
                                 "options": opts}, pos=[300, 0], onError="continueErrorOutput")
    w.add(B, LC + "agent", 3.1, {"promptType": "define", "text": chat_in, "options": opts}, pos=[700, -260])
    w.add("Google Gemini Chat Model", LC + "lmChatGoogleGemini", 1.2, {
        "modelName": "models/gemini-3.5-flash-lite", "options": {"temperature": 0.2}},
        creds=["gemini"], pos=[140, 260])
    w.add("Groq Chat Model", LC + "lmChatGroq", 1, {
        "model": "openai/gpt-oss-120b", "options": {"temperature": 0.2}}, creds=["groq"], pos=[280, 260])
    w.add("Simple Memory", LC + "memoryBufferWindow", 1.3, {
        "sessionIdType": "customKey", "sessionKey": "={{ $('" + T + "').first().json.sessionId }}",
        "contextWindowLength": 10}, pos=[420, 260])
    E, C1, C = "faculty email address", "course code: SYN-CS301 or TST101", "course code: SYN-CS301"
    blank = {"unit": "", "topic": ""}
    tools = [
        _wf_tool(w, "Lesson plan (M1)", "Start a lesson plan + course file (M1). Returns a pre-filled form "
                 "link; the faculty may upload a syllabus PDF there.", "link_tool", {"module": "m1", **blank},
                 {"faculty_email": E, "course_code": C1}),
        _wf_tool(w, "Question paper (M2)", "Start a question paper from the exam blueprint (M2, restricted). "
                 "Returns a form link. Never shows paper text.", "link_tool", {"module": "m2", **blank},
                 {"faculty_email": E, "course_code": C}),
        _wf_tool(w, "Lecture + quiz (M3)", "Start lecture notes, slide outline and a grounded quiz for one "
                 "unit (M3). Returns a form link.", "link_tool", {"module": "m3"},
                 {"faculty_email": E, "course_code": C, "unit": "unit number 1-5",
                  "topic": "optional topic focus, empty if none"}),
        _wf_tool(w, "Resources (M4)", "Find and rank open resources for one unit or all units (M4). Returns "
                 "a form link.", "link_tool", {"module": "m4", "topic": ""},
                 {"faculty_email": E, "course_code": C, "unit": "unit number 1-5 or 'All units'"}),
        _wf_tool(w, "Syllabus verify (S1)", "Status and gaps of a syllabus extraction (S1). The verification "
                 "link is emailed to the faculty, never returned here.", "s1s2_tool", {"action": "s1_status"},
                 {"extraction_id": "syllabus extraction id, e.g. SX-TST101-...; empty to list recent ones",
                  "faculty_email": E}),
        _wf_tool(w, "Lesson plan S2", "Check whether a VERIFIED syllabus extraction can start a lesson plan "
                 "(S2) and return its form link.", "s1s2_tool", {"action": "s2_check"},
                 {"extraction_id": "syllabus extraction id", "faculty_email": E}),
        _wf_tool(w, "Check status", "Status, HoD comment and document links of earlier requests (lesson "
                 "plans incl. S2, papers, quizzes, resources, syllabus extractions). Input: an item id or "
                 "course code, or empty for the latest items.", "status_tool", {},
                 {"query": "item id or course code; empty for all"}),
    ]
    for k, t in enumerate(tools):
        for n in w.nodes:
            if n["name"] == t:
                n["position"] = [560 + 150 * k, 260]
    w.sub("Get config", "config", pos=[1000, 0])
    isB = "$('" + B + "').isExecuted"
    w.http("Log to llm_calls", "POST",
           "=https://sheets.googleapis.com/v4/spreadsheets/{{ $json.db_id }}/values/llm_calls!A1:append"
           "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", "sheets",
           json_body=("={{ JSON.stringify({ values: [[ new Date().toISOString(), 'AGENT', 'agent_chat', 3, "
                      + isB + " ? 'groq' : 'gemini (groq fallback)', "
                      + isB + " ? 'openai/gpt-oss-120b' : 'gemini-3.5-flash-lite', '', '', "
                      "(" + isB + " ? $('" + B + "') : $('" + A + "')).first().json.output ? 'TRUE' : 'FALSE', "
                      + isB + " ? 'gemini agent failed, groq backup answered' : '' ]] }) }}"),
           pos=[1220, 0])
    w.code("Reply", "const g = " + isB + " ? $('" + B + "').first().json : $('" + A + "').first().json;\n"
           "return [{ json: { output: g.output || 'Sorry, both AI models are unavailable right now. Please try again in a minute.' } }];",
           pos=[1440, 0])
    w.add("About this agent", "n8n-nodes-base.stickyNote", 1, {
        "content": "## VIIT Agent (faculty chat)\n"
                   "Faculty ask in plain language; the agent picks a tool and replies with a **pre-filled form "
                   "link** or a **status**. Gemini Flash-Lite answers; Groq is the fallback (built-in, plus a "
                   "backup agent on the error path).\n\n"
                   "**Rules**\n"
                   "- It **never approves** anything and never writes academic content itself.\n"
                   "- It **never shows question-paper text**.\n"
                   "- Faculty review the AI draft on the form; the **HoD approves by email** "
                   "(Approve / Request changes / Reject + comment).\n"
                   "- Synthetic data only until go-live; every turn is logged to llm_calls.",
        "height": 300, "width": 600, "color": 5}, pos=[-40, -360])
    L, U, X = "Daily limit (100/day)", "Under the limit?", "Limit reached"
    w.code(L, "\n".join([
        "const sd = $getWorkflowStaticData('global');",
        "const day = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });",
        "if (sd.day !== day) { sd.day = day; sd.count = 0; }",
        f"const limit = {DAILY_CHAT_LIMIT};",
        "if (sd.count >= limit) return [{ json: { ok: false, count: sd.count, limit } }];",
        "sd.count += 1;",
        "return [{ json: { ok: true, count: sd.count, limit } }];"]), pos=[-300, 0])
    w.if_true(U, "={{ $json.ok }}", pos=[-110, 0])
    w.code(X, "return [{ json: { output: 'This public demo has reached its limit of "
           + str(DAILY_CHAT_LIMIT) + " AI requests for today. Please try again tomorrow (the limit "
           "resets at midnight IST).' } }];", pos=[120, -200])
    for n in w.nodes:
        if n["name"] == T:
            n["position"] = [-500, 0]
        if n["name"] == "About this agent":
            n["position"] = [-560, -420]
    w.chain(T, L, U)
    w.link(U, A, 0)
    w.link(U, X, 1)
    w.chain(A, "Get config", "Log to llm_calls", "Reply")
    w.link(A, B, 1)
    w.link(B, "Get config")
    _ai(w, "Google Gemini Chat Model", A, "ai_languageModel", 0)
    _ai(w, "Groq Chat Model", A, "ai_languageModel", 1)
    _ai(w, "Groq Chat Model", B, "ai_languageModel", 0)
    for a in (A, B):
        _ai(w, "Simple Memory", a, "ai_memory")
        for t in tools:
            _ai(w, t, a, "ai_tool")
    return w
