"""Video lesson: designed, narrated slides made from the file.

The model writes the script, voice.py records the narration, pictures.py finds
the images and player.py draws everything in the browser.
"""

import html
import json
import re

import requests
import streamlit as st

import pictures
import ui
import voice
from player import PLAYER

LAYOUTS = ["bullets", "steps", "cards", "keyfact"]

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "points": {"type": "array", "items": {"type": "string"}},
                    "narration": {"type": "string"},
                    "excerpt": {"type": "integer"},
                    "picture": {"type": "string"},
                    "layout": {"type": "string", "enum": LAYOUTS},
                    "highlight": {"type": "string"},
                },
                "required": ["title", "points", "narration", "excerpt", "picture",
                             "layout", "highlight"],
            },
        },
    },
    "required": ["language", "scenes"],
}

PICTURE_CHOICES = ["My file + Wikipedia", "My file only", "No pictures"]
STYLES = ["Classic", "Whiteboard", "Paper", "Ocean"]
VOICE_CHOICES = ["Natural: woman", "Natural: man", "Device voice"]

# Language name -> code used to pick the voice
VOICE_CODES = {
    "English": "en", "Arabic": "ar", "French": "fr", "Spanish": "es",
    "German": "de", "Turkish": "tr",
}


# =========================================================
# Script
# =========================================================
def pick_parts(chunks: list[dict], limit: int) -> list[dict]:
    """Passages spread from the start to the end of the file."""
    if len(chunks) <= limit:
        return chunks
    step = (len(chunks) - 1) / max(1, limit - 1)
    return [chunks[round(i * step)] for i in range(limit)]


def pages_of(chunk: dict) -> list[int]:
    """The page or slide numbers that a passage comes from."""
    label = str(chunk.get("label", ""))
    numbers = [int(n) for n in re.findall(r"\d+", label)] if "Slide" in label else []
    if numbers:
        return list(range(numbers[0], numbers[-1] + 1))
    return [chunk["page"]] if "page" in chunk else []


def language_code(raw: str, scenes: list[dict]) -> str:
    """The narration language, checked against the letters actually used."""
    if scenes and any("\u0600" <= char <= "\u06ff" for char in scenes[0]["narration"]):
        return "ar"
    found = re.search(r'"language"\s*:\s*"([A-Za-z]{2})\b', raw)
    return found.group(1).lower() if found else ""


def generate_script(chunks, count: int, language: str, stream_model, limit: int):
    """Returns the scenes and the language code of the narration."""
    if language == "Same as file":
        language = "the same language as the excerpts"
    parts = pick_parts(chunks, limit)
    context = "\n\n".join(
        f"[Excerpt {number}]\n{part['text']}" for number, part in enumerate(parts, 1)
    )
    prompt = (
        f"Write the script of a lesson video with {count} scenes in {language}, "
        "based only on the excerpts below. Tell one connected story, like a great "
        "teacher: scene 1 introduces the topic and why it matters, the middle scenes "
        "each explain ONE idea with causes or examples from the excerpts and link to "
        "the previous scene, and the last scene sums up. Each scene has: 'title' (at "
        "most 8 words), 'points' (2 to 4 key points of at most 8 words), 'narration' "
        "(3 to 5 natural spoken sentences that explain the points without just "
        "reading them), 'layout' ('steps' for a process or sequence, 'cards' for "
        "separate concepts or types, 'keyfact' for one key number or term, otherwise "
        "'bullets'; vary the layouts), 'highlight' (that key number or term for "
        "'keyfact', otherwise empty), 'excerpt' (the number of the excerpt the scene "
        "is based on) and 'picture' (1 to 4 words, ALWAYS in English, naming the one "
        "concrete thing to show, like an encyclopedia article title, for example: "
        "Human heart). Also give 'language': the two-letter code of the narration "
        "language. Use plain text without symbols or markdown. Do not invent facts. "
        "Respond in JSON.\n\n"
        f"EXCERPTS:\n{context}"
    )
    raw = "".join(stream_model([{"role": "user", "content": prompt}], 0.3, SCRIPT_SCHEMA))
    scenes = parse_script(raw, count)
    for scene in scenes:
        number = scene.pop("excerpt", 0)
        scene["pages"] = pages_of(parts[number - 1]) if 0 < number <= len(parts) else []
    return scenes, language_code(raw, scenes)


def parse_script(raw: str, count: int) -> list[dict]:
    data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    scenes = []
    for scene in data["scenes"]:
        title = str(scene.get("title", "")).strip()
        narration = str(scene.get("narration", "")).strip()
        points = [str(p).strip() for p in scene.get("points", []) if str(p).strip()]
        if title and narration:
            number = scene.get("excerpt")
            scenes.append({
                "title": title, "points": points[:4], "narration": narration,
                "excerpt": number if isinstance(number, int) else 0,
                "picture": str(scene.get("picture", "")).strip()[:80],
                "layout": str(scene.get("layout", "bullets")),
                "highlight": str(scene.get("highlight", "")).strip()[:80],
            })
    return scenes[:count]


# =========================================================
# Player
# =========================================================
def player_html(title: str, scenes: list[dict], lang: str, style: str) -> str:
    data = json.dumps(
        {"scenes": scenes, "lang": lang, "style": style}, ensure_ascii=False
    )
    data = data.replace("<", "\\u003c")  # Text can never close the script tag
    # The title goes in first, so file text is never searched for placeholders
    head, tail = PLAYER.split("__DATA__")
    return head.replace("__TITLE__", html.escape(title)) + data + tail


def show_player(page: str) -> None:
    if hasattr(st, "iframe"):          # New Streamlit versions
        st.iframe(page, height=560)
    else:
        import streamlit.components.v1 as components
        components.html(page, height=560)


# =========================================================
# Interface
# =========================================================
def render_video(doc: dict, chunks, stream_model, languages: list[str], limit: int) -> None:
    saved = st.session_state.setdefault("videos", {})
    doc_id = st.session_state.current

    col1, col2 = st.columns(2)
    count = col1.selectbox("Scenes", [4, 6, 8], index=1, key="video_scenes")
    language = col2.selectbox("Video language", languages, key="video_language")
    col3, col4 = st.columns(2)
    style = col3.selectbox("Style", STYLES, key="video_style")
    narrator = col4.selectbox(
        "Voice", VOICE_CHOICES, key="video_voice",
        help="Natural voices send the narration text to Microsoft's speech service.",
    )
    source = st.selectbox(
        "Pictures", PICTURE_CHOICES, key="video_pictures",
        help="Wikipedia receives only a few search words for each scene.",
    )
    if narrator != VOICE_CHOICES[2] and not voice.installed():
        st.caption("For natural voices, run once: python -m pip install edge-tts")

    if st.button("🎬 Create video lesson", type="primary", key="video_create"):
        try:
            with st.spinner("Writing the lesson..."):
                scenes, code = generate_script(
                    chunks, count, language, stream_model, limit
                )
            if not scenes:
                st.warning("The model returned no scenes. Please try again.")
            else:
                code = VOICE_CODES.get(language, code)
                if source != PICTURE_CHOICES[2]:
                    with st.spinner("Adding pictures..."):
                        found = pictures.add_pictures(
                            scenes, doc.get("file"), doc["name"],
                            use_web=source == PICTURE_CHOICES[0],
                        )
                    if not found:
                        st.info("No suitable pictures were found for this lesson.")
                if narrator != VOICE_CHOICES[2]:
                    with st.spinner("Recording the narration..."):
                        spoken = voice.installed() and voice.add_voice(
                            scenes, code, male=narrator == VOICE_CHOICES[1]
                        )
                    if not spoken:
                        st.warning(
                            "The natural voice is not available, so the video uses "
                            "your device voice and cannot be saved as a video file."
                        )
                saved[doc_id] = player_html(doc["name"], scenes, code, style)
        except (requests.RequestException, RuntimeError, ValueError, KeyError,
                TypeError, AttributeError) as error:
            st.error(f"Could not create the video. Try again or choose fewer scenes. ({error})")

    page = saved.get(doc_id)
    if not page:
        st.caption("Narrated slides that explain your file.")
        return
    st.caption(f"📄 {ui.md_escape(doc['name'])} • press Play inside the video")
    show_player(page)
    st.download_button(
        "⬇️ Download the interactive lesson", data=page, file_name="video_lesson.html",
        mime="text/html", key="video_download",
        help="Open the file in a browser to watch it again.",
    )