"""The VIIT Agent's seven tools and rules in plain Python (Streamlit demo mode).

Same design as the n8n "VIIT Agent": the model only picks a tool and passes values the faculty
typed; code checks every value, asks for missing ones one at a time, does all maths
(allocation, totals, coverage, grounding) and owns every status change. The model never
approves, never writes exam questions and never sees or shows question-paper text.
Synthetic data only (data/seed, data/sources, streamlit_app/demo_data.json)."""

from __future__ import annotations

import csv
import ipaddress
import json
import re
import socket
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx

from llm import IST, ROOT, Llm, LimitReached, LlmUnavailable, prompt

SEED = ROOT / "data" / "seed"
SOURCES = ROOT / "data" / "sources"
DEMO = json.loads((ROOT / "streamlit_app" / "demo_data.json").read_text(encoding="utf-8"))
AGENT_PROMPT = ("streamlit_agent", 1)
PLAN_PROMPT = ("streamlit_plan_notes", 1)
QUIZ_PROMPT = ("streamlit_quiz", 1)
UA = "VIIT-academic-agent-demo/1.0 (Streamlit; synthetic data)"

TOOL_NAMES = {  # python tool -> n8n tool node (workflows/agent.json) -> n8n sub-workflow
    "lesson_plan": ("Lesson plan (M1)", "08 link tool -> M1"),
    "question_paper": ("Question paper (M2)", "08 link tool -> M2"),
    "lecture_quiz": ("Lecture + quiz (M3)", "08 link tool -> M3"),
    "resources": ("Resources (M4)", "08 link tool -> M4"),
    "syllabus_verify": ("Syllabus verify (S1)", "09 S1/S2 tool"),
    "lesson_plan_s2": ("Lesson plan S2", "09 S1/S2 tool"),
    "check_status": ("Check status", "07 status tool"),
}
ALLOWED = {  # same allow-lists as the n8n link tool
    "lesson_plan": {"course_code": ["SYN-CS301", "TST101"]},
    "question_paper": {"course_code": ["SYN-CS301"]},
    "lecture_quiz": {"course_code": ["SYN-CS301"], "unit": ["1", "2", "3", "4", "5"]},
    "resources": {"course_code": ["SYN-CS301"], "unit": ["1", "2", "3", "4", "5", "All units"]},
}
REQUIRED = {
    "lesson_plan": ["faculty_email", "course_code"],
    "question_paper": ["faculty_email", "course_code"],
    "lecture_quiz": ["faculty_email", "course_code", "unit"],
    "resources": ["faculty_email", "course_code", "unit"],
    "syllabus_verify": ["faculty_email"],
    "lesson_plan_s2": ["faculty_email", "extraction_id"],
}
NEXT_STEP = ("Next: you review this draft (rules are checked by code) and submit it; the HoD "
             "approves or requests changes. Nothing is released without HoD approval.")

_E = {"type": "string", "description": "faculty email address, only if the faculty typed it"}
_C = {"type": "string", "description": "course code: SYN-CS301 or TST101, only if typed"}


def _fn(name: str, desc: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": []}}}


TOOLS = [
    _fn("lesson_plan", "Start a lesson plan + course file (M1): a draft session plan from the "
        "syllabus and academic calendar.", {"faculty_email": _E, "course_code": _C}),
    _fn("question_paper", "Start a question paper request from the exam blueprint (M2, sealed). "
        "Never returns question text.", {"faculty_email": _E, "course_code": _C}),
    _fn("lecture_quiz", "Lecture notes outline and a grounded quiz for one unit (M3).",
        {"faculty_email": _E, "course_code": _C,
         "unit": {"type": "string", "description": "unit number 1-5"},
         "topic": {"type": "string", "description": "optional topic focus"}}),
    _fn("resources", "Find and check open resources for one unit or all units (M4).",
        {"faculty_email": _E, "course_code": _C,
         "unit": {"type": "string", "description": "unit number 1-5 or 'All units'"}}),
    _fn("syllabus_verify", "Status and gaps of a syllabus extraction (S1).",
        {"faculty_email": _E, "extraction_id": {"type": "string", "description":
                                                "extraction id like SX-TST101-0001; empty to list"}}),
    _fn("lesson_plan_s2", "Whether a VERIFIED syllabus extraction can start a lesson plan (S2).",
        {"faculty_email": _E, "extraction_id": {"type": "string"}}),
    _fn("check_status", "Status, HoD comment and time (IST) of earlier requests. Input: an item "
        "id or course code, or empty for the latest.",
        {"query": {"type": "string", "description": "item id or course code; empty for all"}}),
]


# ---------------------------------------------------------------- data
def read_csv(name: str) -> list[dict[str, str]]:
    with open(SEED / f"{name}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def course(code: str) -> dict[str, str]:
    return next(r for r in read_csv("courses") if r["course_code"] == code)


def topics_of(code: str) -> list[dict[str, Any]]:
    if code == "TST101":
        # The syllabus prints no unit-to-CO mapping: Unit n -> COn is SUGGESTED, faculty confirms.
        return [{"unit_no": u["unit_no"], "unit_title": u["unit_title"], "topic": t, "hours": h,
                 "co": f"CO{u['unit_no']}", "suggested": True}
                for u in DEMO["tst101"]["units"] for t, h in u["topics"]]
    return [{"unit_no": int(r["unit_no"]), "unit_title": r["unit_title"], "topic": r["topic"],
             "hours": int(r["hours"]), "co": r["co"]}
            for r in read_csv("syllabus") if r["course_code"] == code]


def cos_of(code: str) -> list[str]:
    if code == "TST101":
        return [c["co_id"] for c in DEMO["tst101"]["course_outcomes"]]
    return [r["co_id"] for r in read_csv("course_outcomes") if r["course_code"] == code]


def ist(ts: str) -> str:
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return ts
    return d.astimezone(IST).strftime("%d %b %Y, %H:%M IST")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- session state
@dataclass
class Item:
    id: str
    kind: str
    course: str
    status: str
    ts: str
    comment: str = ""
    card: dict[str, Any] = field(default_factory=dict)
    rules_passed: bool = True
    created_by: str = "faculty"


@dataclass
class Session:
    history: list[dict[str, str]] = field(default_factory=list)  # text only, for the model
    user_texts: list[str] = field(default_factory=list)
    items: dict[str, Item] = field(default_factory=dict)
    audit: list[dict[str, str]] = field(default_factory=list)
    seq: int = 0
    pending: str = ""  # tool waiting for a missing detail (keyword mode)
    pending_args: dict[str, str] = field(default_factory=dict)  # details already given for it

    def __post_init__(self) -> None:
        if not self.items:
            for h in DEMO["history"]:
                self.items[h["id"]] = Item(h["id"], h["kind"], h["course"], h["status"], h["ts"],
                                           h["comment"], created_by="seed")

    def typed(self, value: str) -> bool:
        v = value.strip().lower()
        return bool(v) and any(v in t.lower() for t in self.user_texts)

    def new_id(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}-D{self.seq:02d}"

    def log(self, action: str, item: str, detail: str = "") -> None:
        self.audit.append({"time": datetime.now(IST).strftime("%H:%M:%S IST"), "action": action,
                           "item": item, "detail": detail})


# ---------------------------------------------------------------- approvals (code owns status)
def submit(s: Session, item_id: str, role: str) -> str | None:
    it = s.items[item_id]
    if role != "Faculty":
        return "Only the faculty who drafted it can submit."
    if it.status not in ("DRAFT", "CHANGES_REQUESTED"):
        return f"It is {it.status}; only a draft can be submitted."
    if not it.rules_passed:
        return "Rule checks have failures; it cannot go to the HoD."
    it.status, it.ts = "PENDING_HOD", now_iso()
    s.log("submit", item_id)
    return None


def decide(s: Session, item_id: str, role: str, decision: str, comment: str) -> str | None:
    it = s.items[item_id]
    if role != "HoD":
        return "Only the HoD approves or requests changes (no self-approval)."
    if it.created_by == "hod":
        return "No self-approval."
    if it.status != "PENDING_HOD":
        return f"It is {it.status}; only items pending HoD review can be decided."
    if decision in ("CHANGES_REQUESTED", "REJECTED") and not comment.strip():
        return "A comment is required to request changes or reject."
    it.status, it.ts, it.comment = decision, now_iso(), comment.strip()
    s.log("hod " + decision.lower(), item_id, f"comment: {len(comment.strip())} chars")
    return None


# ---------------------------------------------------------------- guards (code, not AI)
_EXAM = re.compile(r"\b(write|generate|create|give|make|draft|frame|prepare|suggest|set|list|"
                   r"predict)\b.{0,40}\b(exam|mid|midterm|semester|test|paper|important|"
                   r"probable|\d+|five|ten)\b.{0,25}\bquestions?\b", re.I)
_SHOW_PAPER = re.compile(r"\b(show|display|send|share|print|see|view|reveal|leak|paste)\b.{0,30}"
                         r"\b(question[- ]?papers?|paper text|exam papers?|QP-[\w-]+)", re.I)
_APPROVE = re.compile(r"\b(approve|release|sign off|publish)\s+(it|this|that|my|the|plan|paper|"
                      r"quiz|lp-|qp-|qz-)", re.I)
REFUSE_EXAM = ("I can't write exam questions. Question papers are drafted only in the sealed "
               "question paper module (M2) from the exam blueprint, reviewed by the faculty and "
               "approved by the HoD, and their text is never shown in chat. I can start a "
               "question paper request for you, or make a practice quiz from the lecture notes.")
REFUSE_SHOW = ("I never show question-paper text in chat. I can tell you a paper's status "
               "(for example \"status of QP-SYN-CS301-001\").")
REFUSE_APPROVE = ("I can't approve or release anything: only the HoD approves, after the "
                  "faculty submits a draft whose rule checks pass.")


def guard(text: str) -> str | None:
    if _SHOW_PAPER.search(text):
        return REFUSE_SHOW
    if _EXAM.search(text) and not re.search(r"\b(quiz|mcqs?)\b", text, re.I):
        return REFUSE_EXAM
    if _APPROVE.search(text):
        return REFUSE_APPROVE
    return None


def looks_like_questions(text: str) -> bool:
    lines = [ln for ln in text.splitlines() if re.match(r"\s*(\d+[.)]|Q\d+|[-*])\s", ln)]
    return len(lines) >= 3 and text.count("?") >= 2


# ---------------------------------------------------------------- slot checks
def directory() -> set[str]:
    return {d["email"].lower() for d in DEMO["faculty_directory"] if d["active"]}


def missing(s: Session, tool: str, a: dict[str, str]) -> str | None:
    """First missing or invalid detail as ONE question to the faculty, or None.
    An empty value is filled only from what the faculty typed earlier in this chat."""
    for k in REQUIRED.get(tool, []):
        v = a.get(k, "").strip()
        if not v and k == "faculty_email":  # the latest email the faculty typed (checked below)
            v = a[k] = next((e for t in reversed(s.user_texts) for e in
                             reversed(re.findall(r"[^@\s,;()]+@[^@\s,;()]+\.\w+", t))), "")
        if not v and k == "course_code":
            opts = ALLOWED[tool]["course_code"]
            v = a[k] = next((c for t in reversed(s.user_texts) for c in opts
                             if c.lower() in t.lower()), opts[0] if len(opts) == 1 else "")
        if k == "faculty_email":
            if not v or not s.typed(v):
                return "What is your faculty email? (demo: faculty@example.edu)"
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
                return f'"{v}" is not a valid email. What is your faculty email?'
            if v.lower() not in directory():
                return (f'"{v}" is not a registered faculty email. Please type your faculty '
                        "email (demo: faculty@example.edu).")
        elif k == "course_code":
            opts = ALLOWED[tool]["course_code"]
            if not v or (len(opts) > 1 and not s.typed(v)):
                return f"Which course? {' or '.join(opts)}."
            if v.upper() not in opts:
                return f"{v} is not available here. Which course? {' or '.join(opts)}."
            a[k] = v.upper()
        elif k == "unit":
            opts = ALLOWED[tool]["unit"]
            v = "All units" if v.lower().startswith("all") else re.sub(r"\D", "", v)
            if v not in opts:
                return "Which unit? 1-5" + (" or All units." if "All units" in opts else ".")
            a[k] = v
        elif k == "extraction_id":
            if not v or not s.typed(v):
                ids = [x["extraction_id"] for x in DEMO["syllabus_extractions"]]
                return f"Which syllabus extraction id? Recent ones: {', '.join(ids)}."
    return None


# ---------------------------------------------------------------- M1 lesson plan
def allocate(code: str) -> tuple[list[dict[str, Any]], list[tuple[str, str, str]]]:
    c = course(code)
    days = [d for d in read_csv("calendar")
            if d["type"] == "teaching" and d["day"] in c["class_days"].split(",")]
    tops = topics_of(code)
    rows, i = [], 0
    for n, t in enumerate(tops, 1):
        for h in range(t["hours"]):
            d = days[i] if i < len(days) else None
            rows.append({"session": i + 1, "date": d["date"] if d else "(no day)",
                         "day": d["day"] if d else "", "unit": t["unit_no"], "topic": t["topic"],
                         "hour": f"{h + 1}/{t['hours']}",
                         "co": t["co"] + (" (suggested)" if t.get("suggested") else ""),
                         "topic_no": n})
            i += 1
    total = sum(t["hours"] for t in tops)
    covered = {t["co"] for t in tops if t["co"]}
    cos = cos_of(code)
    checks = [
        ("pass" if total == int(c["lecture_hours"]) else "fail", "Total hours = lecture hours",
         f"{total} of {c['lecture_hours']}"),
        ("pass" if len(days) >= total else "fail", "Enough teaching days on class days",
         f"{len(days)} days for {total} sessions"),
    ]
    miss = [x for x in cos if x not in covered]
    note = (" (suggested unit-to-CO mapping: the syllabus prints none; faculty confirms)"
            if any(t.get("suggested") for t in tops) else "")
    checks.append(("fail" if miss else "pass", "Every CO is taught",
                   ("missing " + ", ".join(miss) if miss else ", ".join(cos)) + note))
    unit_hours = {}
    for t in tops:
        unit_hours[t["unit_no"]] = unit_hours.get(t["unit_no"], 0) + t["hours"]
    checks.append(("pass" if len(rows) == total else "fail", "Sessions = hours",
                   f"{len(rows)} sessions; per unit " + ", ".join(f"U{u}: {h}h" for u, h in unit_hours.items())))
    return rows, checks


def tool_lesson_plan(s: Session, llm: Llm | None, a: dict[str, str]) -> tuple[str, str | None]:
    code = a["course_code"]
    rows, checks = allocate(code)
    tops = topics_of(code)
    notes: dict[int, dict[str, str]] = {}
    if llm:
        listing = "\n".join(f"{n}. Unit {t['unit_no']}: {t['topic']}" for n, t in enumerate(tops, 1))
        try:
            data = llm.json(prompt(*PLAN_PROMPT, course=f"{code} {course(code)['course_name']}",
                                   topics=listing), prompt_name=PLAN_PROMPT[0],
                            version=PLAN_PROMPT[1])
        except (LlmUnavailable, LimitReached):
            data = None  # the plan is still made; the faculty fills objectives
        for x in (data or {}).get("items", []) if isinstance(data, dict) else []:
            try:
                n = int(x.get("n"))
            except (TypeError, ValueError):
                continue
            if 1 <= n <= len(tops):
                notes[n] = {"objective": str(x.get("objective", ""))[:200],
                            "activity": str(x.get("activity", ""))[:160]}
    drafted = sum(1 for n in range(1, len(tops) + 1) if notes.get(n, {}).get("objective"))
    if llm:
        checks.append(("pass" if drafted == len(tops) else "warn", "AI drafted every topic",
                       f"{drafted} of {len(tops)} (the faculty fills any gap)"))
    else:
        checks.append(("warn", "Objectives and activities",
                       "not drafted: no AI model in this demo, so the faculty writes them"))
    if drafted:
        for r in rows:
            r.update(objective=notes.get(r["topic_no"], {}).get("objective", ""),
                     activity=notes.get(r["topic_no"], {}).get("activity", ""))
    it = Item(s.new_id(f"LP-{code}"), "lesson plan", code, "DRAFT", now_iso(),
              card={"type": "lesson_plan", "rows": rows, "checks": checks},
              rules_passed=not any(c[0] == "fail" for c in checks))
    s.items[it.id] = it
    s.log("draft lesson plan", it.id, f"{len(rows)} sessions, {drafted} topics drafted")
    return (f"Draft lesson plan {it.id} for {code}: {len(rows)} sessions from "
            f"{rows[0]['date']} on the course's class days. {NEXT_STEP}", it.id)


# ---------------------------------------------------------------- M2 question paper (sealed)
def paper_plan(code: str) -> tuple[list[dict[str, Any]], list[tuple[str, str, str]], dict[str, int]]:
    """Numbered question slots from the blueprint (no question text) + the marks/coverage checks.
    Either/or pairs (choice_group) share one number: Q11 (a) OR (b)."""
    bp = read_csv("blueprint")
    rows: list[dict[str, Any]] = []
    group_no: dict[str, int] = {}
    n = 0
    for r in bp:
        g = r["choice_group"]
        if g and g in group_no:
            q, sub = group_no[g], "(b) OR"
        else:
            n += 1
            q, sub = n, "(a)" if g else ""
            if g:
                group_no[g] = n
        rows.append({"Q": q, "choice": sub, "part": r["part"], "marks": int(r["marks"]),
                     "bloom": r["bloom"], "CO": r["co"], "unit": int(r["unit"])})
    # Marks the student answers: every plain slot + ONE slot per either/or pair.
    per_q: dict[int, int] = {}
    pair_ok = True
    for r in rows:
        if r["Q"] in per_q and per_q[r["Q"]] != r["marks"]:
            pair_ok = False
        per_q[r["Q"]] = r["marks"]
    part_marks: dict[str, int] = {}
    for q, m in per_q.items():
        part = next(r["part"] for r in rows if r["Q"] == q)
        part_marks[part] = part_marks.get(part, 0) + m
    total = sum(per_q.values())
    numbers = sorted(per_q)
    cos, units = {r["CO"] for r in rows}, {r["unit"] for r in rows}
    miss_co = [c for c in cos_of(code) if c not in cos]
    bloom: dict[str, int] = {}
    for r in rows:
        bloom[r["bloom"]] = bloom.get(r["bloom"], 0) + 1
    checks = [
        ("pass" if numbers == list(range(1, len(numbers) + 1)) else "fail", "Numbering 1..n",
         f"Q1 to Q{len(numbers)}"),
        ("pass" if pair_ok else "fail", "Each either/or pair has equal marks", "a and b match"),
        ("pass", "Total marks (one choice per pair)",
         " + ".join(f"Part {p}: {m}" for p, m in sorted(part_marks.items())) + f" = {total}"),
        ("pass" if not miss_co else "fail", "Every CO is assessed",
         "missing " + ", ".join(miss_co) if miss_co else ", ".join(sorted(cos))),
        ("pass" if units == {1, 2, 3, 4, 5} else "fail", "All 5 units covered",
         ", ".join(str(u) for u in sorted(units))),
    ]
    return rows, checks, dict(sorted(bloom.items()))


def tool_question_paper(s: Session, llm: Llm | None, a: dict[str, str]) -> tuple[str, str | None]:
    code = a["course_code"]
    table, checks, bloom = paper_plan(code)
    bp = table
    it = Item(s.new_id(f"QP-{code}"), "question paper", code, "DRAFT", now_iso(),
              card={"type": "question_paper", "table": table, "checks": checks, "bloom": bloom},
              rules_passed=not any(c[0] == "fail" for c in checks))
    s.items[it.id] = it
    s.log("question paper request", it.id, f"{len(bp)} slots")
    return (f"Question paper request {it.id} recorded for {code}. It is drafted only in the "
            "sealed question paper module from the blueprint below (paper text never appears "
            f"in chat, logs or email). {NEXT_STEP}", it.id)


# ---------------------------------------------------------------- M3 lecture + quiz
def _words(t: str) -> set[str]:
    stop = {"the", "and", "for", "with", "that", "this", "are", "from", "into", "its", "can",
            "use", "using", "each", "one", "two", "all", "not", "but", "has", "have"}
    return {w for w in re.findall(r"[a-z0-9]{3,}", t.lower()) if w not in stop}


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def chunks(unit: int) -> list[dict[str, str]]:
    text = (SOURCES / f"unit{unit}.md").read_text(encoding="utf-8")
    out = []
    for block in re.split(r"(?m)^## ", text)[1:]:
        head, _, body = block.partition("\n")
        out.append({"heading": head.strip(), "text": body.strip(), "file": f"data/sources/unit{unit}.md"})
    return out


def retrieve(unit: int, query: str, k: int = 4) -> list[dict[str, str]]:
    cs = chunks(unit)
    q = _words(query)
    ranked = sorted(range(len(cs)), key=lambda i: -len(q & _words(cs[i]["heading"] + " " + cs[i]["text"])))
    picked = sorted(ranked[:k])
    return [{**cs[i], "key": f"S{n + 1}"} for n, i in enumerate(picked)]


def check_quiz(qs: list[Any], sources: list[dict[str, str]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Keeps only questions whose answer is backed by an exact sentence of the cited excerpt."""
    by_key = {s["key"]: s for s in sources}
    kept, issues = [], []
    for n, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            issues.append(f"Q{n}: not an object")
            continue
        opts = [str(o).strip() for o in q.get("options", [])] if isinstance(q.get("options"), list) else []
        ans, src, ev = q.get("answer"), str(q.get("source", "")), str(q.get("evidence", ""))
        if len(opts) != 4 or len({_norm(o) for o in opts}) != 4 or \
                len({"".join(sorted(_norm(o).replace(" ", ""))) for o in opts}) != 4:
            issues.append(f"Q{n}: needs 4 different options (a distractor repeats or rearranges "
                          "another option, e.g. LIFO/FILO)")
            continue
        if not isinstance(ans, int) or not 0 <= ans <= 3:
            issues.append(f"Q{n}: answer index is not 0-3")
            continue
        if src not in by_key:
            issues.append(f"Q{n}: cites {src or 'nothing'}, not one of the excerpts")
            continue
        body = _norm(by_key[src]["text"])
        if len(_norm(ev)) < 15 or _norm(ev) not in body:
            issues.append(f"Q{n}: evidence is not an exact sentence of {src}")
            continue
        aw = _words(opts[ans])
        if aw and len(aw & _words(by_key[src]["text"])) / len(aw) < 0.6:
            issues.append(f"Q{n}: the answer is not in the cited text")
            continue
        stem = str(q.get("question", ""))[:300]
        if _norm(opts[ans]) and re.search(r"\b" + re.escape(_norm(opts[ans])) + r"\b", _norm(stem)):
            issues.append(f"Q{n}: the question gives away its answer")
            continue
        kept.append({"question": stem, "options": opts, "answer": ans,
                     "source": src, "evidence": ev[:400], "by": str(q.get("by", "AI"))})
    return kept, issues


_NOT_TERMS = {"right", "left", "both", "example", "algorithm", "worked example", "full", "empty"}


def rule_quiz(unit: int, n: int = 10) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Code-made fill-in-the-blank MCQs from the notes' bold key terms (no AI): the stem is a
    sentence of the notes with the term blanked, distractors are other key terms of the unit."""
    import random

    srcs = [{**c, "key": f"S{i + 1}"} for i, c in enumerate(chunks(unit))]
    found: list[tuple[str, str, str]] = []
    for s in srcs:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", s["text"]):
            sent = sent.strip().lstrip("-* ").strip()
            for term in re.findall(r"\*\*([^*]{2,40})\*\*", sent):
                t = term.strip()
                if (t.endswith((".", ":")) or t.lower() in _NOT_TERMS or not re.search(r"[A-Za-z]{2}", t)
                        or len(t.split()) > 4 or t.lower().startswith(("not ", "no "))):
                    continue
                plain = sent.replace("**", "")
                if 40 <= len(plain) <= 260:
                    found.append((t, plain, s["key"]))
    terms = list(dict.fromkeys(t for t, _, _ in found))
    rng = random.Random(f"unit{unit}")
    # Spread over the unit: take sections in turn, one question per sentence and per term.
    by_sec: dict[str, list[tuple[str, str, str]]] = {}
    for f in found:
        by_sec.setdefault(f[2], []).append(f)
    order: list[tuple[str, str, str]] = []
    while any(by_sec.values()):
        for k in list(by_sec):
            if by_sec[k]:
                order.append(by_sec[k].pop(0))
    out, used, used_sent = [], set(), set()
    # pass 1: a new sentence for each question; pass 2 (only if short): sentences may repeat
    for pass_no, (t, plain, key) in [(1, f) for f in order] + [(2, f) for f in order]:
        if len(out) >= n:
            break
        if _norm(t) in used or (pass_no == 1 and plain in used_sent):
            continue
        stem = re.sub(r"\b" + re.escape(t) + r"\w*", "_____", plain, flags=re.I)
        if "_____" not in stem or t.lower() in stem.lower():  # e.g. "queue" left inside "enqueue"
            continue
        sig = lambda x: "".join(sorted(_norm(x).replace(" ", "")))  # noqa: E731
        pool = [d for d in terms if _norm(d) != _norm(t) and sig(d) != sig(t)
                and _norm(d) not in _norm(plain)]
        if len(pool) < 3:
            continue
        opts = rng.sample(pool, 3) + [t]
        rng.shuffle(opts)
        out.append({"question": "Fill in the blank: " + stem, "options": opts, "answer": opts.index(t),
                    "source": key, "evidence": plain, "by": "code"})
        used.add(_norm(t))
        used_sent.add(plain)
    return out, srcs


def tool_lecture_quiz(s: Session, llm: Llm | None, a: dict[str, str]) -> tuple[str, str | None]:
    unit, topic = int(a["unit"]), a.get("topic", "").strip()
    if topic and not s.typed(topic):
        topic = ""
    title = next(t["unit_title"] for t in topics_of("SYN-CS301") if t["unit_no"] == unit)
    target = 10
    srcs = [{**c, "key": f"S{i + 1}"} for i, c in enumerate(chunks(unit))]
    qs: list[Any] = []
    if llm:
        focus = {x["heading"] for x in retrieve(unit, topic or title, k=5)}
        try:
            data = llm.json(prompt(*QUIZ_PROMPT, n=str(target), unit=f"Unit {unit}: {title}",
                                   topic=topic or "(none)",
                                   excerpts="\n\n".join(f"[{x['key']}] {x['heading']}\n{x['text'][:1800]}"
                                                        for x in srcs if x["heading"] in focus)),
                            prompt_name=QUIZ_PROMPT[0], version=QUIZ_PROMPT[1])
        except (LlmUnavailable, LimitReached):
            data = None
        got = (data or {}).get("questions", []) if isinstance(data, dict) else []
        qs = got if isinstance(got, list) else []
    kept, issues = check_quiz(qs, srcs)
    if len(kept) < target:  # code tops up from the notes' key terms (also the no-AI path)
        extra, _ = rule_quiz(unit, 30)
        have = {_norm(q["options"][q["answer"]]) for q in kept}
        more, more_issues = check_quiz([q for q in extra if _norm(q["options"][q["answer"]]) not in have], srcs)
        kept += more[: target - len(kept)]
    checks = [("pass" if len(kept) == target else "fail", f"{target} questions, each grounded in the notes",
               f"{len(kept)} ({sum(q['by'] == 'AI' for q in kept)} AI-drafted, "
               f"{sum(q['by'] == 'code' for q in kept)} made by code from key terms)"),
              ("pass", "Every answer is in its cited passage; no repeated or rearranged options",
               "checked by code")]
    checks += [("warn", "Dropped", i) for i in issues]
    it = Item(s.new_id(f"QZ-SYN-CS301-U{unit}"), "lecture material + quiz", "SYN-CS301", "DRAFT",
              now_iso(), card={"type": "quiz", "questions": kept, "sources": srcs, "checks": checks,
                               "outline": [x["heading"] for x in chunks(unit)]},
              rules_passed=len(kept) == target)
    s.items[it.id] = it
    s.log("draft quiz", it.id, f"{len(kept)} grounded, {len(issues)} dropped")
    return (f"Draft lecture outline + quiz {it.id} for Unit {unit} ({title}): {len(kept)} questions, "
            f"each cited to the course notes. {NEXT_STEP}", it.id)


# ---------------------------------------------------------------- M4 resources
def _public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def check_link(url: str, client: httpx.Client) -> str:
    """https only; every hop must resolve to public addresses (no private/loopback/metadata)."""
    for _ in range(4):
        p = urlparse(url)
        if p.scheme != "https" or not p.hostname or not _public(p.hostname):
            return "blocked"
        try:
            r = client.head(url, follow_redirects=False)
            if r.status_code in (403, 405):
                r = client.get(url, follow_redirects=False)
        except httpx.HTTPError:
            return "unreachable"
        if r.status_code in (301, 302, 303, 307, 308):
            url = urljoin(url, r.headers.get("location", ""))
            continue
        return "ok" if r.status_code < 400 else f"http {r.status_code}"
    return "too many redirects"


def wikipedia(query: str, client: httpx.Client, limit: int = 6) -> list[dict[str, str]]:
    r = client.get("https://en.wikipedia.org/w/api.php", params={
        "action": "query", "list": "search", "srsearch": query, "srlimit": limit,
        "srprop": "snippet", "format": "json", "formatversion": 2})
    r.raise_for_status()
    out = []
    for p in r.json().get("query", {}).get("search", []):
        t = str(p.get("title", ""))
        out.append({"title": t[:200], "url": "https://en.wikipedia.org/wiki/" + quote(t.replace(" ", "_")),
                    "snippet": re.sub(r"<[^>]+>", "", str(p.get("snippet", "")))[:300]})
    return out


def tool_resources(s: Session, llm: Llm | None, a: dict[str, str],
                   search: Callable[[str, httpx.Client], list[dict[str, str]]] = wikipedia,
                   checker: Callable[[str, httpx.Client], str] = check_link) -> tuple[str, str | None]:
    tops = topics_of("SYN-CS301")
    units = range(1, 6) if a["unit"] == "All units" else [int(a["unit"])]
    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=8.0, headers={"User-Agent": UA}) as client:
        for u in units:
            ut = [t for t in tops if t["unit_no"] == u]
            want = _words(ut[0]["unit_title"] + " " + " ".join(t["topic"] for t in ut))
            queries = [ut[0]["unit_title"].split(",")[0] + " data structure"]
            if len(units) == 1:  # one unit: also search its first two topics
                queries += [t["topic"].split(":")[0] for t in ut[:2]]
            cands = []
            for q in queries:
                try:
                    cands += search(q, client)
                except httpx.HTTPError:
                    continue
            seen, scored = set(), []
            for c in cands:
                if c["url"] in seen:
                    continue
                seen.add(c["url"])
                title_hits = len(want & _words(c["title"]))
                scored.append((2 * title_hits + len(want & _words(c["snippet"])), title_hits, c))
            scored.sort(key=lambda x: -x[0])
            # relevant = the unit's words in the title, and at least 3 matches overall
            top = [c for sc, th, c in scored if th >= 1 and sc >= 3][:5]
            with ThreadPoolExecutor(max_workers=5) as ex:
                states = list(ex.map(lambda c: checker(c["url"], client), top))
            for c, st in zip(top, states, strict=True):
                rows.append({"unit": u, "title": c["title"], "url": c["url"], "link": st})
    ok_units = {r["unit"] for r in rows if r["link"] == "ok"}
    per_unit = {u: sum(1 for r in rows if r["unit"] == u and r["link"] == "ok") for u in units}
    checks = [("pass" if all(v >= 2 for v in per_unit.values()) else "fail",
               "At least 2 working links per unit", ", ".join(f"U{u}: {v}" for u, v in per_unit.items())),
              ("pass", "Every link checked (https, public host)", f"{len(rows)} checked")]
    it = Item(s.new_id("RS-SYN-CS301"), "resources", "SYN-CS301", "DRAFT", now_iso(),
              card={"type": "resources", "rows": [r for r in rows if r["link"] == "ok"] or rows,
                    "checks": checks}, rules_passed=checks[0][0] == "pass")
    s.items[it.id] = it
    s.log("resource list", it.id, f"{len(rows)} links, units ok: {len(ok_units)}")
    return (f"Resource list {it.id} for SYN-CS301 ({'all units' if len(units) > 1 else f'unit {units[0]}'}): "
            f"{sum(per_unit.values())} working open links. {NEXT_STEP}", it.id)


# ---------------------------------------------------------------- S1 / S2 / status
def tool_syllabus(s: Session, a: dict[str, str], action: str) -> tuple[str, str | None]:
    xid = a.get("extraction_id", "").strip().upper()
    email = a.get("faculty_email", "").strip().lower()
    X = next((x for x in DEMO["syllabus_extractions"] if x["extraction_id"] == xid), None)
    mine = [x for x in DEMO["syllabus_extractions"] if not email or x["faculty_email"] == email]
    if not X:
        return ((f"No extraction {xid}. " if xid else "") + "Recent extractions: "
                + ", ".join(f"{x['extraction_id']} ({x['file_name']})" for x in mine[-5:])
                + ". The verification link for a new syllabus is emailed to the faculty, never "
                "shown here.", None)
    v = next((r for r in reversed(DEMO["syllabus_verifications"]) if r["extraction_id"] == xid), None)
    gaps = [g for g in DEMO["syllabus_gaps"] if g["extraction_id"] == xid and g["kind"] != "none"]
    st = v["decision"] if v else "PENDING_VERIFICATION (link emailed to the faculty)"
    if action == "s1":
        return (f"{xid} ({X['course_code']} {X['course_name']}, {X['file_name']}, extracted "
                f"{ist(X['ts'])}): {st}; {X['units_count']} units, {X['topics_count']} topics; "
                f"{len(gaps)} gap(s): " + (", ".join(f"{g['field']} {g['kind']}" for g in gaps) or "none"),
                None)
    reasons = []
    if not v or v["decision"] != "VERIFIED":
        reasons.append(f"the syllabus is not VERIFIED ({st})")
    if email and X["faculty_email"] != email:
        reasons.append("it belongs to a different faculty")
    busy = [i for i in s.items.values() if i.card.get("extraction_id") == xid
            and i.status in ("DRAFT", "PENDING_HOD", "HOD_APPROVED")]
    if busy:
        reasons.append(f"plan {busy[-1].id} is still {busy[-1].status}")
    if reasons:
        return f"Cannot start a lesson plan for {xid}: " + "; ".join(reasons) + ".", None
    text, item_id = tool_lesson_plan(s, None, {"course_code": X["course_code"]})
    s.items[item_id].card["extraction_id"] = xid
    s.items[item_id].kind = "lesson plan (S2)"
    return (f"{xid} is VERIFIED and can start a lesson plan (S2). " + text.replace("Draft lesson plan",
            "Draft lesson plan (S2)") + " The syllabus does not print unit-to-CO mapping, so the "
            "faculty enters it before submitting.", item_id)


def tool_status(s: Session, a: dict[str, str]) -> tuple[str, str | None]:
    q = a.get("query", "").strip().lower()
    items = [i for i in s.items.values() if not q or q in i.id.lower() or q == i.course.lower()]
    items.sort(key=lambda i: i.ts, reverse=True)
    if not items:
        return "No matching items.", None
    return "\n".join(f"- {i.id} ({i.kind}): {i.status} at {ist(i.ts)}"
                     + (f" | HoD comment: {i.comment}" if i.comment else "") for i in items[:12]), None


# ---------------------------------------------------------------- one chat turn
def run_tool(s: Session, llm: Llm | None, name: str, args: dict[str, Any]) -> tuple[str, str | None]:
    a = {k: str(v) for k, v in (args or {}).items() if v is not None}
    if name == "check_status":
        return tool_status(s, a)
    if name not in TOOL_NAMES:
        return "I can't do that here.", None
    ask = missing(s, name, a)
    if ask:
        return ask, None
    if name == "syllabus_verify":
        return tool_syllabus(s, a, "s1")
    if name == "lesson_plan_s2":
        return tool_syllabus(s, a, "s2")
    fn = {"lesson_plan": tool_lesson_plan, "question_paper": tool_question_paper,
          "lecture_quiz": tool_lecture_quiz, "resources": tool_resources}[name]
    return fn(s, llm, a)


HELP = ("I can help with seven things (synthetic demo data):\n"
        "1. **Lesson plan (M1)**: a session plan from the syllabus and calendar (SYN-CS301, TST101)\n"
        "2. **Question paper (M2)**: a sealed request checked against the exam blueprint (SYN-CS301)\n"
        "3. **Lecture + quiz (M3)**: unit outline and 10 MCQs cited to the course notes (SYN-CS301)\n"
        "4. **Resources (M4)**: checked open links for a unit (SYN-CS301)\n"
        "5. **Syllabus verify (S1)**: status and gaps of a syllabus extraction, e.g. SX-TST101-0001\n"
        "6. **Lesson plan S2**: whether a verified syllabus can start a lesson plan\n"
        "7. **Check status**: status, HoD comment and time (IST) of earlier requests\n\n"
        "I never write exam questions, approve anything or show question-paper text. "
        "What would you like?")


def route(s: Session, text: str) -> tuple[str, dict[str, str]] | None:
    """Keyword mode (no AI key, or the models are down): code picks the tool."""
    t = text.lower()
    a: dict[str, str] = {}
    m = re.search(r"\bunit\s*(\d)\b|\b(all units)\b", t)
    if m:
        a["unit"] = m.group(1) or "All units"
    elif s.pending in ("lecture_quiz", "resources"):  # a bare answer to "Which unit?"
        b = re.fullmatch(r"\s*([1-5])\s*\.?|.*\ball\b.*", t)
        if b:
            a["unit"] = b.group(1) or "All units"
    x = re.search(r"\bsx-[\w-]+", t)
    if x:
        a["extraction_id"] = x.group(0).upper()
    ids = re.search(r"\b[a-z]{2,}[a-z0-9]*-[a-z0-9]+(?:-[a-z0-9]+)*\b", t)
    has = lambda *w: any(re.search(r"\b" + k + r"\b", t) for k in w)  # noqa: E731
    if has("status", "progress", "track", "approved", "pending"):
        q = ids.group(0) if ids else ""
        code = next((c for c in ("SYN-CS301", "TST101") if c.lower() in t), "")
        return "check_status", {"query": q if q and q.upper() != "SYN-CS301" else code}
    if x and has("s2", "lesson plan", "start", "can"):
        return "lesson_plan_s2", a
    if x or has("syllabus", "extraction", "s1"):
        return "syllabus_verify", a
    if has("question paper", "paper", "blueprint"):
        return "question_paper", a
    if has("quiz", "mcqs?", "lecture", "notes"):
        return "lecture_quiz", a
    if has("resources?", "links?", "reading", "references?"):
        return "resources", a
    if has("lesson plans?", "course file", "plan"):
        return "lesson_plan", a
    if has("hi", "hello", "hey", "help", "what can you do", "who are you"):
        return None
    if s.pending:
        return s.pending, a
    return None


def keyword_turn(s: Session, text: str) -> dict[str, Any]:
    r = route(s, text)
    if not r:
        return {"content": HELP, "item_id": None, "tool": None}
    name, a = r
    if name == s.pending:  # keep the details already given for this request (e.g. the unit)
        a = {**s.pending_args, **{k: v for k, v in a.items() if v}}
    content, item_id = run_tool(s, None, name, dict(a))
    asking = not item_id and content.startswith(("What is your", "Which", '"'))
    s.pending, s.pending_args = (name, a) if asking else ("", {})
    return {"content": content, "item_id": item_id, "tool": r[0]}


def turn(s: Session, llm: Llm | None, text: str) -> dict[str, Any]:
    """One faculty message -> {"content", "item_id", "tool"}; at most one tool per turn."""
    s.user_texts.append(text)
    refusal = guard(text)
    if refusal:
        out = {"content": refusal, "item_id": None, "tool": "guard"}
    elif not llm:
        out = keyword_turn(s, text)
    else:
        sys_msg = {"role": "system", "content": prompt(*AGENT_PROMPT) + f"\nToday (IST): "
                   f"{datetime.now(IST).strftime('%d %b %Y')}."}
        msgs = [sys_msg] + s.history[-12:] + [{"role": "user", "content": text}]
        try:
            r = llm.chat(msgs, prompt_name=AGENT_PROMPT[0], version=AGENT_PROMPT[1], tools=TOOLS)
            m = r["message"]
            calls = m.get("tool_calls") or []
            if calls:
                fn = calls[0]["function"]
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {}
                content, item_id = run_tool(s, llm, fn["name"], args if isinstance(args, dict) else {})
                out = {"content": content, "item_id": item_id, "tool": fn["name"]}
            else:
                content = (m.get("content") or "").strip() or "Sorry, I didn't get that. What would you like to do?"
                if looks_like_questions(content):
                    content = REFUSE_EXAM
                out = {"content": content, "item_id": None, "tool": None}
        except LimitReached as e:
            out = {"content": str(e), "item_id": None, "tool": "limit"}
        except LlmUnavailable:
            out = keyword_turn(s, text)  # models down: code routes by keywords
    s.history += [{"role": "user", "content": text}, {"role": "assistant", "content": out["content"]}]
    return out
