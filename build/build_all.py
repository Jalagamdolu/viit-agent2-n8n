"""Build every workflow JSON into workflows/.
Usage: python build/build_all.py [hod_email]   (default: HOD_EMAIL from .env, else hod@example.edu)"""

import importlib
import os
import re
import sys
from pathlib import Path

from n8nlib import build_hod_form, split_approval
from wf_core import build_backfill, build_config, build_doc_comment, build_llm, build_setup

NO_HISTORY = {"saveDataSuccessExecution": "none", "saveDataErrorExecution": "none",
              "saveManualExecutions": False, "saveExecutionProgress": False}

# What the HoD is deciding on: module, course, item id, version, faculty (mail, button, form).
LABELS = {
    "m1": ("(P => 'Lesson plan — ' + P.course.course_code + ' — ' + $('Re-check rules').first().json.plan_id"
           " + ' (v' + P.version + ') — ' + P.faculty_email)($('Prepare data').first().json)"),
    "m2": ("(B => 'Question paper — ' + B.course.course_code + ' — ' + B.paper_id + ' — ' + B.faculty_email)"
           "($('Build slots').first().json)"),
    "m3": ("(U => 'Lecture material + quiz — ' + U.course_code + ' unit ' + U.unit_no + ' — ' + U.quiz_id"
           " + ' — ' + U.faculty_email)($('Pick unit').first().json)"),
    "m4": ("(f => { const vr = $('Load syllabus + resources').first().json.valueRanges.find(v => v.range.startsWith('approvals'));"
           " const id = f['Course code'] + ' unit ' + f['Unit'];"
           " const n = (vr.values || []).slice(1).filter(r => r[1] === 'resources' && r[2] === id).length + 1;"
           " return 'Resources — ' + id + ' — v' + n + ' — ' + f['Faculty email']; })"
           "($('Faculty: find resources').first().json)"),
}

def _env(key: str) -> str:
    """Value from the environment or the repo's .env (gitignored); empty if unset."""
    if os.environ.get(key):
        return os.environ[key]
    f = Path(__file__).resolve().parents[1] / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(rf"^{key}=(.*)$", line.strip())
            if m:
                return m[1].strip().strip('"').strip("'")
    return ""


# The real HoD address lives only in .env (HOD_EMAIL); committed JSON keeps the placeholder.
hod = sys.argv[1] if len(sys.argv) > 1 else (_env("HOD_EMAIL") or "hod@example.edu")
wfs = [build_setup(hod), build_config(), build_llm(), build_llm(exam=True), build_doc_comment(),
       build_backfill(), build_hod_form()]
for mod in ("m1", "m2", "m3", "m4"):
    try:
        wf = getattr(importlib.import_module(f"wf_{mod}"), f"build_{mod}")()
    except ModuleNotFoundError:
        print("skip", mod, "(not written yet)")
        continue
    sub = split_approval(wf, done=None if mod == "m2" else "Submitted",
                         settings=NO_HISTORY if mod == "m2" else None, label_js=LABELS[mod])
    wfs += [wf, sub, *getattr(wf, "extra", [])]
from wf_agent import build_agent, build_link_tool, build_s1s2_tool, build_status_tool  # noqa: E402  (needs module JSON first)

for wf in wfs:
    wf.dump()
wfs += [build_status_tool(), build_link_tool(), build_s1s2_tool(), build_agent()]
for wf in wfs:
    print("wrote", wf.dump().name, len(wf.nodes), "nodes")
