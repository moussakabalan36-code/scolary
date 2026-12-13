"""Small pictures under the chat explanations."""

import html
import re

import requests
import streamlit as st

import pictures
from video import pages_of

MAX_PICTURES = 3
MAX_FROM_FILE = 2

CSS = """<style>
.chat-pics { display: flex; flex-wrap: wrap; gap: 10px; margin: 6px 0 12px;
             align-items: flex-start; }
.chat-pic { width: 150px; margin: 0; cursor: zoom-in; transition: width .3s ease;
            outline: none; }
.chat-pic img { width: 100%; height: 110px; object-fit: contain; background: #FFF;
                border-radius: 12px; padding: 4px;
                border: 1px solid rgba(128, 128, 128, .4); }
.chat-pic figcaption { font-size: .72rem; opacity: .75; line-height: 1.4;
                       unicode-bidi: plaintext; }
.chat-pic figcaption a { color: inherit !important; }
/* Tap a picture to enlarge it, tap anywhere else to shrink it */
.chat-pic:focus { width: 100%; max-width: 560px; cursor: default; }
.chat-pic:focus img { height: auto; max-height: 420px; }
</style>"""


def parse_terms(raw: str) -> list[str]:
    """Turn the model's reply into at most two short search terms."""
    terms = []
    for part in re.split(r"[;,\n]", raw):
        term = part.strip(" .-*•\"'`")
        if term.upper() == "NONE":
            return []
        if term and len(term) <= 60 and len(term.split()) <= 5:
            terms.append(term)
    return terms[:2]


def picture_terms(question: str, answer: str, stream_model) -> list[str]:
    prompt = (
        "Name at most 2 concrete things in this explanation that a picture would "
        "help a student understand. Write them in English as encyclopedia article "
        "titles, separated by ';' (example: Human heart; Red blood cell). If nothing "
        "can be shown in a picture, reply NONE. Reply with the names only.\n"
        f"QUESTION: {question[:300]}\nEXPLANATION: {answer[:1200]}"
    )
    try:
        reply = "".join(stream_model([{"role": "user", "content": prompt}], 0.0))
    except (requests.RequestException, RuntimeError, ValueError, KeyError):
        return []  # The explanation matters more than its pictures
    return parse_terms(reply)


def find_pictures(doc: dict, question: str, answer: str, sources: list[dict],
                  stream_model) -> list[dict]:
    """Pictures from the pages used for the answer, then from Wikipedia."""
    found, seen = [], set()
    pages = [page for source in sources for page in pages_of(source)]
    file_bytes = doc.get("file")
    if file_bytes and pages:
        is_slides = doc["name"].lower().endswith(".pptx")
        reader = pictures.pptx_pictures if is_slides else pictures.pdf_pictures
        try:
            from_file = reader(file_bytes, set(pages))
        except Exception:  # A broken picture must never stop the chat
            from_file = {}
        for page in dict.fromkeys(pages):
            for picture in from_file.get(page, [])[:1]:
                if len(found) < MAX_FROM_FILE and picture["src"] not in seen:
                    seen.add(picture["src"])
                    found.append(picture)

    for term in picture_terms(question, answer, stream_model):
        if len(found) >= MAX_PICTURES:
            break
        try:
            picture = pictures.wiki_picture(term, seen)
        except requests.RequestException:
            break
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if picture:
            found.append(picture)
    return found


def gallery(items: list[dict]) -> str:
    figures = ""
    for item in items:
        credit = html.escape(item["credit"])
        if item.get("link"):
            credit = (f'<a href="{html.escape(item["link"])}" target="_blank" '
                      f'rel="noopener">{credit}</a>')
        figures += (
            f'<figure class="chat-pic" tabindex="0"><img src="{html.escape(item["src"])}" '
            f'alt=""><figcaption>{credit}</figcaption></figure>'
        )
    return f'<div class="chat-pics">{figures}</div>'


def render(items: list[dict] | None) -> None:
    if items:
        st.markdown(CSS + gallery(items), unsafe_allow_html=True)