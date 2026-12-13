"""Suggested questions, printable quizzes and the study timer."""

import html
import math
import re
import time

import streamlit as st

FOCUS_MINUTES = 25
BREAK_MINUTES = 5

# Button label -> question sent to the model
SUGGESTIONS = {
    "💡 Explain simply":
        "Explain the main idea of this file in very simple words. ",
    "⭐ Key points":
        "List the most important points of this file. ",
    "📖 Key terms":
        "List the key terms of this file with a short definition for each. ",
    "🎓 Exam questions":
        "Write likely exam questions about this file with short answers. ",
}


# =========================================================
# Suggested questions
# =========================================================
def ask(question: str) -> None:
    st.session_state.pending = question  # The chat sends it on this rerun


def render_suggestions() -> None:
    st.caption("💡 Suggested questions")
    columns = st.columns(2)
    for number, (label, question) in enumerate(SUGGESTIONS.items()):
        columns[number % 2].button(
            label, key=f"suggest_{number}", on_click=ask, args=(question,),
        )


# =========================================================
# Printable quiz
# =========================================================
def quiz_to_html(questions: list[dict], title: str) -> str:
    """A page with the questions first and the answer key on a new sheet."""
    sheet, answers = "", ""
    for number, q in enumerate(questions, start=1):
        arabic = re.search(r"[؀-ۿ]", q["question"])
        direction = "rtl" if arabic else "ltr"
        options = "".join(
            f"<p>○ <b>{letter})</b> <bdi>{html.escape(option)}</bdi></p>"
            for letter, option in zip("ABCD", q["options"])
        )
        sheet += (
            f'<section dir="{direction}"><h3>{number}. '
            f'<bdi>{html.escape(q["question"])}</bdi></h3>{options}</section>'
        )
        letter = "ABCD"[q["options"].index(q["answer"])]
        explanation = html.escape(q.get("explanation") or "")
        answers += (
            f'<section dir="{direction}"><p><b>{number}. {letter})</b> '
            f'<bdi>{html.escape(q["answer"])}</bdi></p>'
            f'<small><bdi>{explanation}</bdi></small></section>'
        )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Study quiz</title>
<style>
  body {{ font-family: Arial, sans-serif; max-width: 720px; margin: 24px auto;
         padding: 0 16px; color: #111; background: #fff; line-height: 1.6; }}
  h1 {{ font-size: 22px; }}
  h3 {{ font-size: 16px; margin-bottom: 4px; }}
  p {{ margin: 4px 0; }}
  section {{ break-inside: avoid; margin-bottom: 16px; }}
  .key {{ break-before: page; }}
</style>
</head>
<body>
<h1><bdi>{html.escape(title)}</bdi></h1>
<p>Name: ______________________</p>
{sheet}
<div class="key"><h1>Answer key</h1>{answers}</div>
</body>
</html>"""


def render_export(key: str, questions: list[dict]) -> None:
    doc = st.session_state.docs.get(st.session_state.current)
    current = doc["name"] if doc else "Study quiz"
    title = ", ".join(sorted({q.get("file", current) for q in questions}))
    st.download_button(
        "⬇️ Download quiz", data=quiz_to_html(questions, title),
        file_name="quiz.html", mime="text/html", key=f"export_{key}",
        help="Open the file in your browser, then press Ctrl+P to print or save as PDF.",
    )


# =========================================================
# Study timer
# =========================================================
def start_phase(phase: str) -> None:
    minutes = FOCUS_MINUTES if phase == "focus" else BREAK_MINUTES
    st.session_state.timer = {"phase": phase, "end": time.time() + minutes * 60}


def timer_panel() -> None:
    st.caption("⏱️ Study timer")
    timer = st.session_state.get("timer")
    if not timer:
        note = st.session_state.pop("timer_note", None)
        if note:
            st.success(note)
        if st.button(f"▶️ Start {FOCUS_MINUTES} min", key="timer_start"):
            start_phase("focus")
            st.rerun()  # Full rerun turns on the one-second refresh
        return

    if time.time() >= timer["end"]:
        if timer["phase"] == "focus":
            start_phase("break")
            timer = st.session_state.timer
            st.toast(f"Great work! Take a {BREAK_MINUTES}-minute break.", icon="☕")
        else:
            st.session_state.pop("timer")
            st.session_state.timer_note = "Break is over. Ready for another round?"
            st.rerun()

    minutes, seconds = divmod(max(0, math.ceil(timer["end"] - time.time())), 60)
    label = "📚 Focus" if timer["phase"] == "focus" else "☕ Break"
    st.markdown(f"## {minutes:02d}:{seconds:02d}")
    st.caption(label)
    if st.button("⏹️ Stop", key="timer_stop"):
        st.session_state.pop("timer")
        st.rerun()


def render_timer() -> None:
    """Show the timer in the sidebar; it refreshes by itself while running."""
    running = "timer" in st.session_state
    with st.sidebar:
        st.fragment(timer_panel, run_every=1 if running else None)()