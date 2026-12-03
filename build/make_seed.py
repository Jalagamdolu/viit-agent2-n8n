"""Generate SYNTHETIC seed data for the no-code build (not VIIT data).

Writes data/seed/*.csv. Every VIIT-specific detail here is a placeholder: TODO(VIIT).
Run: python build/make_seed.py
"""

import csv
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "seed"
OUT.mkdir(parents=True, exist_ok=True)

COURSE = "SYN-CS301"


def write(name: str, header: list[str], rows: list[list[object]]) -> None:
    with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


# ---- config (key/value) -------------------------------------------------------------
write(
    "config",
    ["key", "value", "note"],
    [
        ["hod_email", "SET_ME", "HoD approval mails go here (demo: your own address)"],
        ["hod_name", "Dr. Synthetic HoD", "synthetic"],
        ["department", "CSE", "synthetic"],
        ["academic_year", "2026-27", "synthetic"],
        ["institution", "VIIT (synthetic demo data)", "TODO(VIIT): real header text"],
        ["gemini_model_primary", "gemini-3.5-flash-lite", "free tier"],
        ["gemini_model_secondary", "gemini-3.1-flash-lite", "free tier, separate quota"],
        ["groq_model", "openai/gpt-oss-120b", "fallback"],
    ],
)

# ---- course ---------------------------------------------------------------------------
write(
    "courses",
    ["course_code", "course_name", "department", "semester", "section", "faculty_name",
     "faculty_email", "lecture_hours", "credits", "class_days"],
    [[COURSE, "Data Structures (synthetic)", "CSE", "III", "A", "Synthetic Faculty",
      "faculty@example.edu", 45, 3, "Mon,Tue,Wed,Fri"],
     ["TST101", "Data Structures (Synthetic)", "CSE", "III", "B", "Synthetic Faculty",
      "faculty@example.edu", 45, 3, "Mon,Tue,Thu,Fri"]],  # syllabus comes only from its PDF
)

# ---- syllabus: unit -> topics with hours ------------------------------------------------
UNITS = [
    (1, "Introduction, Arrays and Linked Lists", "CO1", [
        ("Algorithm analysis and asymptotic notation", 2), ("Arrays as an ADT", 1),
        ("Singly linked lists: insert, delete, search", 3),
        ("Doubly and circular linked lists", 2), ("Applications: polynomial addition", 1)]),
    (2, "Stacks and Queues", "CO2", [
        ("Stack ADT: array and linked implementations", 2),
        ("Infix to postfix conversion", 2), ("Postfix evaluation", 1),
        ("Queue ADT and circular queue", 2), ("Deque and priority queue", 2)]),
    (3, "Trees", "CO3", [
        ("Tree terminology and binary trees", 1), ("Binary tree traversals", 2),
        ("Binary search tree operations", 2), ("AVL trees and rotations", 2),
        ("Binary heaps", 2)]),
    (4, "Graphs", "CO4", [
        ("Graph terminology and representations", 1), ("Breadth-first search", 2),
        ("Depth-first search", 2), ("Minimum spanning trees: Prim and Kruskal", 2),
        ("Dijkstra shortest path", 2)]),
    (5, "Searching, Sorting and Hashing", "CO5", [
        ("Linear and binary search", 1), ("Elementary sorts: bubble, selection, insertion", 2),
        ("Merge sort and quick sort", 3), ("Heap sort", 1),
        ("Hashing and collision resolution", 2)]),
]
rows = []
for u, title, co, topics in UNITS:
    for i, (t, h) in enumerate(topics, 1):
        rows.append([COURSE, u, title, i, t, h, co])
write("syllabus", ["course_code", "unit_no", "unit_title", "topic_no", "topic", "hours", "co"],
      rows)

# ---- course outcomes / program outcomes -----------------------------------------------
write("course_outcomes", ["course_code", "co_id", "statement", "bloom"], [
    [COURSE, "CO1", "Analyse algorithm complexity and implement linked lists", "L3"],
    [COURSE, "CO2", "Apply stacks and queues to expression and scheduling problems", "L3"],
    [COURSE, "CO3", "Construct and traverse binary trees, BSTs, AVL trees and heaps", "L3"],
    [COURSE, "CO4", "Apply graph traversal, MST and shortest-path algorithms", "L3"],
    [COURSE, "CO5", "Compare searching, sorting and hashing techniques", "L4"],
])
# Generic outcome labels (paraphrased graduate attributes). TODO(VIIT): real PO/PSO list.
POS = ["Engineering knowledge", "Problem analysis", "Design of solutions",
       "Investigation of complex problems", "Modern tool usage", "Engineer and society",
       "Environment and sustainability", "Ethics", "Individual and team work", "Communication",
       "Project management and finance", "Life-long learning"]
write("program_outcomes", ["po_id", "statement"],
      [[f"PO{i}", s] for i, s in enumerate(POS, 1)])

# ---- academic calendar (synthetic) -----------------------------------------------------
HOLIDAYS = {
    dt.date(2027, 1, 14): "Holiday (synthetic)",
    dt.date(2027, 1, 15): "Holiday (synthetic)",
    dt.date(2027, 1, 26): "Republic Day",
    dt.date(2027, 3, 8): "Holiday (synthetic)",
    dt.date(2027, 3, 22): "Holiday (synthetic)",
}
MID1 = (dt.date(2027, 2, 22), dt.date(2027, 2, 26))
MID2 = (dt.date(2027, 4, 19), dt.date(2027, 4, 23))
d, end = dt.date(2027, 1, 4), dt.date(2027, 4, 23)
cal = []
while d <= end:
    if d.weekday() < 6:  # Mon-Sat working days
        if d in HOLIDAYS:
            kind, note = "holiday", HOLIDAYS[d]
        elif MID1[0] <= d <= MID1[1]:
            kind, note = "exam", "Mid-1 (synthetic)"
        elif MID2[0] <= d <= MID2[1]:
            kind, note = "exam", "Mid-2 (synthetic)"
        else:
            kind, note = "teaching", ""
        cal.append([d.isoformat(), d.strftime("%a"), kind, note])
    d += dt.timedelta(days=1)
write("calendar", ["date", "day", "type", "note"], cal)

# ---- exam blueprint (synthetic; TODO(VIIT): real blueprint) ----------------------------
bp = []
for i in range(10):  # Part A: 10 x 2 marks, two per unit, compulsory
    unit = i // 2 + 1
    bp.append(["A", f"A{i + 1}", "", 2, "L1" if i % 2 == 0 else "L2", f"CO{unit}", unit])
for u in range(1, 6):  # Part B: either/or per unit, 10 marks
    for alt in ("a", "b"):
        bp.append(["B", f"B{u}{alt}", f"B{u}", 10, "L3" if alt == "a" else ("L4" if u in (3, 5)
                   else "L2"), f"CO{u}", u])
write("blueprint", ["part", "slot", "choice_group", "marks", "bloom", "co", "unit"], bp)
print("seed written to", OUT)
