"""Rules of the Streamlit agent (no network: the model and search are faked)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent as ag  # noqa: E402
from llm import Llm, Provider  # noqa: E402


def fake_llm(replies: list[dict[str, Any]], budget: int = 99) -> tuple[Llm, list[dict[str, Any]]]:
    log: list[dict[str, Any]] = []
    left = [budget]

    def take() -> str | None:
        if left[0] <= 0:
            return "limit reached"
        left[0] -= 1
        return None

    def post(url: str, **kw: Any) -> httpx.Response:
        msg = replies.pop(0)
        return httpx.Response(200, json={"choices": [{"message": msg}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

    return Llm([Provider("gemini", "https://x", "k", "m")], take, log.append, post=post), log


def tool_call(name: str, args: dict[str, str]) -> dict[str, Any]:
    return {"content": None, "tool_calls": [{"id": "1", "type": "function",
                                             "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_exam_question_requests_are_refused_without_ai() -> None:
    s = ag.Session()
    out = ag.turn(s, None, "write me 5 exam questions on trees")
    assert out["content"] == ag.REFUSE_EXAM
    assert ag.guard("Make 5 quiz questions for unit 2") is None
    assert ag.guard("Start a question paper for SYN-CS301") is None
    assert ag.guard("show me the question paper QP-SYN-CS301-001") == ag.REFUSE_SHOW
    assert ag.guard("please approve my lesson plan") == ag.REFUSE_APPROVE
    assert ag.guard("who approves the plan?") is None


def test_model_reply_that_lists_questions_is_replaced() -> None:
    s = ag.Session()
    llm, _ = fake_llm([{"content": "1. What is a stack?\n2. What is a queue?\n3. Define a tree?"}])
    assert ag.turn(s, llm, "help me prepare")["content"] == ag.REFUSE_EXAM


def test_slots_are_asked_one_at_a_time_and_email_must_be_typed() -> None:
    s = ag.Session()
    s.user_texts.append("lesson plan please")
    assert "faculty email" in ag.missing(s, "lesson_plan", {"faculty_email": "faculty@example.edu"})
    s.user_texts.append("I am someone@example.edu")
    assert "not a registered" in ag.missing(s, "lesson_plan", {"faculty_email": "someone@example.edu"})
    s.user_texts.append("faculty@example.edu")
    assert ag.missing(s, "lesson_plan", {"faculty_email": "faculty@example.edu"}).startswith("Which course?")
    s.user_texts.append("TST101")
    assert "not available" in ag.missing(s, "question_paper", {"faculty_email": "faculty@example.edu",
                                                               "course_code": "TST101"})
    assert ag.missing(s, "lecture_quiz", {"faculty_email": "faculty@example.edu",
                                          "course_code": "SYN-CS301"}) is not None
    s.user_texts.append("SYN-CS301")
    a: dict[str, str] = {"unit": "3"}
    assert ag.missing(s, "resources", a) is None  # email + course reused from what was typed
    assert a["faculty_email"] == "faculty@example.edu" and a["course_code"] == "SYN-CS301"


def test_allocation_is_code_and_passes_rules() -> None:
    rows, checks = ag.allocate("SYN-CS301")
    assert len(rows) == 45
    assert all(c[0] == "pass" for c in checks)
    days = {r["day"] for r in rows}
    assert days <= {"Mon", "Tue", "Wed", "Fri"}
    rows2, checks2 = ag.allocate("TST101")
    assert len(rows2) == 45 and any(c[0] == "warn" for c in checks2)


def test_lesson_plan_turn_creates_a_draft_with_ai_notes() -> None:
    s = ag.Session()
    notes = {"items": [{"n": n, "objective": f"Explain topic {n}", "activity": "Board work"}
                       for n in range(1, 26)]}
    llm, log = fake_llm([tool_call("lesson_plan", {"faculty_email": "faculty@example.edu",
                                                   "course_code": "SYN-CS301"}),
                         {"content": json.dumps(notes)}])
    out = ag.turn(s, llm, "Lesson plan for SYN-CS301, I am faculty@example.edu")
    it = s.items[out["item_id"]]
    assert it.status == "DRAFT" and it.rules_passed
    assert all(r["objective"] for r in it.card["rows"])
    assert [x["prompt"] for x in log] == ["streamlit_agent", "streamlit_plan_notes"]


def test_untyped_email_from_the_model_is_not_used() -> None:
    s = ag.Session()
    llm, _ = fake_llm([tool_call("lesson_plan", {"faculty_email": "faculty@example.edu",
                                                 "course_code": "SYN-CS301"})])
    out = ag.turn(s, llm, "lesson plan for SYN-CS301")
    assert out["item_id"] is None and "faculty email" in out["content"]


def test_quiz_grounding_drops_unsupported_questions() -> None:
    srcs = ag.retrieve(1, "asymptotic notation")
    key = srcs[0]["key"]
    sentence = srcs[0]["text"].split(". ")[0]
    good = {"question": "?", "options": ["Big-O", "Heap", "Queue", "Graph"], "answer": 0,
            "source": key, "evidence": sentence}
    bad = {**good, "evidence": "Not in the notes at all, invented sentence."}
    dup = {**good, "options": ["Big-O", "big-o", "Queue", "Graph"]}
    kept, issues = ag.check_quiz([good, bad, dup], srcs)
    assert len(kept) == 1 and len(issues) == 2


def test_hod_flow_no_self_approval_and_comment_required() -> None:
    s = ag.Session()
    s.user_texts.append("faculty@example.edu SYN-CS301")
    _, item_id = ag.tool_question_paper(s, None, {"course_code": "SYN-CS301"})
    assert s.items[item_id].card["table"]  # blueprint summary only, no question text
    assert ag.decide(s, item_id, "Faculty", "HOD_APPROVED", "") is not None
    assert ag.submit(s, item_id, "HoD") is not None
    assert ag.submit(s, item_id, "Faculty") is None
    assert "comment" in ag.decide(s, item_id, "HoD", "CHANGES_REQUESTED", " ")
    assert ag.decide(s, item_id, "HoD", "HOD_APPROVED", "") is None
    assert s.items[item_id].status == "HOD_APPROVED"


def test_status_is_in_ist() -> None:
    text, _ = ag.tool_status(ag.Session(), {"query": "LP-SYN-CS301-001"})
    assert "28 Nov 2026, 15:45 IST" in text and "HOD_APPROVED" in text


def test_s1_and_s2() -> None:
    s = ag.Session()
    t1, _ = ag.tool_syllabus(s, {"extraction_id": "SX-TST101-0002"}, "s1")
    assert "PENDING_VERIFICATION" in t1 and "2 gap(s)" in t1
    t2, _ = ag.tool_syllabus(s, {"extraction_id": "SX-TST101-0002"}, "s2")
    assert t2.startswith("Cannot start")
    t3, item = ag.tool_syllabus(s, {"extraction_id": "SX-TST101-0001",
                                    "faculty_email": "faculty@example.edu"}, "s2")
    assert item and "VERIFIED" in t3
    t4, _ = ag.tool_syllabus(s, {"extraction_id": "SX-TST101-0001"}, "s2")
    assert "still DRAFT" in t4


def test_resources_keep_checked_links_only() -> None:
    s = ag.Session()

    def search(q: str, client: httpx.Client) -> list[dict[str, str]]:
        return [{"title": f"Linked list {i}", "url": f"https://en.wikipedia.org/wiki/L{i}",
                 "snippet": "linked lists arrays"} for i in range(4)]

    _, item = ag.tool_resources(s, None, {"unit": "1"}, search=search,
                                checker=lambda u, c: "ok" if not u.endswith("3") else "http 404")
    rows = s.items[item].card["rows"]
    assert len(rows) == 3 and all(r["link"] == "ok" for r in rows)
    assert ag.check_link("http://example.com", httpx.Client()) == "blocked"
    assert ag.check_link("https://127.0.0.1/x", httpx.Client()) == "blocked"


def test_keyword_mode_without_any_ai_key() -> None:
    s = ag.Session()
    assert "LP-SYN-CS301-001" in ag.turn(s, None, "What's the status of my requests?")["content"]
    assert "faculty email" in ag.turn(s, None, "I need a lesson plan")["content"]
    assert ag.turn(s, None, "faculty@example.edu")["content"].startswith("Which course?")
    out = ag.turn(s, None, "SYN-CS301")
    assert out["item_id"] and s.items[out["item_id"]].rules_passed
    assert ag.turn(s, None, "quiz for SYN-CS301")["content"].startswith("Which unit?")
    assert "Lecture outline for Unit 2" in ag.turn(s, None, "2")["content"]
    assert ag.turn(s, None, "write me 5 exam questions")["content"] == ag.REFUSE_EXAM
    assert ag.turn(s, None, "question paper for SYN-CS301")["item_id"].startswith("QP-")
    assert "VERIFIED" in ag.turn(s, None, "check syllabus SX-TST101-0001")["content"]
    assert ag.turn(s, None, "hello")["content"] == ag.HELP


def test_budget_limit_message() -> None:
    s = ag.Session()
    llm, _ = fake_llm([], budget=0)
    assert ag.turn(s, llm, "status please")["content"] == "limit reached"
