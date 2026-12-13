"""A study plan: the file is split into days that end on the exam date."""

import datetime as dt
import html
import math

import streamlit as st

from video import pages_of

WORDS_PER_MINUTE = 120  # Studying is slower than reading
MAX_DAYS = 60


def page_words(chunks: list[dict]) -> dict[int, int]:
    """Words on every page or slide (the overlap makes this a close estimate)."""
    counts: dict[int, int] = {}
    for chunk in chunks:
        pages = pages_of(chunk) or [1]
        for page in pages:
            counts[page] = counts.get(page, 0) + len(chunk["text"].split()) // len(pages)
    return counts


def build_plan(total_pages: int, words: dict[int, int], today: dt.date,
               exam: dt.date) -> dict:
    """Days from today until the day before the exam.

    The pages are shared between the first days; the days left over are for
    practice, and the last day is always a final review.
    """
    days_left = max(1, min((exam - today).days, MAX_DAYS))
    study_days = days_left - 1 if days_left >= 3 else days_left
    per_day = max(1, math.ceil(total_pages / study_days))
    days, first = [], 1
    while first <= total_pages and len(days) < study_days:
        last = min(total_pages, first + per_day - 1)
        minutes = sum(words.get(page, 0) for page in range(first, last + 1))
        days.append({
            "kind": "study", "from": first, "to": last, "done": False,
            "minutes": max(10, round(minutes / WORDS_PER_MINUTE / 5) * 5),
        })
        first = last + 1
    while len(days) < days_left - 1:
        days.append({"kind": "practice", "from": 1, "to": total_pages,
                     "done": False, "minutes": 20})
    if days_left >= 3 or not days:
        days.append({"kind": "final", "from": 1, "to": total_pages,
                     "done": False, "minutes": 30})
    for offset, day in enumerate(days):
        day["date"] = (today + dt.timedelta(days=offset)).isoformat()
    return {"exam": exam.isoformat(), "created": today.isoformat(), "days": days}


def today_index(plan: dict, today: dt.date) -> int:
    """The first unfinished day that is due today or earlier; else the next one."""
    for number, day in enumerate(plan["days"]):
        if not day["done"] and dt.date.fromisoformat(day["date"]) <= today:
            return number
    for number, day in enumerate(plan["days"]):
        if not day["done"]:
            return number
    return -1


def day_title(day: dict) -> str:
    where = (f"Page {day['from']}" if day["from"] == day["to"]
             else f"Pages {day['from']}–{day['to']}")
    return {"study": f"Study {where}", "practice": "Practice: quiz and flashcards",
            "final": "Final review of everything"}[day["kind"]]


def focus_prompt(day: dict) -> str:
    where = (f"page {day['from']}" if day["from"] == day["to"]
             else f"pages {day['from']} to {day['to']}")
    return (f"Teach me {where} of this file step by step in simple words, "
            "then list the key points. Answer in the language of the file.")


def focus_chunks(chunks: list[dict], first: int, last: int, limit: int) -> list[dict]:
    """Passages from the chosen pages, spread out when there are many."""
    chosen = [c for c in chunks if any(first <= p <= last for p in pages_of(c))]
    if len(chosen) > limit:
        step = len(chosen) / limit
        chosen = [chosen[int(i * step)] for i in range(limit)]
    return chosen or chunks[:limit]


def start_day(doc: dict, day: dict) -> None:
    """Open the chat on the day's pages, or the right practice tool."""
    st.session_state.page = "Workspace"
    if day["kind"] == "study":
        st.session_state.focus = {"prompt": focus_prompt(day),
                                  "from": day["from"], "to": day["to"]}
        st.session_state.pending = focus_prompt(day)
        st.session_state.mode = "💬 Chat"
    else:
        st.session_state.mode = "📝 Quiz"


def mark(day: dict, number: int, value: bool) -> None:
    """Set a day's state and keep its checkbox in step."""
    day["done"] = value
    st.session_state[f"plan_day_{number}"] = value


def sync_box(day: dict, number: int) -> None:
    day["done"] = st.session_state[f"plan_day_{number}"]


def create(doc: dict, chunks: list[dict], exam: dt.date) -> None:
    doc["plan"] = build_plan(doc["document"]["pages"], page_words(chunks),
                             dt.date.today(), exam)


def reset(doc: dict) -> None:
    doc.pop("plan", None)
    for key in [k for k in st.session_state if str(k).startswith("plan_day_")]:
        del st.session_state[key]


def render_plan(doc: dict, chunks: list[dict]) -> None:
    today = dt.date.today()
    plan = doc.get("plan")
    if not plan:
        st.markdown("Pick your exam date. The app splits the file into days "
                    "and reminds you what to study today.")
        exam = st.date_input("Exam date", value=today + dt.timedelta(days=14),
                             min_value=today + dt.timedelta(days=1), key="plan_exam")
        if st.button("🗓️ Create my plan", type="primary", key="plan_create"):
            create(doc, chunks, exam)
            st.rerun()
        return

    days = plan["days"]
    exam = dt.date.fromisoformat(plan["exam"])
    done = sum(day["done"] for day in days)
    left = (exam - today).days
    st.progress(done / len(days), text=f"{done} of {len(days)} days done")
    if left < 0:
        st.info("The exam date has passed. Make a new plan when you are ready.")
    else:
        st.caption(f"📅 Exam: {exam:%d %b %Y} • "
                   + ("today!" if left == 0 else f"{left} day(s) left"))

    current = today_index(plan, today)
    if current < 0:
        st.success("🎉 You finished the whole plan. Good luck in the exam!")
    else:
        day = days[current]
        late = dt.date.fromisoformat(day["date"]) < today
        with st.container(key="plan_today"):
            st.caption("⏰ Catch up" if late else "⭐ Today")
            st.markdown(f"**{day['kind'] == 'study' and '📖' or '🎯'} {day_title(day)}** "
                        f"· ~{day['minutes']} min")
            left_col, right_col = st.columns(2)
            left_col.button("▶️ Start", type="primary", key="plan_start",
                            on_click=start_day, args=(doc, day))
            right_col.button("✅ Done", key="plan_done",
                             on_click=mark, args=(day, current, True))

    with st.expander("All days"):
        for number, day in enumerate(days):
            date = dt.date.fromisoformat(day["date"])
            label = f"{date:%a %d %b} — {day_title(day)} (~{day['minutes']} min)"
            st.session_state.setdefault(f"plan_day_{number}", day["done"])
            st.checkbox(label, key=f"plan_day_{number}", on_change=sync_box,
                        args=(day, number))
    st.button("🔄 New plan", key="plan_reset", on_click=reset, args=(doc,))


def plan_html(plan: dict) -> str:
    """The plan as a printable table (used by the export page)."""
    rows = "".join(
        f"<tr><td>{html.escape(day['date'])}</td><td>{html.escape(day_title(day))}</td>"
        f"<td>~{day['minutes']} min</td><td>{'✅' if day['done'] else '⬜'}</td></tr>"
        for day in plan["days"]
    )
    return f"<table><tr><th>Date</th><th>Task</th><th>Time</th><th></th></tr>{rows}</table>"