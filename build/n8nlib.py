"""Tiny helpers to build n8n workflow JSON from Python (keeps connections readable)."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Public address of n8n used in form links (committed JSON: localhost; the deploy build sets PUBLIC_BASE_URL).
BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://localhost:5678").rstrip("/")
CREDS_FILE = ROOT / "build" / "creds.local.json"

# Credential name -> n8n type. IDs are filled from creds.local.json after the user creates them.
CRED_TYPES = {
    "sheets": ("googleSheetsOAuth2Api", "VIIT Sheets"),
    "drive": ("googleDriveOAuth2Api", "VIIT Drive"),
    "docs": ("googleDocsOAuth2Api", "VIIT Docs"),
    "gmail": ("gmailOAuth2", "VIIT Gmail"),
    "forms": ("googleOAuth2Api", "VIIT Google Forms"),
    "gemini": ("googlePalmApi", "VIIT Gemini"),
    "groq": ("groqApi", "VIIT Groq"),
}

WF_IDS = {
    "setup": "viit00setup00000",
    "config": "viit01config0000",
    "llm": "viit02llmcall000",
    "llm_exam": "viit02bllmexam00",
    "doc_comment": "viit03doccomment",
    "backfill": "viit94backfill00",
    "m1": "viitM1lessonplan",
    "m2": "viitM2qpaper0000",
    "m3": "viitM3lecture000",
    "m4": "viitM4resources0",
}


def _cred_ids() -> dict[str, str]:
    if CREDS_FILE.exists():
        return json.loads(CREDS_FILE.read_text(encoding="utf-8"))
    return {}


def prompt(task: str, version: int = 1) -> str:
    return (ROOT / "prompts" / task / f"v{version}.md").read_text(encoding="utf-8")


class WF:
    def __init__(self, key: str, name: str, settings: dict | None = None) -> None:
        self.key, self.name = key, name
        self.nodes: list[dict] = []
        self.conns: dict[str, dict] = {}
        self.settings = {"executionOrder": "v1", **(settings or {})}
        self._x = 0

    # ---- nodes ---------------------------------------------------------------------
    def add(self, name: str, type_: str, version: float, params: dict, *, pos=None,
            creds: list[str] | None = None, **extra) -> str:
        if pos is None:
            pos = [self._x, 0]
            self._x += 240
        node = {"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, self.key + name)),
                "name": name, "type": type_, "typeVersion": version, "position": pos}
        if creds:
            ids = _cred_ids()
            node["credentials"] = {}
            for c in creds:
                ctype, cname = CRED_TYPES[c]
                node["credentials"][ctype] = {"id": ids.get(cname, "SET_ME"), "name": cname}
        node.update(extra)
        self.nodes.append(node)
        return name

    def code(self, name: str, js: str, **kw) -> str:
        return self.add(name, "n8n-nodes-base.code", 2, {"jsCode": js.strip()}, **kw)

    def http(self, name: str, method: str, url: str, cred: str | None = None, *,
             json_body: str | None = None, raw_body: str | None = None, raw_type: str = "",
             file_response: bool = False, on_error: str | None = None, retry: bool = True,
             **kw) -> str:
        p: dict = {"method": method, "url": url, "options": {}}
        creds = None
        if cred:
            ctype, _ = CRED_TYPES[cred]
            p["authentication"] = "predefinedCredentialType"
            p["nodeCredentialType"] = ctype
            creds = [cred]
        if json_body is not None:
            p.update(sendBody=True, specifyBody="json", jsonBody=json_body)
        if raw_body is not None:
            p.update(sendBody=True, contentType="raw", rawContentType=raw_type, body=raw_body)
        if file_response:
            p["options"] = {"response": {"response": {"responseFormat": "file"}}}
        extra = {}
        if retry:
            extra.update(retryOnFail=True, maxTries=3, waitBetweenTries=2000)
        if on_error:
            extra["onError"] = on_error
        return self.add(name, "n8n-nodes-base.httpRequest", 4.2, p, creds=creds, **extra, **kw)

    def if_true(self, name: str, expr: str, **kw) -> str:
        params = {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose",
                            "version": 2},
                "conditions": [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, self.key + name + "c")),
                                "leftValue": expr, "rightValue": "",
                                "operator": {"type": "boolean", "operation": "true",
                                             "singleValue": True}}],
                "combinator": "and"},
            "looseTypeValidation": True, "options": {}}
        return self.add(name, "n8n-nodes-base.if", 2.2, params, **kw)

    def sub(self, name: str, target: str, **kw) -> str:
        return self.add(name, "n8n-nodes-base.executeWorkflow", 1.2, {
            "workflowId": {"__rl": True, "value": WF_IDS[target], "mode": "id"},
            "options": {"waitForSubWorkflow": True}}, **kw)

    def nudge(self, name: str, dy: int) -> None:
        """Move a node up/down. v1 execution order runs sibling branches top to bottom."""
        for n in self.nodes:
            if n["name"] == name:
                n["position"] = [n["position"][0], n["position"][1] + dy]

    # ---- edges ---------------------------------------------------------------------
    def link(self, a: str, b: str, out: int = 0) -> None:
        outs = self.conns.setdefault(a, {"main": []})["main"]
        while len(outs) <= out:
            outs.append([])
        outs[out].append({"node": b, "type": "main", "index": 0})

    def chain(self, *names: str) -> None:
        for a, b in zip(names, names[1:]):
            self.link(a, b)

    def dump(self) -> Path:
        wf = {"id": WF_IDS[self.key], "name": self.name, "nodes": self.nodes,
              "connections": self.conns, "settings": self.settings, "active": False,
              "pinData": {}, "tags": []}
        out = ROOT / "workflows" / f"{self.key}.json"
        out.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
        return out


HOD_FORM_WEBHOOK = str(uuid.uuid5(uuid.NAMESPACE_URL, "viit-hod-decision-form"))
HOD_FORM_URL = f"{BASE_URL}/form/{HOD_FORM_WEBHOOK}"


def build_hod_form() -> "WF":
    """05 HoD decision form (shared by all modules). Page 1: decision. Approve -> done.
    Request changes / Reject -> page 2 with a required comment, re-shown with an error until it
    has >= 5 characters. Then POSTs {Decision, Comment} to the approval run's resume URL."""
    WF_IDS["hod_form"] = "viit05hodform000"
    w = WF("hod_form", "05 HoD decision form (shared)")
    wid = lambda n: str(uuid.uuid5(uuid.NAMESPACE_URL, "hodform" + n))  # noqa: E731
    css = ("#field-0{font-size:22px;font-weight:700;line-height:1.35;color:#111;border:2px solid #222;"
           "background:#fff8d6;pointer-events:none;height:auto;min-height:64px;white-space:normal}")
    w.add("HoD decision", "n8n-nodes-base.formTrigger", 2.5, {
        "formTitle": "HoD decision",
        "formDescription": "Check WHAT you are deciding on (yellow box). Approve releases it. "
                           "Request changes or Reject asks for a comment next.",
        "formFields": {"values": [
            {"fieldLabel": "You are deciding on", "fieldName": "item", "fieldType": "textarea",
             "requiredField": True},
            {"fieldType": "hiddenField", "fieldName": "resume"},
            {"fieldLabel": "Decision", "fieldName": "Decision", "fieldType": "dropdown",
             "requiredField": True,
             "fieldOptions": {"values": [{"option": o} for o in
                                         ("Approve", "Request changes", "Reject")]}}]},
        "options": {"customCss": css}}, webhookId=HOD_FORM_WEBHOOK)
    w.code("Request", """
const t = $input.first().json;
return [{ json: { item: String(t.item ?? t['You are deciding on'] ?? '').trim(), resume: t.resume,
                  Decision: t.Decision } }];""")
    w.if_true("Approve?", "={{ $json.Decision === 'Approve' }}")

    def page(name: str, html: str) -> None:
        w.add(name, "n8n-nodes-base.form", 2.3, {
            "formFields": {"values": [
                {"fieldType": "html", "elementName": "info", "html": html},
                {"fieldLabel": "Comment", "fieldType": "textarea", "requiredField": True,
                 "placeholder": "At least 5 characters"}]},
            "options": {"formTitle": "HoD comment (required)", "buttonLabel": "Submit decision"}},
            webhookId=wid(name))
    head = ("={{ '<h2 style=\"margin:0 0 8px\">' + $('Request').first().json.item + '</h2>"
            "<p>Decision: <b>' + $('Request').first().json.Decision + '</b></p>")
    page("Comment", head + "<p>Please explain what must change.</p>' }}")
    page("Comment again", head + "<p style=\"color:#b00\"><b>Comment refused:</b> it must have "
         "at least 5 characters.</p>' }}")
    w.code("Check comment", r"""
const c = String($json.Comment || '').trim();
return [{ json: { ok: c.length >= 5, Comment: c } }];""")
    w.if_true("Comment ok?", "={{ $json.ok }}")
    w.code("Decision payload", """
const t = $('Request').first().json;
return [{ json: { url: t.resume, body: { item: t.item, Decision: t.Decision, Comment: String($json.Comment || '').trim() } } }];""")
    w.http("Resume approval run", "POST", "={{ $json.url }}",
           json_body="={{ JSON.stringify($json.body) }}", retry=False)
    w.add("Recorded", "n8n-nodes-base.form", 2.3, {
        "operation": "completion", "completionTitle": "Decision recorded",
        "completionMessage": "={{ $('Request').first().json.Decision + ' recorded for: ' + "
                             "$('Request').first().json.item + '. You can close this page.' }}",
        "options": {}}, webhookId=wid("Recorded"))
    w.chain("HoD decision", "Request", "Approve?")
    w.link("Approve?", "Decision payload", 0)
    w.link("Approve?", "Comment", 1)
    w.chain("Comment", "Check comment", "Comment ok?")
    w.link("Comment ok?", "Decision payload", 0)
    w.link("Comment ok?", "Comment again", 1)
    w.link("Comment again", "Check comment")
    w.chain("Decision payload", "Resume approval run", "Recorded")
    return w


def _decision_form(s: WF, gmail: str) -> None:
    """HoD answers with Approve / Request changes / Reject + a comment (not just two buttons).
    Non-approve decisions are logged as CHANGES_REQUESTED or REJECTED with the comment."""
    # The mail links to the shared HoD decision form (05), which is a Form Trigger and can
    # therefore show a second page: Approve = one step; Request changes / Reject = required
    # comment (>= 5 chars, checked server-side). The form resumes this run's Wait node.
    g = next(n for n in s.nodes if n["name"] == gmail)
    p = g["parameters"]
    inner = lambda e: e[3:-2].strip() if e.startswith("={{") else json.dumps(e)  # noqa: E731
    msg = inner(p["message"])
    lbl = "$('Approval label').first().json.label"
    link = (f"'{HOD_FORM_URL}?item=' + encodeURIComponent({lbl}) + "
            "'&resume=' + encodeURIComponent($execution.resumeUrl)")
    g.update(name="Mail HoD", parameters={
        "sendTo": p["sendTo"], "subject": f"={{{{ 'Approval needed: ' + {lbl} }}}}",
        "emailType": "html",
        "message": (f"={{{{ '<h2>' + {lbl} + '</h2>' + String({msg}).replace(/\\n/g, '<br>') + "
                    f"'<p><a style=\"font-size:16px;font-weight:bold\" href=\"' + {link} + '\">Respond for: ' + {lbl} + "
                    "'</a></p><p style=\"color:#666\">This link is for the HoD only.</p>' }}"),
        "options": {"appendAttribution": False}})
    g.pop("webhookId", None)
    s.add("Wait for HoD", "n8n-nodes-base.wait", 1.1,
          {"resume": "webhook", "httpMethod": "POST", "options": {}},
          webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, s.key + "waithod")))
    s.code(gmail, r"""
// Server-side re-check of what the HoD form sent (the resume URL could be called directly).
const b = $json.body || {};
const Decision = String(b.Decision || ''), Comment = String(b.Comment || '').trim();
const sameItem = String(b.item || '').trim() === $('Approval label').first().json.label;
const valid = sameItem && (Decision === 'Approve' || (['Request changes', 'Reject'].includes(Decision) && Comment.length >= 5));
return [{ json: { valid, data: { Decision, Comment, approved: Decision === 'Approve' } } }];""")
    s.if_true("Valid decision?", "={{ $json.valid }}")
    # rewire: ... -> Mail HoD -> Wait -> decision -> Valid? -> (old next) ; invalid -> mail again
    nxt = s.conns.pop(gmail)
    for c in s.conns.values():
        for outs in c["main"]:
            for e in outs:
                if e["node"] == gmail:
                    e["node"] = "Mail HoD"
    s.chain("Mail HoD", "Wait for HoD", gmail, "Valid decision?")
    s.conns["Valid decision?"] = {"main": [nxt["main"][0], [{"node": "Mail HoD", "type": "main",
                                                             "index": 0}]]}
    d = f"$('{gmail}').first().json.data"
    status = f"({d}.Decision === 'Request changes' ? 'CHANGES_REQUESTED' : 'REJECTED')"
    comment = f"String({d}.Comment || '').slice(0, 500)"
    for n in s.nodes:
        if n["name"] == "Approved?":
            c = n["parameters"]["conditions"]["conditions"][0]
            c["leftValue"] = f"={{{{ {d}.Decision === 'Approve' }}}}"
            continue
        p = json.dumps(n["parameters"])
        if "'REJECTED'" in p:
            p = (p.replace("'REJECTED', '' ]]", f"{status}, {comment} ]]")
                  .replace("'__NOTE__'", comment)
                  .replace("'HoD rejected'", comment).replace("'REJECTED'", status))
            n["parameters"] = json.loads(p)


def _doc_comment_hook(s: WF, gmail: str) -> None:
    """On 'Request changes', after the audit rows are written, append a visible
    'Changes Requested by HoD' section to the draft Doc (sub-workflow 03). The Doc stays put."""
    doc = next((f"$('{x}').first().json.id" for x in ("Create Google Doc", "Save to RESTRICTED folder")
                if any(n["name"] == x for n in s.nodes)), None)
    if not doc or "Approved?" not in s.conns:
        return
    tail = s.conns["Approved?"]["main"][1][0]["node"]
    while (s.conns.get(tail) or {"main": [[]]})["main"][:1] and s.conns.get(tail, {"main": [[]]})["main"][0]:
        tail = s.conns[tail]["main"][0][0]["node"]
    d = f"$('{gmail}').first().json.data"
    s.if_true("Changes requested?", f"={{{{ {d}.Decision === 'Request changes' }}}}")
    s.code("HoD comment payload", f"""
const d = {d};
return [{{ json: {{ doc_id: {doc}, decision: 'CHANGES_REQUESTED', comment: String(d.Comment || ''),
  ts: new Date().toISOString(), reviewer: 'HoD (' + $('Get config').first().json.cfg.hod_email + ')' }} }}];""")
    s.sub("Add HoD comment to Doc", "doc_comment")
    s.chain(tail, "Changes requested?")
    s.link("Changes requested?", "HoD comment payload", 0)
    s.chain("HoD comment payload", "Add HoD comment to Doc")


def split_approval(w: WF, gmail: str = "HoD approval (Gmail)", done: str | None = "Submitted",
                   settings: dict | None = None, label_js: str = "'item'") -> WF:
    """A Form completion page parks the execution, so a Gmail wait behind it never starts.
    Move the Gmail approval and everything after it into its own sub-workflow, started
    without waiting. Only the fields those nodes reference are passed (ids/counts, never text
    they don't use). Same-named stub Code nodes keep every $('X') expression working."""
    import re
    key = w.key + "_appr"
    WF_IDS[key] = (w.key + "approval0000000")[:16]
    parents = [a for a, c in w.conns.items() for outs in c["main"] for e in outs if e["node"] == gmail]
    moved, todo = set(), [gmail]
    while todo:
        n = todo.pop()
        if n in moved:
            continue
        moved.add(n)
        todo += [e["node"] for outs in w.conns.get(n, {"main": []})["main"] for e in outs]
    mnodes = [n for n in w.nodes if n["name"] in moved]
    refs: dict[str, set[str] | None] = {}
    for n in mnodes:
        for m in re.finditer(r"\$\('([^']+)'\)\.(?:first\(\)|item|last\(\))\.json((?:\.\w+)?)",
                             json.dumps(n["parameters"])):
            if m[1] in moved:
                continue
            f = m[2][1:] if m[2] else None
            cur = refs.setdefault(m[1], set())
            if f is None or cur is None:
                refs[m[1]] = None
            else:
                cur.add(f)
    # ---- sub-workflow
    s = WF(key, f"{w.name}: HoD approval (sub-workflow)", settings=settings)
    s.add("From module", "n8n-nodes-base.executeWorkflowTrigger", 1.1,
          {"inputSource": "passthrough"})
    refs = {"Approval label": {"label"}, **refs}
    prev = "From module"
    for x in refs:
        s.code(x, f"return [{{ json: $('From module').first().json.p[{json.dumps(x)}] }}];")
        s.link(prev, x)
        prev = x
    s.link(prev, gmail)
    for n in mnodes:
        n = dict(n)
        n["position"] = [s._x + n["position"][0] - min(m["position"][0] for m in mnodes),
                         n["position"][1]]
        s.nodes.append(n)
    s.conns.update({a: c for a, c in w.conns.items() if a in moved})
    _decision_form(s, gmail)
    _doc_comment_hook(s, gmail)
    # ---- main workflow: payload -> async sub -> completion page
    w.nodes = [n for n in w.nodes if n["name"] not in moved]
    for a in list(w.conns):
        if a in moved:
            del w.conns[a]
        else:
            for outs in w.conns[a]["main"]:
                outs[:] = [e for e in outs if e["node"] not in moved and e["node"] != done]
    picks = ", ".join(
        f"{json.dumps(x)}: " + (f"$('{x}').first().json" if fs is None else
                                "(o => ({" + ", ".join(f"{f}: o.{f}" for f in sorted(fs)) + "}))"
                                f"($('{x}').first().json)")
        for x, fs in refs.items() if x != "Approval label")
    picks = f'"Approval label": {{ label: String({label_js}) }}, ' + picks
    w.code("HoD payload", f"return [{{ json: {{ p: {{ {picks} }} }} }}];")
    w.add("Send to HoD (async)", "n8n-nodes-base.executeWorkflow", 1.2, {
        "workflowId": {"__rl": True, "value": WF_IDS[key], "mode": "id"},
        "options": {"waitForSubWorkflow": False}})
    for p in parents:
        w.link(p, "HoD payload")
    w.chain("HoD payload", "Send to HoD (async)")
    if done:
        w.link("Send to HoD (async)", done)
    return s


# ---- shared expressions / snippets ----------------------------------------------------------
DB = "$('Get config').first().json.db_id"
CFG = "$('Get config').first().json.cfg"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"


def append_url(tab: str, db: str = DB) -> str:
    return (f"={SHEETS}{{{{ {db} }}}}/values/{tab}!A1:append"
            "?valueInputOption=RAW&insertDataOption=INSERT_ROWS")


def batchget_url(tabs: list[str], db: str = DB) -> str:
    q = "&".join(f"ranges={t}" for t in tabs)
    return f"={SHEETS}{{{{ {db} }}}}/values:batchGet?{q}"


# JS: turn a values:batchGet response into {tab: [ {header: value} ]}
JS_TABLES = r"""
function tables(resp) {
  const out = {};
  for (const vr of (resp.valueRanges || [])) {
    const tab = vr.range.split('!')[0].replace(/'/g, '');
    const [head, ...rows] = vr.values || [[]];
    out[tab] = rows.map(r => Object.fromEntries((head || []).map((h, i) => [h, r[i] ?? ''])));
  }
  return out;
}
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
"""


def llm_input_js(prompt_name: str, version: int, user_js: str, schema: dict, ctx_js: str = "{}",
                 sensitive: bool = False, workflow: str = "", pdf_js: str = "null") -> str:
    """JS body for a Code node that prepares one call to the LLM sub-workflow."""
    return (JS_TABLES + f"""
const SYSTEM = {json.dumps(prompt(prompt_name, version))};
const SCHEMA = {json.dumps(schema)};
const user = (() => {{ {user_js} }})();
return [{{ json: {{
  db_id: {DB}, workflow: {json.dumps(workflow)}, prompt_name: {json.dumps(prompt_name)},
  prompt_version: {version}, system: SYSTEM, user, schema: SCHEMA, sensitive: {str(sensitive).lower()},
  pdf_b64: {pdf_js}, ctx: {ctx_js}, cfg: {CFG}
}} }}];
""")
