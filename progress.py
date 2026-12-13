"""My progress: save quiz results and review weak questions."""

import html
import json
import os
import random
import threading
import time
from pathlib import Path

import streamlit as st

import ui

DATA_PATH = Path(__file__).with_name("progress.json")
MAX_ATTEMPTS = 200   # Oldest results are dropped after this
REVIEW_SIZE = 10     # Questions in one practice round
LOCK = threading.Lock()  # One write at a time


# =========================================================
# Saving and loading
# =========================================================
def load_attempts() -> list[dict]:
    """Read the saved results; a damaged file is set aside, not deleted."""
    try:
        return json.loads(DATA_PATH.read_text(encoding="utf-8"))["attempts"]
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError):
        os.replace(DATA_PATH, DATA_PATH.with_name(f"progress_broken_{int(time.time())}.json"))
        return []


def write_attempts(attempts: list[dict]) -> None:
    temporary = DATA_PATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"attempts": attempts}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    os.replace(temporary, DATA_PATH)  # Never leaves a half-written file


def save_result(questions: list[dict], answers: list[str], confidence: list[str]) -> None:
    """Store one finished quiz."""
    doc = st.session_state.docs.get(st.session_state.current)
    current_file = doc["name"] if doc else "Unknown file"
    results = [
        {
            # Practice questions remember which file they came from
            "file": q.get("file", current_file),
            "question": q["question"],
            "options": q["options"],
            "answer": q["answer"],
            "explanation": q["explanation"],
            "correct": chosen == q["answer"],
            "confidence": sure,
        }
        for q, chosen, sure in zip(questions, answers, confidence)
    ]
    try:
        with LOCK:
            attempts = load_attempts()
            attempts.append({"time": time.time(), "results": results})
            write_attempts(attempts[-MAX_ATTEMPTS:])
    except OSError as error:
        st.toast(f"Could not save your progress: {error}", icon="⚠️")


def clear_progress() -> None:
    with LOCK:
        DATA_PATH.unlink(missing_ok=True)
    st.session_state.pop("review", None)


# =========================================================
# Calculations
# =========================================================
def weak_questions(attempts: list[dict]) -> list[dict]:
    """Questions whose latest answer was wrong, confident mistakes first."""
    latest = {}
    for attempt in attempts:  # Oldest first, so newer answers win
        for result in attempt["results"]:
            key = (result["file"], " ".join(result["question"].lower().split()))
            latest.pop(key, None)  # Move to the end: newest last
            latest[key] = result
    wrong = [result for result in reversed(list(latest.values())) if not result["correct"]]
    return sorted(wrong, key=lambda result: result["confidence"] != "Sure")


def percent(attempt: dict) -> int:
    results = attempt["results"]
    return round(100 * sum(r["correct"] for r in results) / len(results))


# =========================================================
# Interface
# =========================================================
def render_nav() -> None:
    """Add the Progress button to the sidebar."""
    with st.sidebar:
        st.button(
            "Progress", icon=":material/monitoring:", key="nav_progress",
            on_click=ui.go, args=("Progress",),
            type="primary" if st.session_state.page == "Progress" else "secondary",
        )


def start_review(questions: list[dict]) -> None:
    st.session_state.quiz_number = st.session_state.get("quiz_number", 0) + 1
    st.session_state.review = {
        "questions": [
            {**q, "options": random.sample(q["options"], len(q["options"]))}
            for q in questions
        ],
        "answers": None,
    }


def close_review() -> None:
    st.session_state.pop("review", None)


def render_chart(attempts: list[dict]) -> None:
    """Bars for the last ten scores, using the theme colors."""
    bars = ""
    for attempt in attempts[-10:]:
        score = percent(attempt)
        names = ", ".join(sorted({r["file"] for r in attempt["results"]}))
        bars += (
            f'<div title="{html.escape(names)}" style="flex:1;max-width:56px;height:100%;'
            'display:flex;flex-direction:column;justify-content:flex-end;align-items:center">'
            f'<small style="color:var(--muted);font-size:0.7rem">{score}%</small>'
            f'<div style="width:100%;height:{max(score, 3) * 0.8}%;'
            'background:var(--accent);border-radius:6px 6px 2px 2px"></div></div>'
        )
    st.markdown(
        '<div style="display:flex;gap:6px;height:170px;padding:12px;'
        'background:var(--surface);border:1px solid var(--border);'
        f'border-radius:14px">{bars}</div>',
        unsafe_allow_html=True,
    )
    st.caption("Oldest on the left, newest on the right.")


def render_progress(render_round) -> None:
    """The progress page. 'render_round' draws a quiz stored in session state."""
    st.markdown("### 📊 My progress")

    if st.session_state.get("review"):
        st.button("← Back to progress", on_click=close_review)
        render_round("review")
        return

    attempts = load_attempts()
    if not attempts:
        st.info("No results yet. Finish a quiz and it will appear here.")
        return

    weak = weak_questions(attempts)
    confident = sum(r["confidence"] == "Sure" for r in weak)
    average = round(sum(percent(a) for a in attempts) / len(attempts))
    col1, col2, col3 = st.columns(3)
    col1.metric("Quizzes", len(attempts))
    col2.metric("Average score", f"{average}%")
    col3.metric("🚨 False confidence", confident)

    st.markdown("#### Recent scores")
    render_chart(attempts)

    st.markdown("#### Questions to review")
    if not weak:
        st.success("🎉 Nothing to review. Your latest answers are all correct.")
    else:
        size = min(len(weak), REVIEW_SIZE)
        st.button(
            f"🎯 Practice weak questions ({size})", type="primary",
            on_click=start_review, args=(weak[:size],),
        )
        for result in weak[:size]:
            with st.container(border=True):
                label = ("🚨 You were sure" if result["confidence"] == "Sure"
                         else "📘 To learn")
                st.caption(f"{label} • {ui.md_escape(result['file'])}")
                st.markdown(ui.md_escape(result["question"]))

    with st.expander("Delete my history"):
        st.caption("This removes all saved quiz results.")
        st.button("🗑️ Delete everything", on_click=clear_progress)