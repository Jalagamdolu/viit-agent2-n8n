"""M4: Course resource curator. Search APIs find, AI ranks ids only, Code decides what is kept."""

from __future__ import annotations

import json
import uuid

from n8nlib import CFG, JS_TABLES, SHEETS, WF, append_url, batchget_url, llm_input_js
from wf_core import EMPTY_TABS
from wf_m1 import field

UA = "viit-agent2-nocode/0.1 (education demo)"
TYPES = ["reference", "article", "paper"]
RES_HEAD = EMPTY_TABS["resources"]
MAX_PER_TOPIC = 3
MIN_SCORE = 3

SCHEMA_RANK = {
    "type": "object", "required": ["rankings"],
    "properties": {"rankings": {"type": "array", "items": {
        "type": "object", "required": ["id", "topic_no", "score", "type", "reason"],
        "properties": {"id": {"type": "string"}, "topic_no": {"type": "integer"},
                       "score": {"type": "integer", "minimum": 1, "maximum": 5},
                       "type": {"type": "string", "enum": TYPES},
                       "reason": {"type": "string"}}}}}}


def _wid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "m4" + name))


def form_page(w: WF, name: str, title: str, html_expr: str, options: list[str]) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "formFields": {"values": [{"fieldType": "html", "elementName": "info", "html": html_expr},
                                  field("Decision", "dropdown", opts=options,
                                        requiredField=True)]},
        "options": {"formTitle": title, "buttonLabel": "Continue"}}, webhookId=_wid(name))


def form_end(w: WF, name: str, title: str, msg: str) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "operation": "completion", "completionTitle": title, "completionMessage": msg,
        "options": {}}, webhookId=_wid(name))


def search(w: WF, name: str, url: str, retry: bool = True, timeout: int = 15000) -> str:
    """Keyless GET with a generic User-Agent; errors stay in the main output (index-aligned)."""
    extra = {"retryOnFail": True, "maxTries": 2, "waitBetweenTries": 1500} if retry else {}
    return w.add(name, "n8n-nodes-base.httpRequest", 4.2, {
        "method": "GET", "url": url, "sendHeaders": True,
        "headerParameters": {"parameters": [{"name": "User-Agent", "value": UA}]},
        "options": {"timeout": timeout}}, onError="continueRegularOutput", **extra)


def build_m4() -> WF:
    w = WF("m4", "M4 Course Resource Curator")
    w.add("Faculty: find resources", "n8n-nodes-base.formTrigger", 2.3, {
        "formTitle": "VIIT Course Resource Curator (synthetic demo)",
        "formDescription": "Search free sources per topic, AI ranks, rules filter, HoD approves.",
        "formFields": {"values": [
            field("Faculty email", "email", requiredField=True),
            field("Course code", "dropdown", opts=["SYN-CS301"], requiredField=True),
            field("Unit", "dropdown", opts=["1", "2", "3", "4", "5", "All units"],
                  requiredField=True)]},
        "options": {}}, webhookId=_wid("trigger"))
    w.sub("Get config", "config")
    w.http("Load syllabus + resources", "GET", batchget_url(["syllabus", "resources", "approvals"]), "sheets")
    w.code("Topics", JS_TABLES + r"""
const f = $('Faculty: find resources').first().json;
const code = f['Course code'], unit = f['Unit'];
const T = tables($json);
const rows = T.syllabus.filter(r => r.course_code === code && (unit === 'All units' || String(r.unit_no) === unit));
if (!rows.length) throw new Error('No syllabus topics for ' + code + ' unit ' + unit);
return rows.map((r, i) => ({ json: { topic_no: i + 1, unit_no: Number(r.unit_no), topic: r.topic,
  q: encodeURIComponent(r.topic) } }));""")
    search(w, "Wikipedia search",
           "=https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
           "&srlimit=3&srsearch={{ $json.q }}")
    search(w, "OpenAlex search",
           "=https://api.openalex.org/works?per-page=3&filter=is_oa:true"
           "&select=id,title,doi,primary_location,publication_year,open_access"
           "&search={{ $('Topics').all()[$itemIndex].json.q }}",
           retry=False, timeout=8000)  # tiny keyless daily budget: fail fast, keep Wikipedia
    w.code("Collect candidates", JS_TABLES + r"""
// Rules: https only, title present, dedupe (also against saved resources), ids R<k>.
const f = $('Faculty: find resources').first().json;
const T = tables($('Load syllabus + resources').first().json);
const seen = new Set(T.resources.filter(r => r.course_code === f['Course code']).map(r => r.url));
const topics = $('Topics').all().map(i => i.json);
const wiki = $('Wikipedia search').all().map(i => i.json);
const oa = $('OpenAlex search').all().map(i => i.json);
const strip = s => String(s || '').replace(/<[^>]+>/g, '').replace(/&quot;/g, '"').replace(/&amp;/g, '&').slice(0, 200);
const cands = [], apiErrors = []; let oaFailed = 0;
let k = 0;
const add = (t, c) => {
  if (!c.title || !/^https:\/\//.test(c.url || '') || seen.has(c.url)) return;
  seen.add(c.url); k++;
  cands.push({ id: 'R' + k, topic_no: t.topic_no, unit_no: t.unit_no, topic: t.topic, ...c });
};
topics.forEach((t, i) => {
  const wr = wiki[i] || {}, or = oa[i] || {};
  if (wr.error || !wr.query) apiErrors.push('Wikipedia failed for "' + t.topic + '"');
  for (const s of ((wr.query || {}).search || []))
    add(t, { source: 'Wikipedia', title: s.title, snippet: strip(s.snippet),
             url: 'https://en.wikipedia.org/wiki/' + encodeURIComponent(String(s.title).replace(/ /g, '_')) });
  if (or.error || !or.results) oaFailed++;
  for (const r of (or.results || [])) {
    const url = ((r.open_access || {}).oa_url) || ((r.primary_location || {}).landing_page_url) || r.doi;
    add(t, { source: 'OpenAlex', title: r.title, url, snippet: 'Open-access work, ' + (r.publication_year || 'n.d.') });
  }
});
if (oaFailed) apiErrors.push(`OpenAlex skipped for ${oaFailed}/${topics.length} topics (keyless daily limit or error); Wikipedia results kept`);
if (!cands.length) throw new Error('No search results at all (Wikipedia and OpenAlex both failed)');
return [{ json: { topics, cands, apiErrors } }];""")
    w.code("Rank call", llm_input_js(
        "resource_rank", 1,
        "return $json.topics.map(t => 'Topic ' + t.topic_no + ': ' + t.topic + '\\n' + "
        "$json.cands.filter(c => c.topic_no === t.topic_no).map(c => '  ' + c.id + ' | ' + c.source + "
        "' | ' + c.title + ' | ' + c.snippet).join('\\n')).join('\\n\\n');",
        SCHEMA_RANK, workflow="M4", ctx_js="{ topics: $json.topics, cands: $json.cands, apiErrors: $json.apiErrors }"))
    w.sub("LLM: rank resources", "llm")
    w.code("Check + pick", f"""
// Code decides: valid ids only, topic must match, score 1-5, keep score>={MIN_SCORE}, max {MAX_PER_TOPIC}/topic.
const TYPES = {json.dumps(TYPES)};
const ctx = $json.ctx; const issues = [...ctx.apiErrors];
const byId = Object.fromEntries(ctx.cands.map(c => [c.id, c]));
const ranks = ($json.ok && $json.data) ? $json.data.rankings : [];
if (!$json.ok) issues.push('AI ranking failed (' + $json.error + ')');
const ok = [];
for (const r of ranks) {{
  const c = byId[r.id];
  if (!c) {{ issues.push('Unknown id from AI: ' + r.id); continue; }}
  if (Number(r.topic_no) !== c.topic_no) {{ issues.push(r.id + ': topic mismatch, ignored'); continue; }}
  if (!Number.isInteger(r.score) || r.score < 1 || r.score > 5) {{ issues.push(r.id + ': bad score'); continue; }}
  ok.push({{ ...c, score: r.score, type: TYPES.includes(r.type) ? r.type : 'reference', reason: String(r.reason || '').slice(0, 160) }});
}}
const picks = [];
for (const t of ctx.topics) {{
  const p = ok.filter(x => x.topic_no === t.topic_no && x.score >= {MIN_SCORE}).sort((a, b) => b.score - a.score).slice(0, {MAX_PER_TOPIC});
  if (!p.length) issues.push('No resource kept for "' + t.topic + '"');
  picks.push(...p);
}}
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));
const rows = picks.map(p => `<tr><td>${{p.unit_no}}</td><td>${{esc(p.topic)}}</td><td><a target="_blank" href="${{esc(p.url)}}">${{esc(p.title)}}</a></td><td>${{p.source}}</td><td>${{p.type}}</td><td>${{p.score}}</td><td>${{esc(p.reason)}}</td></tr>`).join('');
const html = `<p>${{picks.length}} resources kept from ${{ctx.cands.length}} candidates (score &ge; {MIN_SCORE}, max {MAX_PER_TOPIC} per topic).</p>
<table border="1" cellpadding="4" style="border-collapse:collapse;font-size:12px"><tr><th>Unit</th><th>Topic</th><th>Resource</th><th>Source</th><th>Type</th><th>Score</th><th>Why</th></tr>${{rows}}</table>
${{issues.length ? '<p style="color:#b00"><b>Notes:</b><br>' + issues.map(esc).join('<br>') + '</p>' : ''}}`;
const counts = ctx.topics.map(t => t.topic + ': ' + picks.filter(p => p.topic_no === t.topic_no).length);
return [{{ json: {{ picks, issues, html, counts }} }}];""")
    form_page(w, "Review resources", "Review the resource list", "={{ $json.html }}",
              ["Submit to HoD", "Cancel"])
    w.if_true("Submit?", "={{ $json.Decision === 'Submit to HoD' && "
                         "$('Check + pick').first().json.picks.length > 0 }}")
    form_end(w, "Not submitted", "Not submitted",
             "Nothing was saved. (Submit needs at least one resource.)")
    form_end(w, "Submitted", "Submitted to HoD",
             "The list was sent to the HoD. It is saved only after approval.")
    w.add("HoD approval (Gmail)", "n8n-nodes-base.gmail", 2.1, {
        "operation": "sendAndWait",
        "sendTo": f"={{{{ {CFG}.hod_email }}}}",
        "subject": "={{ 'Approval needed: resources for ' + "
                   "$('Faculty: find resources').first().json['Course code'] }}",
        "message": ("={{ 'Faculty: ' + $('Faculty: find resources').first().json['Faculty email'] + "
                    "'\\nCourse: ' + $('Faculty: find resources').first().json['Course code'] + "
                    "', unit ' + $('Faculty: find resources').first().json['Unit'] + "
                    "'\\nResources kept per topic:\\n' + $('Check + pick').first().json.counts.join('\\n') }}"),
        "approvalOptions": {"values": {"approvalType": "double", "approveLabel": "Approve",
                                       "disapproveLabel": "Reject"}},
        "options": {"appendAttribution": False}}, creds=["gmail"], webhookId=_wid("gmail"))
    w.if_true("Approved?", "={{ $json.data.approved }}")
    w.code("Resource rows", f"""
const f = $('Faculty: find resources').first().json; const now = new Date().toISOString();
const rows = $('Check + pick').first().json.picks.map(p =>
  [f['Course code'], p.unit_no, p.topic, p.title, p.url, p.source, p.type, p.score, p.reason, now]);
return [{{ json: {{ rows, head: {json.dumps(RES_HEAD)}, course: f['Course code'] }} }}];""")
    w.http("Save to resources tab", "POST", append_url("resources"), "sheets",
           json_body="={{ JSON.stringify({ values: $('Resource rows').first().json.rows }) }}")
    w.http("Create course sheet", "POST",
           "=https://www.googleapis.com/drive/v3/files?fields=id,webViewLink", "drive",
           json_body=(f"={{{{ JSON.stringify({{ name: $('Resource rows').first().json.course + "
                      f"' Resources (APPROVED)', parents: [{CFG}.folder_released], "
                      "mimeType: 'application/vnd.google-apps.spreadsheet' }) }}"))
    w.http("Fill course sheet", "PUT",
           f"={SHEETS}{{{{ $json.id }}}}/values/A1?valueInputOption=RAW", "sheets",
           json_body=("={{ JSON.stringify({ values: [$('Resource rows').first().json.head, "
                      "...$('Resource rows').first().json.rows] }) }}"))

    def approval(name: str, decision: str) -> str:
        return w.http(name, "POST", append_url("approvals"), "sheets", json_body=(
            "={{ JSON.stringify({ values: [[ new Date().toISOString(), 'resources', "
            "$('Faculty: find resources').first().json['Course code'] + ' unit ' + "
            "$('Faculty: find resources').first().json['Unit'], "
            f"$('Faculty: find resources').first().json['Faculty email'], {CFG}.hod_email, "
            f"'{decision}', $('Create course sheet').isExecuted ? "
            "$('Create course sheet').first().json.webViewLink : '__NOTE__' ]] }) }}"))

    approval("Log approval", "APPROVED")
    approval("Log rejection", "REJECTED")

    w.chain("Faculty: find resources", "Get config", "Load syllabus + resources", "Topics",
            "Wikipedia search", "OpenAlex search", "Collect candidates", "Rank call",
            "LLM: rank resources", "Check + pick", "Review resources", "Submit?")
    w.link("Submit?", "Submitted", 0)
    w.link("Submit?", "HoD approval (Gmail)", 0)
    w.link("Submit?", "Not submitted", 1)
    w.chain("HoD approval (Gmail)", "Approved?")
    w.link("Approved?", "Resource rows", 0)
    w.chain("Resource rows", "Save to resources tab", "Create course sheet", "Fill course sheet",
            "Log approval")
    w.link("Approved?", "Log rejection", 1)
    return w


if __name__ == "__main__":
    print("wrote", build_m4().dump().name)
