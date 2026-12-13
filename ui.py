
"""Interface: sidebar, home page and the secondary pages."""

import html
import time
from pathlib import Path

import streamlit as st

import store


# =========================================================
# SCOLARY — INK WORLD STYLES
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

CSS_PATHS = [
    BASE_DIR / "style.css",
    BASE_DIR / "styles" / "style.css",
]


def load_styles() -> None:
    """Load the Scolary Ink World stylesheet."""

    css_file = next(
        (path for path in CSS_PATHS if path.is_file()),
        None,
    )

    if css_file is None:
        st.error(
            "Scolary CSS file not found. "
            "Please check the location of style.css."
        )
        return

    try:
        css = css_file.read_text(encoding="utf-8")

        st.markdown(
            f"<style>\n{css}\n</style>",
            unsafe_allow_html=True,
        )

    except OSError as error:
        st.error(f"Unable to load Scolary CSS: {error}")


# =========================================================
# CONSTANTS
# =========================================================

NAV = {
    "STUDY": [
        ("Home", "Home", ":material/home:", "nav_home"),
        ("Documents", "My files", ":material/folder_open:", "nav_documents"),
        ("Explore", "3D Explorer", ":material/view_in_ar:", "nav_explore"),
        ("Progress", "Progress", ":material/monitoring:", "nav_progress"),
    ],
    "MORE": [
        ("Chat History", "History", ":material/history:", "nav_history"),
        ("Settings", "Settings", ":material/tune:", "nav_settings"),
        ("Help", "Help", ":material/help:", "nav_help"),
    ],
}

HUB = "🏠 Tools"

MODE_TITLES = {
    "💬 Chat": ("Chat", "💬", "chat"),
    "📝 Quiz": ("Quiz", "📝", "quiz"),
    "🃏 Flashcards": ("Flashcards", "🃏", "cards"),
    "🎬 Video": ("Video", "🎬", "video"),
    "🗓️ Plan": ("Study plan", "🗓️", "plan"),
    "🧠 Mind map": ("Mind map", "🧠", "map"),
    "📤 Export": ("Export notes", "📤", "export"),
    "🎙️ Talk": ("Talk", "🎙️", "talk"),
}

SUMMARY_PROMPT = "Summarize this file."
MAX_UPLOAD_MB = 50


# =========================================================
# STATE AND NAVIGATION
# =========================================================

def init_state() -> None:
    """Initialize application state and load the design."""

    load_styles()

    store.restore()

    defaults = {
        "page": "Home",
        "docs": {},
        "current": None,
        "uploader_key": 0,
        "temperature": 0.2,
    }

    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def go(page: str) -> None:
    st.session_state.page = page


def go_nav(page: str) -> None:
    """Sidebar navigation: also leave the AI Chat section."""

    st.session_state.scolary_section = "Study with PDF"
    st.session_state.page = page


def open_document(doc_id: str) -> None:
    if doc_id != st.session_state.current:
        st.session_state.pop("quiz", None)
        st.session_state.pop("deck", None)
        st.session_state.current = doc_id

    st.session_state.docs[doc_id]["opened"] = time.time()
    st.session_state.page = "Workspace"
    st.session_state.mode = HUB


def set_mode(mode: str) -> None:
    st.session_state.mode = mode


def open_chat(doc_id: str) -> None:
    open_document(doc_id)
    set_mode("💬 Chat")


def remove_document(doc_id: str) -> None:
    st.session_state.docs.pop(doc_id, None)

    if st.session_state.current == doc_id:
        st.session_state.current = None
        st.session_state.pop("quiz", None)
        st.session_state.pop("deck", None)


def clear_chats() -> None:
    for doc in st.session_state.docs.values():
        doc["messages"] = []


def ask_question(question: str) -> None:
    st.session_state.pending = question


def clear_library() -> None:
    for doc_id in list(st.session_state.docs):
        remove_document(doc_id)


def recent_ids() -> list[str]:
    docs = st.session_state.docs

    return sorted(
        docs,
        key=lambda doc_id: docs[doc_id].get("opened", 0),
        reverse=True,
    )


def start_action(mode: str, prompt: str | None = None) -> None:
    ids = recent_ids()

    if not ids:
        st.toast("Upload a file to get started.", icon="📄")
        return

    open_document(st.session_state.current or ids[0])
    st.session_state.mode = mode

    if prompt:
        st.session_state.pending = prompt


# =========================================================
# HELPERS
# =========================================================

def html_block(markup: str) -> None:
    compact = " ".join(
        line.strip()
        for line in markup.splitlines()
    )

    st.markdown(
        compact,
        unsafe_allow_html=True,
    )


def md_escape(text: str) -> str:
    for char in "\\`*_[]<>#$~:|":
        text = text.replace(char, "\\" + char)

    return text


def time_ago(moment: float) -> str:
    minutes = int((time.time() - moment) // 60)

    if minutes < 1:
        return "just now"

    if minutes < 60:
        return f"{minutes} min ago"

    if minutes < 1440:
        return f"{minutes // 60} h ago"

    return f"{minutes // 1440} d ago"


def file_label(doc: dict) -> str:
    return (
        f"**{md_escape(doc['name'])}**  \n"
        f"{doc['document']['pages']} pages • "
        f"{time_ago(doc['opened'])}"
    )


# =========================================================
# SIDEBAR
# =========================================================

def render_sidebar() -> None:
    with st.sidebar:

        html_block("""
            <div class="brand">
                <span>S</span>
                <div>
                    <strong>Scolary</strong>
                    <small>Your learning space</small>
                </div>
            </div>
        """)

        page = st.session_state.page

        active = (
            "Documents"
            if page == "Workspace"
            else page
        )

        for group, items in NAV.items():

            html_block(
                f'<div class="nav-head">{group}</div>'
            )

            for name, label, icon, key in items:

                st.button(
                    label,
                    icon=icon,
                    key=key,
                    on_click=go_nav,
                    args=(name,),
                    type=(
                        "primary"
                        if name == active
                        else "secondary"
                    ),
                )

        html_block("""
            <div class="tip">
                Learn at your own pace.
                Your study materials are always within reach.
            </div>
        """)


# =========================================================
# STUDY TOOLS
# =========================================================

TOOLS = [
    (
        "Chat",
        "Ask questions about your file",
        ":material/forum:",
        "tool_ask",
        start_action,
        ("💬 Chat",),
    ),
    (
        "Quiz",
        "Check what you have learned",
        ":material/checklist:",
        "tool_quiz",
        start_action,
        ("📝 Quiz",),
    ),
    (
        "Flashcards",
        "Review important concepts",
        ":material/style:",
        "tool_cards",
        start_action,
        ("🃏 Flashcards",),
    ),
    (
        "Video",
        "Learn through video lessons",
        ":material/movie:",
        "tool_video",
        start_action,
        ("🎬 Video",),
    ),
    (
        "Talk",
        "Ask questions using your voice",
        ":material/mic:",
        "tool_talk",
        start_action,
        ("🎙️ Talk",),
    ),
    (
        "Mind map",
        "Organize ideas visually",
        ":material/account_tree:",
        "tool_map",
        start_action,
        ("🧠 Mind map",),
    ),
    (
        "Study plan",
        "Organize your study time",
        ":material/event_available:",
        "tool_plan",
        start_action,
        ("🗓️ Plan",),
    ),
    (
        "3D Explorer",
        "Explore interactive 3D models",
        ":material/view_in_ar:",
        "tool_3d",
        go,
        ("Explore",),
    ),
    (
        "Summary",
        "Review the key ideas",
        ":material/notes:",
        "tool_summary",
        start_action,
        ("💬 Chat", SUMMARY_PROMPT),
    ),
    (
        "Export",
        "Save or print your notes",
        ":material/ios_share:",
        "tool_export",
        start_action,
        ("📤 Export",),
    ),
    (
        "Progress",
        "Follow your learning progress",
        ":material/monitoring:",
        "tool_progress",
        go,
        ("Progress",),
    ),
]


def section(title: str) -> None:
    html_block(
        f'<div class="section">{html.escape(title)}</div>'
    )


def render_tools(
    actions: dict = None,
    heading: str = "Study tools",
) -> None:
    """Display all available study tools."""

    section(heading)

    with st.container(key="hub"):

        for title, about, icon, key, action, args in TOOLS:

            action, args = (actions or {}).get(
                key,
                (action, args),
            )

            st.button(
                f"**{title}**  \n{about}",
                icon=icon,
                key=key,
                on_click=action,
                args=args,
            )


def render_file_header(
    doc: dict,
    model: str,
) -> None:
    """Display the current file information."""

    document = doc["document"]

    facts = [
        f"{document['pages']:,} "
        f"{document.get('unit', 'pages')}",
        f"{document['words']:,} words",
        model,
    ]

    chips = "".join(
        f"<span>{html.escape(fact)}</span>"
        for fact in facts
    )

    html_block(f"""
        <div class="file-head">
            <b>📄</b>
            <div>
                <h2 dir="auto">{html.escape(doc['name'])}</h2>
                <p>{chips}</p>
            </div>
        </div>
    """)


def render_tool_bar(
    mode: str,
    file_name: str,
) -> None:
    """Display the current tool and navigation button."""

    title, symbol, color = MODE_TITLES[mode]

    st.button(
        "All tools",
        icon=":material/arrow_back:",
        key="back_tools",
        on_click=set_mode,
        args=(HUB,),
    )

    html_block(f"""
        <div class="tool-title {color}">
            <b>{symbol}</b>
            <div>
                <h2>{html.escape(title)}</h2>
                <small dir="auto">
                    {html.escape(file_name)}
                </small>
            </div>
        </div>
    """)


def render_back() -> None:
    """Return to the tools or the home page."""

    doc_id = st.session_state.current

    if doc_id in st.session_state.docs:

        st.button(
            "All tools",
            icon=":material/arrow_back:",
            key="back_page",
            on_click=open_document,
            args=(doc_id,),
        )

    else:

        st.button(
            "Home",
            icon=":material/arrow_back:",
            key="back_page",
            on_click=go,
            args=("Home",),
        )


# =========================================================
# HOME
# =========================================================

def render_home(is_cloud: bool):
    """Display the home page and return the uploaded file."""

    note = (
        "Your file text is sent to the AI provider."
        if is_cloud
        else "Your files are processed on the host computer."
    )

    html_block("""
        <div class="welcome">
            <span class="pill">
                Your personal study space
            </span>

            <h1>
                Make learning <em>simpler.</em>
            </h1>

            <p>
                Add your study materials and explore a better way to learn.
            </p>
        </div>
    """)

    with st.container(key="composer"):

        uploaded = st.file_uploader(
            f"Upload a PDF or PowerPoint "
            f"(up to {MAX_UPLOAD_MB}MB)",
            type=["pdf", "pptx"],
            key=f"uploader_{st.session_state.uploader_key}",
        )

    html_block(
        f'<div class="note">{html.escape(note)}</div>'
    )

    ids = recent_ids()[:3]

    if ids:

        section("Continue studying")

        for doc_id in ids:

            st.button(
                file_label(st.session_state.docs[doc_id]),
                icon=":material/description:",
                key=f"recent_{doc_id[:16]}",
                on_click=open_document,
                args=(doc_id,),
            )

    render_tools()

    return uploaded


# =========================================================
# DOCUMENTS
# =========================================================

def render_documents() -> None:
    st.title("My files")

    st.caption(
        "All your uploaded study materials in one place."
    )

    if not st.session_state.docs:

        st.info(
            "No files yet. Upload your first file from Home."
        )

        return

    for doc_id in recent_ids():

        doc = st.session_state.docs[doc_id]

        info, remove = st.columns(
            [5, 1],
            vertical_alignment="center",
        )

        info.button(
            file_label(doc),
            icon=":material/picture_as_pdf:",
            key=f"recent_doc_{doc_id[:16]}",
            on_click=open_document,
            args=(doc_id,),
        )

        remove.button(
            "Remove",
            key=f"remove_{doc_id[:16]}",
            on_click=remove_document,
            args=(doc_id,),
        )


# =========================================================
# CHAT HISTORY
# =========================================================

def render_history() -> None:
    st.title("Chat history")

    st.caption(
        "Continue your previous study conversations."
    )

    chats = [
        i
        for i in recent_ids()
        if st.session_state.docs[i]["messages"]
    ]

    if not chats:

        st.info("No conversations yet.")

        return

    for doc_id in chats:

        doc = st.session_state.docs[doc_id]

        with st.expander(md_escape(doc["name"])):

            st.button(
                "Continue chat",
                key=f"continue_{doc_id[:16]}",
                on_click=open_chat,
                args=(doc_id,),
                type="primary",
            )


# =========================================================
# SETTINGS
# =========================================================

def save_switch(name: str) -> None:
    st.session_state[name] = (
        st.session_state[f"{name}_switch"]
    )


def setting_switch(
    label: str,
    name: str,
    default: bool,
    help: str = None,
) -> None:
    """Keep switch values when navigating between pages."""

    widget = f"{name}_switch"

    st.session_state[widget] = (
        st.session_state.get(name, default)
    )

    st.toggle(
        label,
        key=widget,
        on_change=save_switch,
        args=(name,),
        help=help,
    )


def render_settings(model: str) -> None:
    st.title("Settings")

    st.caption(
        "Manage your study experience."
    )

    st.subheader("Appearance")

    setting_switch(
        "Light mode",
        "light_mode",
        False,
    )

    setting_switch(
        "Pictures in chat",
        "chat_pictures_on",
        True,
        help=(
            "Wikipedia receives only a few search words "
            "about the answer."
        ),
    )

    st.subheader("Quiz and sound")

    setting_switch(
        "Sound effects",
        "sound_on",
        True,
    )

    setting_switch(
        "Instant answers",
        "instant_on",
        True,
        help=(
            "See if you are right after every question."
        ),
    )

    st.subheader("AI")

    if "temperature_input" not in st.session_state:

        st.session_state.temperature_input = (
            st.session_state.temperature
        )

    st.slider(
        "Creativity",
        0.0,
        1.0,
        step=0.1,
        key="temperature_input",
        help=(
            "Lower values keep answers closer to the text."
        ),
    )

    st.session_state.temperature = (
        st.session_state.temperature_input
    )

    st.caption(f"Model: `{model}`")

    st.button(
        "Clear all chats",
        on_click=clear_chats,
    )

    st.caption(
        "Your files and chats are saved on this computer "
        "for this link."
    )

    st.button(
        "Delete all my saved files",
        on_click=clear_library,
    )


# =========================================================
# HELP
# =========================================================

def render_help() -> None:
    st.title("Help")

    st.caption(
        "A few steps to get started."
    )

    st.markdown(
        """
1. Open **Home** and upload a PDF or PowerPoint file.
2. Choose a study tool:
   - **Chat** to ask questions.
   - **Quiz** to test your understanding.
   - **Flashcards** to review important concepts.
   - **Summary** to review the main ideas.
3. Use **All tools** to switch between tools.
4. Open **My files** to return to your saved documents.

On phones, tap **»** to open the navigation menu.

Scanned PDFs may require OCR.
Always check important answers against your original study material.
        """
    )
