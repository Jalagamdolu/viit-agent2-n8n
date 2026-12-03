"""M3: Lecture material & quiz. Retrieval over unit notes; AI drafts; Code checks every MCQ."""

from __future__ import annotations

import uuid

from n8nlib import CFG, DB, JS_TABLES, WF, append_url, batchget_url, llm_input_js

DRIVE = "https://www.googleapis.com/drive/v3/files"
FORMS = "https://forms.googleapis.com/v1/forms"
N_MCQ = 10
MIN_VALID = 5

_MCQ = {"type": "object",
        "required": ["slot", "question", "options", "answer", "source_chunk_id", "evidence"],
        "properties": {"slot": {"type": "integer"}, "question": {"type": "string"},
                       "options": {"type": "array", "items": {"type": "string"},
                                   "minItems": 4, "maxItems": 4},
                       "answer": {"type": "string"}, "source_chunk_id": {"type": "string"},
                       "evidence": {"type": "string"}}}
_NOTES = {"type": "array", "items": {"type": "object",
          "required": ["heading", "body", "cited_chunks"],
          "properties": {"heading": {"type": "string"}, "body": {"type": "string"},
                         "cited_chunks": {"type": "array", "items": {"type": "string"}}}}}
_SLIDES = {"type": "array", "items": {"type": "object", "required": ["title", "bullets"],
           "properties": {"title": {"type": "string"},
                          "bullets": {"type": "array", "items": {"type": "string"}}}}}
SCHEMA_FULL = {"type": "object", "required": ["notes", "slides", "mcqs"],
               "properties": {"notes": _NOTES, "slides": _SLIDES,
                              "mcqs": {"type": "array", "items": _MCQ}}}
SCHEMA_REPAIR = {"type": "object", "required": ["mcqs"],
                 "properties": {"notes": _NOTES, "slides": _SLIDES,
                                "mcqs": {"type": "array", "items": _MCQ}}}


def _wid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "m3" + name))


def field(label: str, ftype: str, opts: list[str] | None = None, **kw) -> dict:
    f = {"fieldLabel": label, "fieldType": ftype, **kw}
    if opts:
        f["fieldOptions"] = {"values": [{"option": o} for o in opts]}
    return f


def form_page(w: WF, name: str, title: str, html_expr: str, options: list[str]) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "formFields": {"values": [{"fieldType": "html", "elementName": "info",
                                   "html": html_expr},
                                  field("Decision", "dropdown", options, requiredField=True)]},
        "options": {"formTitle": title, "buttonLabel": "Continue"}}, webhookId=_wid(name))


def form_end(w: WF, name: str, title: str, msg_expr: str) -> str:
    return w.add(name, "n8n-nodes-base.form", 2.3, {
        "operation": "completion", "completionTitle": title, "completionMessage": msg_expr,
        "options": {}}, webhookId=_wid(name))


# Shared JS for the MCQ / notes checks (code decides).
JS_CHECK = r"""
const N_MCQ = __N_MCQ__;
const norm = s => String(s ?? '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
function checkMcq(q, chunks) {
  const p = [];
  if (!q) return ['missing'];
  if (!String(q.question || '').trim()) p.push('question is empty');
  const opts = Array.isArray(q.options) ? q.options : [];
  if (opts.length !== 4) p.push('needs exactly 4 options');
  const n = opts.map(norm);
  if (new Set(n).size !== n.length || n.some(x => !x)) p.push('options must be 4 different, non-empty texts');
  const ai = opts.indexOf(q.answer);
  if (ai < 0) p.push('answer must be copied exactly from one of the options');
  else {
    const a = norm(q.answer);
    n.forEach((o, i) => {
      if (i === ai || !o) return;
      if (o === a || (a.length >= 3 && o.includes(a)) || (o.length >= 3 && a.includes(o)))
        p.push(`option "${opts[i]}" means the same as or contains the answer`);
    });
  }
  if (n.some(o => /^(all|none|both) of the above$/.test(o))) p.push('no "all/none of the above" options');
  const ch = chunks.find(c => c.id === q.source_chunk_id);
  if (!ch) p.push('source_chunk_id must be one of: ' + chunks.map(c => c.id).join(', '));
  else {
    const ev = norm(q.evidence);
    if (ev.split(' ').length < 3) p.push('evidence must be a quote of at least 3 words');
    else if (!norm(ch.text).includes(ev)) p.push(`evidence is not an exact quote from ${ch.id}`);
  }
  return p;
}
function checkNotes(notes, slides, chunks) {
  const p = [], ids = new Set(chunks.map(c => c.id));
  if (!Array.isArray(notes) || !notes.length) p.push('notes are empty');
  else if (!notes.some(s => (s.cited_chunks || []).some(id => ids.has(id)))) p.push('notes must cite at least one retrieved chunk id');
  else for (const s of notes) for (const id of (s.cited_chunks || [])) if (!ids.has(id)) p.push(`notes section "${s.heading}" cites unknown chunk ${id}`);
  if (!Array.isArray(slides) || slides.length < 8 || slides.length > 12) p.push('slide outline needs 8-12 slides');
  return p;
}
""".replace("__N_MCQ__", str(N_MCQ))


def build_m3() -> WF:
    w = WF("m3", "M3 Lecture Material & Quiz")
    w.add("Faculty: start lecture material", "n8n-nodes-base.formTrigger", 2.3, {
        "formTitle": "VIIT Lecture Material & Quiz (synthetic demo)",
        "formDescription": "Notes, slide outline and a 10-question quiz grounded in the unit's "
                           "source notes. You review, HoD approves, then the quiz goes to Google "
                           "Forms. Synthetic data only.",
        "formFields": {"values": [
            field("Faculty email", "email", requiredField=True),
            field("Course code", "dropdown", ["SYN-CS301"], requiredField=True),
            field("Unit", "dropdown", [str(i) for i in range(1, 6)], requiredField=True),
            field("Topic focus (optional)", "text")]},
        "options": {}}, webhookId=_wid("trigger"))
    w.code("Read input", r"""
const j = $input.first().json;
return [{ json: { faculty_email: String(j['Faculty email']).trim().toLowerCase(),
  course_code: j['Course code'], unit_no: Number(j['Unit']),
  topic: String(j['Topic focus (optional)'] || '').trim() } }];""")
    w.sub("Get config", "config")
    w.http("Load syllabus", "GET", batchget_url(["syllabus", "quizzes"]), "sheets")
    w.code("Pick unit", JS_TABLES + r"""
const I = $('Read input').first().json; const T = tables($json);
const rows = T.syllabus.filter(r => r.course_code === I.course_code && Number(r.unit_no) === I.unit_no);
if (!rows.length) throw new Error('Unit ' + I.unit_no + ' not in syllabus of ' + I.course_code);
const prefix = `${I.course_code}-U${I.unit_no}-Q`;
const n = new Set(T.quizzes.filter(r => String(r.quiz_id).startsWith(prefix)).map(r => r.quiz_id)).size + 1;
return [{ json: { ...I, unit_title: rows[0].unit_title, co: rows[0].co,
  topics: rows.map(r => r.topic), quiz_id: `${prefix}-v${n}` } }];""")
    w.add("Read unit notes", "n8n-nodes-base.readWriteFile", 1, {
        "operation": "read",
        "fileSelector": "=/files/data/sources/unit{{ $json.unit_no }}.md", "options": {}})
    w.add("Extract text", "n8n-nodes-base.extractFromFile", 1.1, {
        "operation": "text", "binaryPropertyName": "data", "destinationKey": "data",
        "options": {}})
    w.code("Retrieve chunks", r"""
// Retrieval (code): split by '## ' sections, score by keyword overlap with the topic, keep top 6.
const U = $('Pick unit').first().json;
const text = String($json.data || '');
const STOP = new Set('a an the of and or to in on for with by is are be as at from that this it its using use'.split(' '));
const toks = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, ' ').split(' ').filter(t => t.length > 1 && !STOP.has(t));
const parts = text.split(/\n(?=## )/).filter(p => p.startsWith('## '));
if (!parts.length) throw new Error('No "## " sections in unit notes');
const chunks = parts.map((p, i) => ({ id: `U${U.unit_no}-C${i + 1}`, heading: p.split('\n')[0].replace(/^##\s*/, '').trim(),
  text: p.split('\n').slice(1).join('\n').trim() }));
const q = toks(U.topic);
let picked;
if (!q.length) picked = chunks.slice(0, 6);
else {
  const scored = chunks.map(c => {
    const t = toks(c.text), h = toks(c.heading);
    const score = q.reduce((s, w) => s + t.filter(x => x === w).length + 3 * h.filter(x => x === w).length, 0);
    return { ...c, score };
  }).sort((a, b) => b.score - a.score);
  picked = scored.slice(0, 6).filter((c, i) => c.score > 0 || i < 3);
}
return [{ json: { chunks: picked.map(({ id, heading, text }) => ({ id, heading, text })),
  low_relevance: q.length > 0 && picked.every(c => !c.score) } }];""")
    w.code("Material call", llm_input_js(
        "lecture_material", 1,
        "const U = $('Pick unit').first().json;"
        "return 'Course ' + U.course_code + ', Unit ' + U.unit_no + ': ' + U.unit_title + "
        "(U.topic ? '\\nFocus: ' + U.topic : '') + '\\nMCQ slots wanted: 1-" + str(N_MCQ) + "\\n\\nSource chunks:\\n' + "
        "$json.chunks.map(c => '[' + c.id + '] ' + c.heading + '\\n' + c.text).join('\\n\\n');",
        SCHEMA_FULL, workflow="M3",
        ctx_js="{ chunks: $json.chunks, low_relevance: $json.low_relevance, round: 0, "
               "notes: null, slides: null, mcqs: {}, wanted: " + str(list(range(1, N_MCQ + 1))) +
               ", notes_wanted: true }"))
    w.sub("LLM: draft material", "llm")
    w.code("Check material", JS_CHECK + r"""
const ctx = $json.ctx; const mcqs = { ...ctx.mcqs };
let notes = ctx.notes, slides = ctx.slides;
const d = ($json.ok && $json.data) ? $json.data : {};
if (ctx.notes_wanted && Array.isArray(d.notes) && d.notes.length) notes = d.notes;
if (ctx.notes_wanted && Array.isArray(d.slides) && d.slides.length) slides = d.slides;
(d.mcqs || []).forEach((q, i) => {
  const slot = Number.isInteger(q.slot) ? q.slot : ctx.wanted[i];
  if (ctx.wanted.includes(slot)) mcqs[slot] = q;
});
const failing = [], reasons = {};
for (let s = 1; s <= N_MCQ; s++) { const p = checkMcq(mcqs[s], ctx.chunks); if (p.length) { failing.push(s); reasons[s] = p; } }
const note_issues = checkNotes(notes, slides, ctx.chunks);
const round = ctx.round + 1;
const needs_repair = (failing.length > 0 || note_issues.length > 0) && round <= 2;
return [{ json: { ctx: { ...ctx, mcqs, notes, slides, round, failing, reasons, note_issues }, needs_repair,
  ai_error: $json.ok ? null : $json.error } }];""")
    w.if_true("Needs repair?", "={{ $json.needs_repair }}")
    w.code("Repair call", llm_input_js(
        "lecture_material", 1,
        "const c = $json.ctx;"
        "return 'Redo ONLY these MCQ slots; each failed the checks given.\\n' + "
        "c.failing.map(s => 'Slot ' + s + ': ' + c.reasons[s].join('; ') + "
        "(c.mcqs[s] ? '\\n  previous: ' + JSON.stringify(c.mcqs[s]) : '')).join('\\n') + "
        "(c.note_issues.length ? '\\nAlso redo notes and slides: ' + c.note_issues.join('; ') : '\\nDo not return notes or slides.') + "
        "'\\n\\nSource chunks:\\n' + c.chunks.map(x => '[' + x.id + '] ' + x.heading + '\\n' + x.text).join('\\n\\n');",
        SCHEMA_REPAIR, workflow="M3",
        ctx_js="{ ...$json.ctx, wanted: $json.ctx.failing, notes_wanted: $json.ctx.note_issues.length > 0 }"))
    w.sub("LLM: repair material", "llm")
    w.code("Final checks", JS_CHECK + r"""
// After at most 2 repair rounds: drop MCQs that still fail, flag them, decide go/no-go.
const ctx = $json.ctx;
const valid = [], dropped = [];
for (let s = 1; s <= N_MCQ; s++) {
  const p = checkMcq(ctx.mcqs[s], ctx.chunks);
  if (p.length) dropped.push({ slot: s, reasons: p }); else valid.push({ slot: s, ...ctx.mcqs[s] });
}
const note_issues = checkNotes(ctx.notes, ctx.slides, ctx.chunks);
const ok = valid.length >= __MIN__ && note_issues.length === 0;
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const html = `<p><b>${valid.length}</b> MCQs passed all checks${dropped.length ? `, <b style="color:#b00">${dropped.length} dropped</b> (slots ${dropped.map(x => x.slot).join(', ')})` : ''}.
${ctx.low_relevance ? '<br><b style="color:#b60">Topic focus matched no source section; whole unit used.</b>' : ''}</p>
<p><b>Notes sections:</b> ${(ctx.notes || []).map(s => esc(s.heading) + ' [' + (s.cited_chunks || []).join(', ') + ']').join('; ')}<br>
<b>Slides:</b> ${(ctx.slides || []).length}</p>
<ol style="font-size:13px">${valid.map(q => `<li>${esc(q.question)}<br>${q.options.map(o => o === q.answer ? `<b>&#10004; ${esc(o)}</b>` : esc(o)).join(' | ')}<br><i>source ${esc(q.source_chunk_id)}: "${esc(q.evidence)}"</i></li>`).join('')}</ol>`;
const why = [...note_issues, ...(valid.length < __MIN__ ? [`only ${valid.length} valid MCQs (need __MIN__)`] : [])];
return [{ json: { ok, valid, dropped, note_issues, html, why: why.join('; '), ctx } }];""".replace("__MIN__", str(MIN_VALID)))
    w.if_true("Enough valid?", "={{ $json.ok }}")
    form_end(w, "Stopped", "Stopped: checks failed",
             "={{ 'Nothing was saved. ' + $json.why + '. Try again or pick a different topic focus.' }}")
    form_page(w, "Review material", "Review lecture material and quiz",
              "={{ $json.html }}", ["Submit to HoD", "Cancel"])
    w.if_true("Submit?", "={{ $json.Decision === 'Submit to HoD' }}")
    form_end(w, "Cancelled", "Cancelled", "Nothing was saved or sent.")
    w.code("Render notes doc", JS_TABLES + r"""
// Template v1: layout in code, AI text only in cells. TODO(VIIT): real lecture-material template.
const U = $('Pick unit').first().json; const F = $('Final checks').first().json; const cfg = __CFG__;
const md = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').split(/\n{2,}/).map(b => {
  const lines = b.split('\n');
  return lines.every(l => /^\s*[-*] /.test(l)) ? '<ul>' + lines.map(l => '<li>' + l.replace(/^\s*[-*] /, '') + '</li>').join('') + '</ul>' : '<p>' + lines.join('<br>') + '</p>';
}).join('');
const td = 'style="border:1px solid #444;padding:4px"';
const html = `<html><body style="font-family:Arial;font-size:11pt">
<h2>${esc(cfg.institution)}</h2><h3>${esc(U.course_code)} Unit ${U.unit_no}: ${esc(U.unit_title)} (${esc(U.co)})</h3>
<p>Quiz id ${esc(U.quiz_id)} | Faculty ${esc(U.faculty_email)} | Template v1</p>
<h3>1. Lecture notes</h3>${F.ctx.notes.map(s => `<h4>${esc(s.heading)}</h4>${md(s.body)}<p><i>Sources: ${(s.cited_chunks || []).map(esc).join(', ')}</i></p>`).join('')}
<h3>2. Slide outline</h3><ol>${F.ctx.slides.map(s => `<li><b>${esc(s.title)}</b><ul>${(s.bullets || []).map(b => '<li>' + esc(b) + '</li>').join('')}</ul></li>`).join('')}</ol>
<h3>3. Practice questions</h3><p><i>Answers are in the separate answer key (faculty and HoD only).</i></p><ol>${F.valid.map(q => `<li>${esc(q.question)}<br>${q.options.map(esc).join(' | ')}</li>`).join('')}</ol>
<h3>4. Sources</h3><ul>${F.ctx.chunks.map(c => `<li>${esc(c.id)}: ${esc(c.heading)} (data/sources/unit${U.unit_no}.md)</li>`).join('')}</ul>
${F.dropped.length ? `<p>Dropped after 2 repair rounds: slots ${F.dropped.map(d => d.slot).join(', ')}</p>` : ''}
</body></html>`;
const meta = { name: U.quiz_id + ' Lecture Material (DRAFT)', mimeType: 'application/vnd.google-apps.document', parents: [cfg.folder_drafts] };
const B = 'viit_boundary_7f3a';
const mp = (m, h) => `--${B}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(m)}\r\n--${B}\r\nContent-Type: text/html; charset=UTF-8\r\n\r\n${h}\r\n--${B}--`;
// Answer key: its own Doc, not shared (faculty + HoD only). Notes Doc and Form carry no answers.
const key = `<html><body style="font-family:Arial;font-size:11pt"><h2>${esc(U.quiz_id)} ANSWER KEY (faculty and HoD only, do not share)</h2>
<table style="border-collapse:collapse;width:100%"><tr><th ${td}>#</th><th ${td}>Question</th><th ${td}>Answer</th><th ${td}>Source evidence</th></tr>
${F.valid.map((q, i) => `<tr><td ${td}>${i + 1}</td><td ${td}>${esc(q.question)}</td><td ${td}><b>${esc(q.answer)}</b></td><td ${td}>${esc(q.source_chunk_id)}: "${esc(q.evidence)}"</td></tr>`).join('')}</table></body></html>`;
const keyMeta = { name: U.quiz_id + ' Answer Key (faculty+HoD only)', mimeType: 'application/vnd.google-apps.document', parents: [cfg.folder_drafts], copyRequiresWriterPermission: true, writersCanShare: false };
if (/answer key<\/h3>|&#10004;/i.test(html)) throw new Error('answer marker found in notes Doc');
return [{ json: { multipart: mp(meta, html), key_multipart: mp(keyMeta, key) } }];""".replace("__CFG__", CFG))
    w.http("Create Google Doc", "POST",
           "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
           "&fields=id,webViewLink", "drive", raw_body="={{ $json.multipart }}",
           raw_type="multipart/related; boundary=viit_boundary_7f3a")
    w.http("Create answer key Doc", "POST",
           "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
           "&fields=id,webViewLink", "drive",
           raw_body="={{ $('Render notes doc').first().json.key_multipart }}",
           raw_type="multipart/related; boundary=viit_boundary_7f3a")

    def quiz_row(status: str, doc_url: str, form_url: str, note: str) -> str:
        return ("={{ JSON.stringify({ values: [[ $('Pick unit').first().json.quiz_id, "
                "$('Pick unit').first().json.course_code, $('Pick unit').first().json.unit_no, "
                f"'{status}', new Date().toISOString(), {doc_url}, {form_url}, "
                f"$('Final checks').first().json.valid.length, {note} ]] }}) }}}}")

    def approval_row(decision: str) -> str:
        return ("={{ JSON.stringify({ values: [[ new Date().toISOString(), 'quiz', "
                "$('Pick unit').first().json.quiz_id, $('Pick unit').first().json.faculty_email, "
                f"{CFG}.hod_email, '{decision}', '' ]] }}) }}}}")

    doc_link = "$('Create Google Doc').first().json.webViewLink"
    w.http("Save quiz (SUBMITTED)", "POST", append_url("quizzes"), "sheets",
           json_body=quiz_row("SUBMITTED", doc_link, "''",
                              "'answer key: ' + $('Create answer key Doc').first().json.webViewLink"))
    form_end(w, "Submitted", "Submitted to HoD",
             "={{ 'Checks passed. ' + $('Pick unit').first().json.quiz_id + "
             "' was sent to the HoD. Draft: ' + $('Create Google Doc').first().json.webViewLink }}")
    w.add("HoD approval (Gmail)", "n8n-nodes-base.gmail", 2.1, {
        "operation": "sendAndWait",
        "sendTo": f"={{{{ {CFG}.hod_email }}}}",
        "subject": "={{ 'Approval needed: lecture material + quiz ' + "
                   "$('Pick unit').first().json.quiz_id }}",
        "message": ("={{ 'Faculty: ' + $('Pick unit').first().json.faculty_email + '\\n"
                    "Course: ' + $('Pick unit').first().json.course_code + ', Unit ' + "
                    "$('Pick unit').first().json.unit_no + '\\n' + "
                    "$('Final checks').first().json.valid.length + ' MCQs, all grounded in the "
                    "source notes and checked.\\nNotes + slides (no answers): ' + "
                    f"{doc_link} + '\\nAnswer key (faculty+HoD only): ' + $('Create answer key Doc').first().json.webViewLink }}}}"),
        "approvalOptions": {"values": {"approvalType": "double", "approveLabel": "Approve",
                                       "disapproveLabel": "Reject"}},
        "options": {"appendAttribution": False}}, creds=["gmail"], webhookId=_wid("gmail"))
    w.if_true("Approved?", "={{ $json.data.approved }}")
    w.http("Create Google Form", "POST", FORMS, "forms", json_body=(
        "={{ JSON.stringify({ info: { title: $('Pick unit').first().json.course_code + ' Unit ' + "
        "$('Pick unit').first().json.unit_no + ' quiz: ' + $('Pick unit').first().json.unit_title, "
        "documentTitle: $('Pick unit').first().json.quiz_id + ' Quiz' } }) }}"))
    w.code("Quiz items", r"""
const qs = $('Final checks').first().json.valid;
// Graded quiz: correct answers + 1 point each, taken from the checked answer key. Students do not
// see answers while answering; faculty can hide them after submit in Settings > Quizzes.
const requests = [{ updateSettings: { settings: { quizSettings: { isQuiz: true } }, updateMask: 'quizSettings.isQuiz' } }];
qs.forEach((q, i) => requests.push({ createItem: { location: { index: i + 0 }, item: {
  title: q.question,
  questionItem: { question: { required: true,
    grading: { pointValue: 1, correctAnswers: { answers: [{ value: q.answer }] } },
    choiceQuestion: { type: 'RADIO', options: q.options.map(value => ({ value })), shuffle: true } } } } } }));
return [{ json: { formId: $json.formId, responderUri: $json.responderUri, body: { requests } } }];""")
    w.http("Add quiz questions", "POST",
           f"={FORMS}/{{{{ $json.formId }}}}:batchUpdate", "forms",
           json_body="={{ JSON.stringify($json.body) }}")
    w.http("Publish form", "POST",
           f"={FORMS}/{{{{ $('Quiz items').first().json.formId }}}}:setPublishSettings", "forms",
           json_body="={{ JSON.stringify({ publishSettings: { publishState: { isPublished: true, "
                     "isAcceptingResponses: true } }, updateMask: 'publishState' }) }}",
           on_error="continueRegularOutput")
    w.http("Move doc to Lecture Material", "PATCH",
           f"={DRIVE}/{{{{ $('Create Google Doc').first().json.id }}}}"
           f"?addParents={{{{ {CFG}.folder_lecture }}}}&removeParents={{{{ {CFG}.folder_drafts }}}}"
           "&fields=id,webViewLink", "drive",
           json_body="={{ JSON.stringify({ name: $('Pick unit').first().json.quiz_id + "
                     "' Lecture Material (APPROVED)' }) }}")
    w.http("Save quiz (APPROVED)", "POST", append_url("quizzes"), "sheets", json_body=quiz_row(
        "APPROVED", "$('Move doc to Lecture Material').first().json.webViewLink",
        "$('Quiz items').first().json.responderUri", "'locked'"))
    w.http("Log approval", "POST", append_url("approvals"), "sheets",
           json_body=approval_row("APPROVED"))
    w.http("Save quiz (REJECTED)", "POST", append_url("quizzes"), "sheets",
           json_body=quiz_row("REJECTED", doc_link, "''", "'HoD rejected'"))
    w.http("Log rejection", "POST", append_url("approvals"), "sheets",
           json_body=approval_row("REJECTED"))

    # ---- edges ----
    w.chain("Faculty: start lecture material", "Read input", "Get config", "Load syllabus",
            "Pick unit", "Read unit notes", "Extract text", "Retrieve chunks", "Material call",
            "LLM: draft material", "Check material", "Needs repair?")
    w.link("Needs repair?", "Repair call", 0)
    w.chain("Repair call", "LLM: repair material", "Check material")
    w.link("Needs repair?", "Final checks", 1)
    w.chain("Final checks", "Enough valid?")
    w.link("Enough valid?", "Review material", 0)
    w.link("Enough valid?", "Stopped", 1)
    w.chain("Review material", "Submit?")
    w.link("Submit?", "Render notes doc", 0)
    w.link("Submit?", "Cancelled", 1)
    w.chain("Render notes doc", "Create Google Doc", "Create answer key Doc", "Save quiz (SUBMITTED)")
    w.link("Save quiz (SUBMITTED)", "Submitted")
    w.link("Save quiz (SUBMITTED)", "HoD approval (Gmail)")
    w.chain("HoD approval (Gmail)", "Approved?")
    w.link("Approved?", "Create Google Form", 0)
    w.chain("Create Google Form", "Quiz items", "Add quiz questions", "Publish form",
            "Move doc to Lecture Material", "Save quiz (APPROVED)", "Log approval")
    w.link("Approved?", "Save quiz (REJECTED)", 1)
    w.chain("Save quiz (REJECTED)", "Log rejection")
    return w


_ = DB  # keep import (used by llm_input_js expressions)

if __name__ == "__main__":
    print("wrote", build_m3().dump().name)
