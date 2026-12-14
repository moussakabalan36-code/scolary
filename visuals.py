"""Visual explorer: a 3D model beside the explanation (human body or lesson topics).

The models are made by Sketchfab users and shown with Sketchfab's own viewer.
"""

import json
import re

import requests
import streamlit as st

import ui

SEARCH_URL = "https://api.sketchfab.com/v3/search"
BODY = "🧍 Human body"
LESSON = "📄 My lesson"

# Button text -> words used to find the 3D model
ORGANS = {
    "🧍 Whole body": "human body anatomy organs",
    "🫀 Heart": "human heart anatomy",
    "🧠 Brain": "human brain anatomy",
    "🫁 Lungs": "human lungs anatomy",
    "🟤 Liver": "human liver anatomy",
    "🍽️ Stomach": "human stomach anatomy",
    "🔄 Intestines": "human digestive system anatomy",
    "🫘 Kidneys": "human kidney anatomy",
    "👁️ Eye": "human eye anatomy",
    "👂 Ear": "human ear anatomy",
    "🦷 Tooth": "human tooth anatomy",
    "🦴 Skeleton": "human skeleton anatomy",
    "💪 Muscles": "human muscular system anatomy",
}

TOPICS_SCHEMA = {
    "type": "object",
    "properties": {
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "search": {"type": "string"}},
                "required": ["name", "search"],
            },
        }
    },
    "required": ["topics"],
}


# =========================================================
# 3D models
# =========================================================
@st.cache_data(ttl=3600, show_spinner=False)
def search_models(term: str) -> list[dict]:
    """Return a few public models for the search words."""
    response = requests.get(
        SEARCH_URL, params={"type": "models", "q": term, "count": 12}, timeout=20
    )
    response.raise_for_status()
    models = []
    for item in response.json().get("results", []):
        uid = str(item.get("uid", ""))
        if item.get("isAgeRestricted") or not re.fullmatch(r"[0-9a-fA-F]{32}", uid):
            continue
        author = (item.get("user") or {}).get("displayName") or "Unknown"
        models.append({"uid": uid, "name": item.get("name") or "3D model", "author": author})
    return models[:6]


# Keep the 3D model on screen while the student scrolls the explanation
STICKY_CSS = """<style>
.stApp [data-testid="stColumn"]:has(.st-key-viewer) {
    position: sticky; top: 4rem; align-self: flex-start; z-index: 50;
}
@media (max-width: 640px) {
    .stApp [data-testid="stColumn"]:has(.st-key-viewer) {
        top: 3.5rem; background: var(--bg); padding-bottom: 0.4rem;
    }
    .st-key-viewer [data-testid="stElementContainer"]:has(iframe) {
        height: auto !important; flex-basis: auto !important;
    }
    .st-key-viewer iframe { height: 34vh !important; }
}
</style>"""


def show_frame(url: str) -> None:
    if hasattr(st, "iframe"):          # New Streamlit versions
        st.iframe(url, height=420)
    else:
        import streamlit.components.v1 as components
        components.iframe(url, height=420)


def choose_model(term: str) -> dict | None:
    """Search for the topic and let the student pick one of the models."""
    try:
        with st.spinner("Searching for a 3D model..."):
            models = search_models(term)
    except (requests.RequestException, ValueError, AttributeError):
        st.warning("Could not reach the 3D library. Check the internet connection.")
        return None
    if not models:
        st.info("No 3D model found for this topic.")
        return None

    number = st.selectbox(
        "Model (try another if this one is unclear)", range(len(models)),
        format_func=lambda i: f"{i + 1}. {models[i]['name']}", key=f"model_{term}",
        help="Drag to rotate, pinch or scroll to zoom. Models may contain mistakes.",
    )
    return models[number]


def show_model(model: dict) -> None:
    show_frame(f"https://sketchfab.com/models/{model['uid']}/embed")
    st.caption(
        f"By {ui.md_escape(model['author'])} on Sketchfab. "
        f"[Open full screen](https://sketchfab.com/models/{model['uid']})"
    )

# =========================================================
# Topics and explanations
# =========================================================
def find_topics(chunks: list[dict], stream_model) -> list[dict]:
    """Ask the model which things in the lesson can be shown in 3D."""
    step = max(1, len(chunks) // 4)
    context = "\n\n".join(chunk["text"][:1200] for chunk in chunks[::step][:4])
    prompt = (
        "From the lesson excerpts, list up to 6 physical things that can be shown as a "
        "3D model (organs, cells, devices, computer parts, machines, structures, "
        "objects). For each one give 'name' in the language of the lesson, and "
        "'search': 2 to 4 English words to find its 3D model. If nothing is physical, "
        "return an empty list. Respond in JSON.\n\n"
        f"EXCERPTS:\n{context}"
    )
    raw = "".join(stream_model([{"role": "user", "content": prompt}], 0.1, TOPICS_SCHEMA))
    data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    return [
        {"name": str(t["name"]).strip(), "search": str(t["search"]).strip()}
        for t in data["topics"]
        if str(t.get("name", "")).strip() and str(t.get("search", "")).strip()
    ][:6]


def explanation_messages(topic: str, language: str, excerpts: str) -> list[dict]:
    if language == "Same as file":
        language = "the language of the lesson"
    source = (
        "Base the explanation on the lesson excerpts. If they miss something "
        "important, say that it is general knowledge.\n\n"
        f"LESSON EXCERPTS:\n{excerpts}"
        if excerpts else "Use well-established school-level knowledge."
    )
    prompt = (
        f"Explain '{topic}' to a student, in {language}. Say what it is, then list "
        "its main parts and what each part does, then how it works. Use short "
        f"headings and lists, no tables. Do not invent facts.\n{source}"
    )
    return [{"role": "user", "content": prompt}]


def render_explanation(topic: str, language: str, excerpts: str, source: str, stream_model) -> None:
    saved = st.session_state.setdefault("explanations", {})
    key = (source, topic, language)
    if key in saved:
        st.markdown(saved[key])
        return
    if not st.button("✨ Explain it", type="primary", key=f"explain_{source}_{topic}_{language}"):
        return
    try:
        text = st.write_stream(
            stream_model(explanation_messages(topic, language, excerpts), 0.2)
        )
        saved[key] = text
    except (requests.RequestException, RuntimeError) as error:
        st.error(f"Could not explain: {error}")


# =========================================================
# Page
# =========================================================
def open_lesson() -> None:
    st.session_state.visual_source = LESSON
    ui.go("Explore")


def render_nav() -> None:
    """Add the Explore button to the sidebar."""
    with st.sidebar:
        st.button(
            "Explore 3D", icon=":material/view_in_ar:", key="nav_explore",
            on_click=ui.go, args=("Explore",),
            type="primary" if st.session_state.page == "Explore" else "secondary",
        )


def render_page(stream_model, find_relevant_chunks, languages: list[str]) -> None:
    st.markdown("### 🧊 Visual explorer")
    source = st.radio("Show", [BODY, LESSON], horizontal=True, key="visual_source")
    excerpts = ""

    if source == BODY:
        topic = st.selectbox("Choose an organ", list(ORGANS), key="organ")
        term, source_id = ORGANS[topic], "body"
        language = st.selectbox("Explanation language", languages[1:], key="visual_language")
    else:
        doc = st.session_state.docs.get(st.session_state.current)
        if not doc:
            st.info("Open a file first, then come back here.")
            return
        chunks = doc["document"]["chunks"]
        source_id = st.session_state.current
        found = st.session_state.setdefault("topics", {})
        st.caption(f"📄 {ui.md_escape(doc['name'])}")
        if source_id not in found:
            if not st.button("🔍 Find things to show", type="primary", key="find_topics"):
                return
            try:
                with st.spinner("Reading the lesson..."):
                    found[source_id] = find_topics(chunks, stream_model)
            except (requests.RequestException, RuntimeError, ValueError, KeyError,
                    TypeError, AttributeError) as error:
                st.error(f"Could not find topics. Try again. ({error})")
                return
        topics = found[source_id]
        if not topics:
            st.info("This lesson has no physical object to show in 3D.")
            return
        number = st.radio(
            "Topic", range(len(topics)), horizontal=True,
            format_func=lambda i: topics[i]["name"], key=f"topic_{source_id}",
        )
        topic, term = topics[number]["name"], topics[number]["search"]
        language = st.selectbox("Explanation language", languages, key="lesson_language")
        passages = find_relevant_chunks(f"{topic} {term}", chunks)
        excerpts = "\n\n".join(passage["text"] for passage in passages)

    st.markdown(STICKY_CSS, unsafe_allow_html=True)
    model = choose_model(term)
    visual, text = st.columns([3, 2])  # Side by side; stacked on phones
    with visual:
        if model:
            with st.container(key="viewer"):
                show_model(model)
    with text:
        render_explanation(topic, language, excerpts, source_id, stream_model)