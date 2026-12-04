"""VIIT Agent: Streamlit chat (hybrid).

Live n8n mode: when the N8N_CHAT_WEBHOOK secret is set and reachable, messages go to the real n8n
"VIIT Agent". Otherwise (or if a call fails) the Python agent in agent.py answers with the same
seven tools and rules. Synthetic data only. Run: streamlit run streamlit_app/app.py"""

from __future__ import annotations

import base64
import os
import threading
import uuid
from datetime import datetime
from typing import Any

import httpx
import pandas as pd
import streamlit as st

import agent as ag
from canvas import canvas_svg
from llm import IST, ROOT, Llm, providers

SESSION_LIMIT, DAILY_LIMIT = 10, 100
LIVE_BADGE, DEMO_BADGE = "Answered by the live n8n agent", "Demo mode"
GUARD_BADGE = "Refused by the app's rule check (no AI call)"
STATUS_COLOR = {"DRAFT": "gray", "PENDING_HOD": "orange", "HOD_APPROVED": "green",
                "CHANGES_REQUESTED": "orange", "REJECTED": "red", "VERIFIED": "green"}

st.set_page_config(page_title="VIIT Agent", page_icon="🎓", layout="wide")


def secret(name: str) -> str:
    try:
        v = st.secrets.get(name, "")
    except Exception:  # no secrets file on a local run
        v = ""
    return str(v or os.environ.get(name, "")).strip()


class DailyBudget:
    """AI calls per IST day for the whole app (all visitors)."""

    def __init__(self, limit: int) -> None:
        self.limit, self.day, self.used, self.lock = limit, "", 0, threading.Lock()

    def take(self) -> bool:
        with self.lock:
            today = datetime.now(IST).date().isoformat()
            if self.day != today:
                self.day, self.used = today, 0
            if self.used >= self.limit:
                return False
            self.used += 1
            return True

    def left(self) -> int:
        with self.lock:
            return self.limit - (self.used if self.day == datetime.now(IST).date().isoformat() else 0)


@st.cache_resource
def daily() -> DailyBudget:
    return DailyBudget(DAILY_LIMIT)


@st.cache_data(ttl=60, show_spinner=False)
def n8n_reachable(url: str) -> bool:
    if not url.startswith("https://"):
        return False
    try:
        return httpx.get(url, timeout=6.0, follow_redirects=True).status_code == 200
    except httpx.HTTPError:
        return False


def ask_n8n(url: str, session_id: str, text: str) -> str:
    r = httpx.post(url, json={"action": "sendMessage", "sessionId": session_id, "chatInput": text},
                   timeout=90.0)
    r.raise_for_status()
    out = r.json()
    reply = out.get("output") or out.get("text") if isinstance(out, dict) else None
    if not reply:
        raise ValueError("empty reply")
    return str(reply)


# ---------------------------------------------------------------- session
S = st.session_state
if "sess" not in S:
    S.sess, S.msgs, S.calls, S.llm_log = ag.Session(), [], 0, []
    S.sid = "st-" + uuid.uuid4().hex[:12]
if "flash" not in S:
    S.flash = {}


def take() -> str | None:
    if S.calls >= SESSION_LIMIT:
        return (f"You have used this session's {SESSION_LIMIT} requests (a demo limit that keeps "
                "it free for everyone). Click **New chat** in the sidebar to start a new session, "
                "or try again later.")
    if not daily().take():
        return (f"This public demo has reached its limit of {DAILY_LIMIT} requests for today. "
                "Please try again tomorrow (the limit resets at midnight IST).")
    S.calls += 1
    return None


def llm() -> Llm | None:
    provs = providers(secret("GEMINI_API_KEY"), secret("GROQ_API_KEY"))
    return Llm(provs, take, S.llm_log.append) if provs else None


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.subheader("Demo controls")
    role = st.radio("Act as", ["Faculty", "HoD"], horizontal=True,
                    help="Faculty drafts and submits; the HoD approves or requests changes. "
                         "Nobody approves their own work.")
    st.caption("Faculty: faculty@example.edu · HoD: simulated")
    if not (secret("GEMINI_API_KEY") or secret("GROQ_API_KEY")):
        st.caption("AI model: off (no key set). Code picks the tool from keywords; the rules, "
                   "checks and approvals are the same.")
    st.metric("Requests left (this session)", SESSION_LIMIT - S.calls,
              help="Each AI call counts; with no AI key, each message that runs a tool counts. "
                   "Refusals are free.")
    st.caption(f"Today, whole app: {daily().left()} of {DAILY_LIMIT} left")
    if st.button("New chat"):
        for k in ("sess", "msgs", "calls", "llm_log", "sid"):
            S.pop(k, None)
        st.rerun()
    # plain if/else: a bare conditional expression would be echoed by Streamlit "magic" (st.help)
    with st.expander("AI call log (no text)"):
        if S.llm_log:
            st.dataframe(pd.DataFrame(S.llm_log), hide_index=True)
        else:
            st.caption("No calls yet.")
    with st.expander("Audit log"):
        if S.sess.audit:
            st.dataframe(pd.DataFrame(S.sess.audit), hide_index=True)
        else:
            st.caption("Nothing yet.")

# ---------------------------------------------------------------- header
st.title("VIIT Agent")
st.caption("Academic content assistant for faculty: AI drafts, code checks the rules, the HoD approves.")
st.warning("**Synthetic data only.** Demo faculty email: `faculty@example.edu`. Courses: "
           "SYN-CS301 (all modules), TST101 (lesson plans).", icon="🧪")

hook = secret("N8N_CHAT_WEBHOOK")
live = bool(hook) and n8n_reachable(hook)
st.markdown(f":{'green' if live else 'blue'}-badge[{LIVE_BADGE if live else DEMO_BADGE}]")

with st.expander("How this maps to the n8n workflow"):
    png = ROOT / "docs" / "img" / "agent-canvas.png"
    if png.exists():
        st.image(str(png), caption="n8n canvas: VIIT Agent")
    else:
        svg = base64.b64encode(canvas_svg().encode()).decode()
        st.markdown('<div style="overflow-x:auto;background:#fff;border:1px solid #ddd;'
                    'border-radius:8px"><img alt="n8n VIIT Agent canvas" style="max-width:none;'
                    f'width:1400px" src="data:image/svg+xml;base64,{svg}"></div>',
                    unsafe_allow_html=True)
        st.caption("Scroll sideways to see the whole canvas.")
        st.caption("The n8n “VIIT Agent” canvas, drawn from workflows/agent.json in this repository "
                   "(chat trigger → daily limit → AI Agent with Gemini, Groq fallback, memory and "
                   "7 workflow tools → log → reply).")
    st.dataframe(pd.DataFrame([{"n8n tool node": n8n, "n8n sub-workflow": sub, "Python tool here": py}
                               for py, (n8n, sub) in ag.TOOL_NAMES.items()]), hide_index=True)
    st.caption("Same rules in both: the model picks a tool and passes only what the faculty typed; "
               "code checks the faculty directory, course and unit, asks for one missing detail at "
               "a time, does all maths and owns every status change. No exam questions, no "
               "approvals, no question-paper text in chat.")


# ---------------------------------------------------------------- cards
def checks_view(checks: list[Any]) -> None:
    icon = {"pass": "✅", "warn": "⚠️", "fail": "❌"}
    st.markdown("**Rule checks (code, not AI)**\n\n" + "\n".join(
        f"- {icon[c[0]]} {c[1]}: {c[2]}" for c in checks))


def card(item_id: str, key: str) -> None:
    it = S.sess.items.get(item_id)
    if not it:
        return
    c = it.card
    with st.container(border=True):
        st.markdown(f"**{it.id}** · {it.kind} · :{STATUS_COLOR.get(it.status, 'gray')}-badge[{it.status}]"
                    + (f" · HoD: _{it.comment}_" if it.comment else ""))
        if c.get("type") == "lesson_plan":
            df = pd.DataFrame(c["rows"]).drop(columns=["topic_no"])
            st.dataframe(df, hide_index=True, height=260)
        elif c.get("type") == "question_paper":
            st.dataframe(pd.DataFrame(c["table"]), hide_index=True, height=260)
            st.caption("Bloom's levels across slots: " + ", ".join(f"{k}: {v}" for k, v in c["bloom"].items())
                       + ". 🔒 Question text is sealed: drafted and stored only in the restricted module.")
        elif c.get("type") == "quiz":
            st.caption("Lecture outline (Unit notes): " + " · ".join(c["outline"]))
            src = {s["key"]: s for s in c["sources"]}
            for n, q in enumerate(c["questions"], 1):
                st.markdown(f"**Q{n}. {q['question']}**" + (" _(code)_" if q.get("by") == "code" else ""))
                st.markdown("\n".join(f"{'abcd'[i]}) {o}" for i, o in enumerate(q["options"])))
                s = src[q["source"]]
                st.caption(f"Source [{q['source']}] {s['file']} › {s['heading']}: “{q['evidence']}”")
            if c["questions"]:
                with st.expander("Answer key (faculty)"):
                    st.write(", ".join(f"Q{n}: {'abcd'[q['answer']]}" for n, q in enumerate(c["questions"], 1)))
        elif c.get("type") == "resources":
            st.dataframe(pd.DataFrame(c["rows"]), hide_index=True,
                         column_config={"url": st.column_config.LinkColumn("url")})
        if c.get("checks"):
            checks_view(c["checks"])
        if it.created_by == "seed":
            return
        if role == "Faculty" and it.status in ("DRAFT", "CHANGES_REQUESTED"):
            if st.button("Submit to HoD", key=f"sub-{key}", disabled=not it.rules_passed):
                err = ag.submit(S.sess, it.id, role)
                if err:
                    st.error(err)
                else:
                    st.rerun()
            if not it.rules_passed:
                st.caption("Fix the failed rule checks first (ask again for a new draft).")
        elif role == "HoD" and it.status == "PENDING_HOD":
            note = st.text_input("HoD comment (required to request changes or reject)", key=f"note-{key}")
            a, b, r = st.columns(3)
            for col, label, dec, kind in ((a, "Approve", "HOD_APPROVED", "primary"),
                                          (b, "Request changes", "CHANGES_REQUESTED", "secondary"),
                                          (r, "Reject", "REJECTED", "secondary")):
                if col.button(label, key=f"{dec}-{key}", type=kind):  # type: ignore[arg-type]
                    err = ag.decide(S.sess, it.id, role, dec, note)
                    if err:
                        S.flash[it.id] = err
                    st.rerun()
            if S.flash.get(it.id):
                st.error(S.flash.pop(it.id))
        elif it.status == "PENDING_HOD":
            st.caption("Waiting for the HoD. Switch “Act as” to HoD in the sidebar to simulate the review.")
        if it.status == "HOD_APPROVED":
            name, data, mime = download(it)
            st.download_button(f"Download {name}", data, file_name=name, mime=mime, key=f"dl-{key}")
        elif it.status in ("DRAFT", "PENDING_HOD", "CHANGES_REQUESTED"):
            st.caption("Download unlocks after HoD approval.")


def download(it: ag.Item) -> tuple[str, bytes, str]:
    """Approved items only. A question paper download is its slot plan: the text stays sealed."""
    c = it.card
    if c.get("type") in ("lesson_plan", "question_paper", "resources"):
        rows = c["table"] if c["type"] == "question_paper" else c["rows"]
        df = pd.DataFrame(rows).drop(columns=["topic_no"], errors="ignore")
        suffix = "-slot-plan" if c["type"] == "question_paper" else ""
        return f"{it.id}{suffix}.csv", df.to_csv(index=False).encode("utf-8"), "text/csv"
    src = {s["key"]: s for s in c.get("sources", [])}
    lines = [f"# {it.id}: Unit quiz (synthetic, HoD approved)", ""]
    for n, q in enumerate(c.get("questions", []), 1):
        lines += [f"**Q{n}.** {q['question']}"] + [f"- {'abcd'[i]}) {o}" for i, o in enumerate(q["options"])]
        s = src.get(q["source"], {})
        lines += [f"  _Source: {s.get('file', '')} > {s.get('heading', '')}_", ""]
    lines += ["## Answer key", ", ".join(f"Q{n}: {'abcd'[q['answer']]}"
                                          for n, q in enumerate(c.get("questions", []), 1))]
    return f"{it.id}.md", "\n".join(lines).encode("utf-8"), "text/markdown"


# ---------------------------------------------------------------- chat
if not S.msgs:
    with st.chat_message("assistant"):
        st.markdown("Hi! I'm the VIIT Academic Content assistant (synthetic demo). I can start a "
                    "**lesson plan**, a **question paper** request, **lecture material + quiz** or a "
                    "**resource** search, check a **syllabus** (S1/S2) or the **status** of earlier "
                    "requests.\n\nTry: *What's the status of my requests?* · *Lesson plan for "
                    "SYN-CS301, I'm faculty@example.edu* · *Quiz on unit 2 for SYN-CS301*")

for n, m in enumerate(S.msgs):
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("badge"):
            st.caption(m["badge"])
        if m.get("item_id"):
            card(m["item_id"], str(n))

text = st.chat_input("e.g. What's the status of LP-SYN-CS301-001?")
if text:
    text = text.strip()[:2000]
    S.msgs.append({"role": "user", "content": text})
    with st.chat_message("user"):
        st.markdown(text)
    with st.chat_message("assistant"), st.spinner("Working…"):
        reply: dict[str, Any] | None = None
        refusal = ag.guard(text)  # same code check in both modes, before any model sees it
        model = llm()
        if refusal:
            reply = {"content": refusal, "item_id": None, "badge": GUARD_BADGE}
            S.sess.user_texts.append(text)
            S.sess.history += [{"role": "user", "content": text}, {"role": "assistant", "content": refusal}]
        elif live:
            refused = take()
            if refused:
                reply = {"content": refused, "item_id": None, "badge": LIVE_BADGE}
            else:
                try:
                    reply = {"content": ask_n8n(hook, S.sid, text), "item_id": None, "badge": LIVE_BADGE}
                    S.sess.user_texts.append(text)
                    S.sess.history += [{"role": "user", "content": text},
                                       {"role": "assistant", "content": reply["content"]}]
                except (httpx.HTTPError, ValueError):
                    n8n_reachable.clear()
                    S.calls -= 1  # the call failed; the Python agent takes over below
        if reply is None:
            refused = None if model else take()  # no AI key: each message counts as one request
            if refused:
                reply = {"content": refused, "item_id": None, "badge": DEMO_BADGE}
            else:
                out = ag.turn(S.sess, model, text)
                reply = {"content": out["content"], "item_id": out["item_id"], "badge": DEMO_BADGE}
    S.msgs.append({"role": "assistant", **reply})
    st.rerun()
