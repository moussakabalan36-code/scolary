"""Study notes to print or edit: one page made from the chats, cards, quiz and map."""

import html
import re

import streamlit as st

import mindmap
import plan as study_plan

SECTIONS = {  # key: label
    "chat": "💬 Chat answers",
    "quiz": "📝 Quiz with answer key",
    "cards": "🃏 Flashcards",
    "map": "🧠 Mind map",
    "plan": "🗓️ Study plan",
}


def inline(text: str) -> str:
    """Escape the text, then turn **bold** and `code` into HTML."""
    text = html.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


def md_to_html(text: str) -> str:
    """The small part of Markdown that the model uses: headings, lists, tables."""
    out, lines, i = [], text.splitlines(), 0
    open_list = None

    def close_list():
        nonlocal open_list
        if open_list:
            out.append(f"</{open_list}>")
            open_list = None

    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"[\s|:\-]+", lines[i + 1]):
            close_list()
            rows = [line]
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i].rstrip())
                i += 1
            cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows]
            head = "".join(f"<th>{inline(c)}</th>" for c in cells[0])
            body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>"
                           for r in cells[1:])
            out.append(f"<table><tr>{head}</tr>{body}</table>")
            continue
        heading = re.match(r"(#{1,6})\s+(.*)", line)
        bullet = re.match(r"\s*[-*•]\s+(.*)", line)
        number = re.match(r"\s*\d+[.)]\s+(.*)", line)
        if heading:
            close_list()
            level = min(len(heading.group(1)) + 2, 6)
            out.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
        elif bullet or number:
            kind = "ul" if bullet else "ol"
            if open_list != kind:
                close_list()
                out.append(f"<{kind}>")
                open_list = kind
            out.append(f"<li>{inline((bullet or number).group(1))}</li>")
        elif line.strip():
            close_list()
            out.append(f"<p>{inline(line)}</p>")
        else:
            close_list()
        i += 1
    close_list()
    return "".join(out)


def available(doc: dict) -> dict[str, bool]:
    quiz = st.session_state.get("quiz") or {}
    deck = st.session_state.get("deck") or {}
    return {
        "chat": bool(doc.get("messages")),
        "quiz": bool(quiz.get("questions")),
        "cards": bool(deck.get("cards")),
        "map": bool(doc.get("mindmap")),
        "plan": bool(doc.get("plan")),
    }


def outline(tree: dict) -> str:
    """The mind map as nested lists (Word cannot show the drawn map)."""
    branches = "".join(
        f"<li><b>{html.escape(b['title'])}</b><ul>"
        + "".join(f"<li>{html.escape(c)}</li>" for c in b["children"]) + "</ul></li>"
        for b in tree["branches"]
    )
    return f"<ul>{branches}</ul>"


def chat_part(messages: list[dict]) -> str:
    out = ""
    for message in messages:
        if message["role"] == "user":
            out += f'<div class="q" dir="auto">❓ {html.escape(message["content"])}</div>'
        else:
            out += f'<div class="a" dir="auto">{md_to_html(message["content"])}</div>'
    return out


def quiz_part(questions: list[dict]) -> str:
    sheet, key = "", ""
    for number, q in enumerate(questions, 1):
        options = "".join(
            f"<p>○ <b>{letter})</b> {html.escape(option)}</p>"
            for letter, option in zip("ABCD", q["options"])
        )
        sheet += f'<div class="item" dir="auto"><h4>{number}. {html.escape(q["question"])}</h4>{options}</div>'
        letter = "ABCD"[q["options"].index(q["answer"])]
        note = f" <small>{html.escape(q['explanation'])}</small>" if q.get("explanation") else ""
        key += f'<p dir="auto"><b>{number}. {letter})</b> {html.escape(q["answer"])}{note}</p>'
    return sheet + f'<h3 class="key">Answer key</h3>{key}'


def cards_part(cards: list[dict]) -> str:
    rows = "".join(
        f'<tr><td dir="auto">{html.escape(c["front"])}</td><td dir="auto">{html.escape(c["back"])}</td></tr>'
        for c in cards
    )
    return f"<table><tr><th>Question</th><th>Answer</th></tr>{rows}</table>"


def build(doc: dict, include: set[str], word: bool = False) -> str:
    """The whole notes page. Word gets plain lists instead of the drawn map."""
    quiz = (st.session_state.get("quiz") or {}).get("questions", [])
    deck = (st.session_state.get("deck") or {}).get("cards", [])
    parts = []
    if "chat" in include and doc.get("messages"):
        parts.append((SECTIONS["chat"], chat_part(doc["messages"])))
    if "quiz" in include and quiz:
        parts.append((SECTIONS["quiz"], quiz_part(quiz)))
    if "cards" in include and deck:
        parts.append((SECTIONS["cards"], cards_part(deck)))
    if "map" in include and doc.get("mindmap"):
        tree = doc["mindmap"]
        parts.append((SECTIONS["map"], outline(tree) if word else
                      f'<div class="mapbox">{mindmap.body(tree)}</div>'))
    if "plan" in include and doc.get("plan"):
        parts.append((SECTIONS["plan"], study_plan.plan_html(doc["plan"])))
    sections = "".join(f"<section><h2>{label}</h2>{body}</section>" for label, body in parts)
    extra_css = "" if word else re.sub(
        r"</?style>", "", mindmap.css(True).replace("html, body", ".mapbox"))
    return f"""<!DOCTYPE html>
<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word">
<head><meta charset="utf-8"><title>{html.escape(doc['name'])}</title>
<style>
  body {{ font-family: Arial, sans-serif; max-width: 760px; margin: 24px auto; padding: 0 16px;
         color: #111; background: #fff; line-height: 1.65; }}
  h1 {{ font-size: 24px; margin-bottom: 0; }}
  h2 {{ margin-top: 28px; padding-bottom: 4px; border-bottom: 2px solid #4450D6; font-size: 19px; }}
  h3, h4 {{ margin: 14px 0 4px; }}
  .meta {{ color: #555; margin-top: 4px; }}
  .q {{ margin: 16px 0 4px; padding: 6px 12px; background: #EEF0FF; border-radius: 8px; font-weight: bold; }}
  .a {{ margin-bottom: 8px; }}
  table {{ border-collapse: collapse; width: 100%; margin: 8px 0; }}
  th, td {{ border: 1px solid #999; padding: 6px 10px; text-align: start; vertical-align: top; }}
  th {{ background: #EEF0FF; }}
  .item, .q, .a {{ break-inside: avoid; }}
  .key {{ break-before: page; }}
  .mapbox {{ overflow-x: auto; }}
  code {{ background: #F0F0F0; padding: 0 3px; }}
  {extra_css}
  @media print {{ body {{ margin: 0 auto; }} .mapbox {{ overflow: visible; }} }}
</style></head>
<body>
<h1 dir="auto">{html.escape(doc['name'])}</h1>
<p class="meta">Study notes</p>
{sections or '<p>Nothing selected.</p>'}
</body></html>"""


def file_stem(name: str) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", name)
    return re.sub(r"[^\w\-]+", "_", stem, flags=re.UNICODE).strip("_")[:50] or "notes"


def render_export(doc: dict) -> None:
    have = available(doc)
    if not any(have.values()):
        st.info("Nothing to export yet. Chat about your file, take a quiz, make "
                "flashcards or a mind map, then come back.")
        return
    st.caption("Choose what goes into your notes:")
    include = {key for key, label in SECTIONS.items()
               if have[key] and st.checkbox(label, value=True, key=f"export_{key}")}
    stem = file_stem(doc["name"])
    st.download_button(
        "🖨️ Download to print or save as PDF", data=build(doc, include),
        file_name=f"{stem}-notes.html", mime="text/html", type="primary",
        key="export_html", disabled=not include,
        help="Open the file in your browser, then press Ctrl+P and choose Save as PDF.",
    )
    st.download_button(
        "📄 Download for Word", data=build(doc, include, word=True),
        file_name=f"{stem}-notes.doc", mime="application/msword",
        key="export_word", disabled=not include,
    )
    st.caption("On a phone: open the downloaded page, then Share → Print → Save as PDF.")