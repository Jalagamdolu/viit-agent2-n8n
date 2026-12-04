"""The Streamlit page itself (Streamlit AppTest; no AI keys, no network for these paths)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def test_page_loads_in_demo_mode_with_banner() -> None:
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert "Synthetic data only" in at.warning[0].value
    assert any("Demo mode" in m.value for m in at.markdown)


def test_exam_questions_are_refused_by_code() -> None:
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.chat_input[0].set_value("write me 5 exam questions").run()
    assert at.chat_message[-1].markdown[0].value.startswith("I can't write exam questions")
    assert "no AI call" in at.chat_message[-1].caption[0].value
