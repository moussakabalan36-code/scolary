"""AI PDF Chatbot: chat with PDF files (Groq online)."""

import hashlib
import hmac
import json
import math
import random
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF
import requests
import streamlit as st

import chatpics
import effects
import exporter
import extras
import mindmap
import ocr
import plan
import progress
import slides
import store
import talk
import ui
import video
import visuals
from flashcards import render_flashcards
import demo_app
import scolary_labs as labs

# =========================================================
# Settings
# =========================================================
GROQ_MODEL = "openai/gpt-oss-120b"
FALLBACK_MODEL = "openai/gpt-oss-20b"  # Used when the main model is busy; "" disables
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_TOKENS = 4096      # Includes the model's reasoning
REQUEST_TIMEOUT = 60   # Seconds without a reply before giving up
CHUNK_SIZE = 220       # Words per chunk
CHUNK_OVERLAP = 30     # Words shared by consecutive chunks
TOP_K = 3              # Chunks sent to the model
HISTORY_LIMIT = 2      # Previous messages sent to the model
QUIZ_CHUNKS = 2        # Chunks used to generate a quiz (local model)
ONLINE_QUIZ_CHUNKS = 3  # Online models can read more
CSS_PATH = Path(__file__).with_name("style.css")

SYSTEM_PROMPT = (
    "You are a precise study assistant. "
    "Answer using only the file excerpts provided; they may be in a different "
    "language from the question, so translate the ideas when needed. "
    "Understand any language, spoken dialects, Arabic written in Latin letters, "
    "spelling mistakes and different ways of asking the same thing. "
    "If the student asks for a language, use it. Otherwise reply in the language "
    "of the question. "
    "If the answer is not in the excerpts, say you cannot find it. "
    "Be brief and direct. Mention page or slide numbers when helpful. "
    "Never invent names, dates or facts that are not in the excerpts. "
    "The student reads on a phone: do not use tables for questions or long text. "
    "Write multiple-choice questions one under another: the question in bold, "
    "then each choice as its own list item, with a blank line between questions. "
    "Put all the correct answers together at the end."
)

EXAM_WORDS = re.compile(
    r"\bmcqs?\b|\bqcm\b|\bquiz(zes)?\b|\bexams?\b|امتحان|اختبار|اختيار من متعدد", re.IGNORECASE
)

# Comfortable reading on phones, and right-to-left text for Arabic
MOBILE_CSS = """
<style>
[data-testid="stChatMessage"] :is(p, li, h1, h2, h3, h4, td, th),
[class*="st-key-quiz_area"] p {
    unicode-bidi: plaintext;
    text-align: start;
}
[data-testid="stChatMessage"] :is(h1, h2, h3) { font-size: 1.1rem; }
[data-testid="stChatMessage"] table { display: block; overflow-x: auto; font-size: 0.85rem; }
[data-testid="stChatMessage"] :is(td, th) { padding: 0.35rem 0.5rem; }

/* Quiz: one card for each question, large easy-to-tap choices */
[class*="st-key-quiz_area"] [data-testid="stWidgetLabel"] p {
    font-size: 1rem;
    line-height: 1.7;
}
[class*="st-key-q_"] [data-testid="stWidgetLabel"] p { font-weight: 600; }
[class*="st-key-q_"], [class*="st-key-q_"] [role="radiogroup"] { width: 100%; }
[class*="st-key-q_"] [role="radiogroup"] label {
    width: 100%;
    margin: 0 0 0.45rem 0;
    padding: 0.6rem 0.75rem;
    border: 1px solid var(--border);
    border-radius: 12px;
}
[class*="st-key-q_"] [role="radiogroup"] label:has(input:checked) {
    border-color: var(--accent);
    background: var(--accent-soft);
}
[class*="st-key-c_"] [data-testid="stWidgetLabel"] p {
    font-size: 0.85rem;
    color: var(--muted);
}
@media (max-width: 768px) {
    [data-testid="stChatMessage"] { padding: 0.6rem 0.7rem; }
    [data-testid="stChatMessage"] p, [data-testid="stChatMessage"] li { font-size: 0.95rem; }
    [class*="st-key-quiz_area"] [data-testid="stForm"] { padding: 0; border: none; }
}
</style>
"""

st.set_page_config(
    page_title="AI PDF Chatbot",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =========================================================
# Secrets and password
# =========================================================
def get_secret(name: str, default: str = "") -> str:
    """Read a value from Streamlit secrets, if present."""
    try:
        return str(st.secrets.get(name, default))
    except FileNotFoundError:  # No secrets file (local run)
        return default


def check_password() -> bool:
    """Show the login screen; return True once the password is correct."""
    password = get_secret("APP_PASSWORD")
    if not password:
        # Never expose an API key without protection
        if provider_name() != "ollama":
            st.error("Add APP_PASSWORD to the app secrets to run it.")
            return False
        return True
    if st.session_state.get("authenticated"):
        return True

    with st.form("login"):
        entered = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", type="primary")
    if submitted:
        if hmac.compare_digest(entered.encode(), password.encode()):
            st.session_state.authenticated = True
            st.rerun()
        time.sleep(1)  # Slow down password guessing
        st.error("Incorrect password.")
    return False


# =========================================================
# User interface
# =========================================================
def load_css(path: Path) -> None:
    """Read the CSS file and apply it to the app."""
    if not path.exists():
        st.warning(f"Style file not found: {path.name}")
        return
    css = path.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# =========================================================
# PDF processing
# =========================================================
def split_into_chunks(
    text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[str]:
    """Split text into overlapping chunks."""
    words = text.split()
    step = chunk_size - overlap
    return [
        " ".join(words[start:start + chunk_size])
        for start in range(0, len(words), step)
        if start == 0 or start + overlap < len(words)
    ]


def fix_arabic(text: str) -> str:
    """Turn the joined letter shapes found in some PDFs into normal Arabic letters."""
    return re.sub(
        r"[\uFB50-\uFDFF\uFE70-\uFEFC]+",
        lambda match: unicodedata.normalize("NFKC", match.group()),
        text,
    )


@st.cache_data(show_spinner=False)
def process_pdf(file_bytes: bytes, ocr_languages: str = "") -> dict:
    """Extract and chunk the text, keeping page numbers."""
    with fitz.open(stream=file_bytes, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("This file is password protected.")

        reader = ocr.Reader(ocr_languages) if ocr_languages else None
        chunks, word_count = [], 0
        for number, page in enumerate(pdf, start=1):
            text = page.get_text()
            if reader:
                text = reader.page(page, text)
            text = fix_arabic(text)
            word_count += len(text.split())
            chunks.extend(
                {"page": number, "text": chunk}
                for chunk in split_into_chunks(text)
            )

        return {
            "pages": pdf.page_count, "words": word_count, "chunks": chunks,
            "ocr_note": reader.summary() if reader else "",
        }


def tokenize(text: str) -> list[str]:
    """Tokenize text; ignore accents, Arabic diacritics and hamza forms."""
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(char) and char != "\u0640"
    )
    return [
        word[2:] if word.startswith("\u0627\u0644") and len(word) > 4 else word
        for word in re.findall(r"\w+", text)
        if len(word) > 1
    ]


def find_relevant_chunks(
    query: str, chunks: list[dict], top_k: int = TOP_K
) -> list[dict]:
    """Pick the chunks sharing the most relevant words with the query."""
    counts = [Counter(tokenize(chunk["text"])) for chunk in chunks]
    terms = set(tokenize(query))
    doc_freq = {term: sum(term in count for count in counts) for term in terms}

    scores = []
    for index, count in enumerate(counts):
        score = sum(
            math.log(1 + len(chunks) / doc_freq[term])
            * count[term] / (count[term] + 1.5)
            for term in terms
            if count[term]
        )
        scores.append((score, index))

    best = [i for score, i in sorted(scores, key=lambda s: -s[0])[:top_k] if score]
    # No match (e.g. a summary request): take parts spread across the file
    step = max(1, math.ceil(len(chunks) / top_k))
    selected = sorted(best) if best else range(0, len(chunks), step)
    return [chunks[i] for i in selected]


# =========================================================
# Model connection
# =========================================================
def provider_name() -> str:
    """The online service that runs the model."""
    return "groq"


def model_name() -> str:
    return GROQ_MODEL


def strict_schema(schema: dict) -> dict:
    """Adapt a JSON schema to Groq's strict mode."""
    result = {k: v for k, v in schema.items() if k not in ("minItems", "maxItems")}
    if "properties" in result:
        result["properties"] = {
            name: strict_schema(part) for name, part in result["properties"].items()
        }
        result["required"] = list(result["properties"])
        result["additionalProperties"] = False
    if "items" in result:
        result["items"] = strict_schema(result["items"])
    return result


def stream_groq(messages: list[dict], temperature: float, schema: dict | None):
    """Get an answer from gpt-oss on Groq.

    Chat answers are streamed. Groq cannot stream structured (JSON) answers,
    so those arrive in one piece.
    """
    api_key = get_secret("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Add GROQ_API_KEY to the app secrets.")

    request = {
        # Send only the fields the API accepts (history also stores sources)
        "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        "temperature": temperature,
        "max_completion_tokens": MAX_TOKENS,
        "reasoning_effort": "medium" if schema else "low",
        "include_reasoning": False,
        "stream": not schema,
    }
    if schema:
        request["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "result", "strict": True, "schema": strict_schema(schema),
            },
        }

    models = [model for model in (GROQ_MODEL, FALLBACK_MODEL) if model]
    for model in models:
        response = requests.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={**request, "model": model},
            stream=not schema,
            timeout=REQUEST_TIMEOUT,
        )
        # Busy or over the limit: try the next model
        if response.status_code not in (429, 500, 502, 503) or model == models[-1]:
            break
        response.close()

    received = False
    with response:
        if response.status_code != 200:
            raise RuntimeError(f"Groq error {response.status_code}: {response.text[:300]}")
        if schema:
            piece = response.json()["choices"][0]["message"]["content"]
            if piece:
                received = True
                yield piece
        else:
            for line in response.iter_lines():
                line = line.decode("utf-8")  # Keeps Arabic text correct
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                data = json.loads(line[6:])
                if "error" in data:
                    raise RuntimeError(f"Groq error: {data['error']}")
                for choice in data.get("choices", []):
                    piece = choice.get("delta", {}).get("content")
                    if piece:
                        received = True
                        yield piece

    if not received:
        raise RuntimeError("The model returned no answer.")


def is_looping(text: str, repeats: int = 3) -> bool:
    """True when the text ends with the same passage several times in a row."""
    for size in range(15, min(400, len(text) // repeats) + 1):
        tail = text[-size:]
        # Ignore table borders and similar runs of symbols
        if sum(char.isalnum() for char in tail) < 8:
            continue
        if text.endswith(tail * repeats):
            return True
    return False


def stream_model(messages: list[dict], temperature: float, schema: dict | None = None):
    """Use gpt-oss for every AI operation."""
    stream = stream_groq(messages, temperature, schema)
    text = ""

    try:
        for piece in stream:
            text += piece
            yield piece

            if is_looping(text):
                break

    finally:
        stream.close()


def build_messages(question: str, sources: list[dict], history: list[dict]) -> list[dict]:
    context = "\n\n".join(f"[{source_label(s)}]\n{s['text']}" for s in sources)
    user_prompt = f"FILE EXCERPTS:\n{context}\n\nQUESTION:\n{question}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        *[{"role": m["role"], "content": m["content"]} for m in history[-HISTORY_LIMIT:]],
        {"role": "user", "content": user_prompt},
    ]


def search_words(question: str, chunks: list[dict]) -> str:
    """Ask an online model for search words in the file's language.

    This finds the right passages when the question uses another language or
    different wording. The local model skips it to stay fast.
    """
    if provider_name() == "ollama" or not chunks:
        return ""
    # An extra request is slow: skip it when the file already has these words
    words = {word for word in tokenize(question) if len(word) > 3}
    found = words & {word for chunk in chunks for word in tokenize(chunk["text"])}
    if words and len(found) >= len(words) / 2:
        return ""
    prompt = (
        "Turn the student's question into up to 12 search keywords, written in the "
        "language of the FILE SAMPLE. Include synonyms. Reply with the keywords only.\n"
        f"FILE SAMPLE: {chunks[len(chunks) // 2]['text'][:300]}\n"
        f"QUESTION: {question}"
    )
    try:
        return "".join(stream_model([{"role": "user", "content": prompt}], 0.0))
    except (requests.RequestException, RuntimeError, ValueError, KeyError):
        return ""  # Search with the original words instead


def source_label(source: dict) -> str:
    return source.get("label") or f"Page {source['page']}"


def render_sources(sources: list[dict]) -> None:
    with st.expander("Passages sent to the model"):
        for source in sources:
            st.caption(source_label(source))
            preview = source["text"][:300]
            st.text(preview + ("..." if len(source["text"]) > 300 else ""))


# =========================================================
# Quizzes
# =========================================================
QUIZ_PROMPTS = {
    "English": (
        "You are an experienced teacher. Write {count} different multiple-choice "
        "questions in English, based only on the PDF excerpts below.\n"
        "Difficulty: {level}\n"
        "Rules:\n"
        "1. Ask about the important ideas: meaning, causes, steps, differences.\n"
        "2. Never ask about page numbers, titles, author names, dates of "
        "publication or the layout of the file.\n"
        "3. Each question must make sense on its own. Do not write "
        "'in the text' or 'in the excerpt'.\n"
        "4. Exactly one answer is correct, and the excerpts support it.\n"
        "5. The three wrong answers are believable, on the same subject, and "
        "about as long as the correct one.\n"
        "6. Use clear, short sentences."
    ),
    "Arabic": (
        "أنت معلم خبير. اكتب {count} أسئلة مختلفة من نوع الاختيار من متعدد "
        "باللغة العربية الفصحى، اعتماداً فقط على المقاطع المأخوذة من الملف.\n"
        "المستوى: {level}\n"
        "القواعد:\n"
        "1. اسأل عن الأفكار المهمة: المعنى والأسباب والخطوات والفروق.\n"
        "2. لا تسأل أبداً عن أرقام الصفحات أو العناوين أو أسماء المؤلفين أو "
        "تاريخ النشر أو شكل الملف.\n"
        "3. يجب أن يكون كل سؤال مفهوماً وحده، دون عبارة «في النص» أو «في المقطع».\n"
        "4. إجابة واحدة فقط صحيحة، وتدعمها المقاطع.\n"
        "5. الإجابات الثلاث الخاطئة مقنعة ومن الموضوع نفسه وطولها قريب من "
        "طول الإجابة الصحيحة.\n"
        "6. استعمل جملاً قصيرة وواضحة."
    ),
}
LEVELS = {
    "English": {
        "easy": "easy - a key definition or fact",
        "medium": "medium - explain why or how",
        "hard": "hard - compare ideas or apply one to a new situation",
    },
    "Arabic": {
        "easy": "سهل - تعريف أو معلومة أساسية",
        "medium": "متوسط - اشرح لماذا أو كيف",
        "hard": "صعب - قارن بين فكرتين أو طبّق فكرة على موقف جديد",
    },
}


LANGUAGES = [
    "Same as file", "English", "Arabic", "French", "Spanish", "German", "Turkish",
]


def quiz_rules(count: int, level: str, language: str) -> str:
    """Arabic and English have their own rules; other languages adapt English."""
    key = language if language in QUIZ_PROMPTS else "English"
    rules = QUIZ_PROMPTS[key].format(count=count, level=LEVELS[key][level])
    if language not in QUIZ_PROMPTS:
        target = ("the same language as the excerpts"
                  if language == "Same as file" else language)
        rules = rules.replace("questions in English", f"questions in {target}")
        rules += f"\nWrite the questions, answers and explanations in {target}."
    return rules


def useful_chunks(chunks: list[dict]) -> list[dict]:
    """Skip covers, contents pages and other parts with little real text."""
    good = []
    for chunk in chunks:
        words = chunk["text"].split()
        real = sum(any(char.isalpha() for char in word) for word in words)
        if real >= 60 and real / len(words) >= 0.75:
            good.append(chunk)
    return good or chunks  # Short files: use everything


def generate_quiz(
    chunks: list[dict], count: int, level: str, language: str, explain: bool, on_progress
) -> list[dict]:
    """Generate multiple-choice questions from random parts of the file."""
    usable = useful_chunks(chunks)
    size = QUIZ_CHUNKS if provider_name() == "ollama" else ONLINE_QUIZ_CHUNKS
    sample = random.sample(usable, min(size, len(usable)))
    sample.sort(key=lambda chunk: chunk["page"])
    context = "\n\n".join(f"[{source_label(c)}]\n{c['text']}" for c in sample)

    text = {"type": "string"}
    question_schema = {
        "type": "object",
        "properties": {
            "question": text,
            "correct_answer": text,
            "wrong_answers": {"type": "array", "items": text, "minItems": 3, "maxItems": 3},
            "explanation": text,
        },
        "required": ["question", "correct_answer", "wrong_answers"],
    }
    if explain:
        question_schema["required"].append("explanation")
    else:
        del question_schema["properties"]["explanation"]
    schema = {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": question_schema,
                "minItems": count,
                "maxItems": count,
            }
        },
        "required": ["questions"],
    }
    rules = quiz_rules(count, level, language)
    if explain:
        rules += ("\nأضف شرحاً لا يتجاوز 15 كلمة." if language == "Arabic"
                  else "\nAdd an explanation of at most 15 words.")
    prompt = f"{rules}\nRespond in JSON.\n\nFILE EXCERPTS:\n{context}"
    raw = ""
    messages = [{"role": "user", "content": prompt}]
    for piece in stream_model(messages, 0.3, schema):
        raw += piece
        # Each question reaches this field once
        on_progress(min(raw.count('"wrong_answers"'), count))
    try:
        return parse_quiz(raw)[:count]
    except json.JSONDecodeError:
        raise ValueError("The model's reply was incomplete. Try fewer questions.")


def parse_quiz(raw: str) -> list[dict]:
    """Validate the questions and shuffle the options."""
    questions, seen = [], set()
    for item in json.loads(raw)["questions"]:
        correct = item["correct_answer"].strip()
        options = [correct] + [answer.strip() for answer in item["wrong_answers"]]
        # Skip incomplete questions or duplicate options
        valid = len(options) == 4 and len(set(options)) == 4 and all(options)
        if not valid or not item["question"].strip():
            continue
        key = " ".join(item["question"].lower().split())
        if key in seen:  # Skip repeated questions
            continue
        seen.add(key)
        random.shuffle(options)
        questions.append({
            "question": item["question"].strip(),
            "options": options,
            "answer": correct,
            "explanation": item.get("explanation", "").strip(),
        })
    if not questions:
        raise ValueError("The model produced no valid questions. Try again.")
    return questions


CONFIDENCE = ["Sure", "Not sure", "Guessing"]
GROUPS = {  # In the order they are shown
    "illusion": "🚨 False confidence",
    "learn": "📘 To learn",
    "shaky": "🟡 Needs practice",
    "mastered": "✅ Mastered",
}


def classify(correct: bool, confidence: str) -> str:
    """Group a result by correctness and how sure the student was."""
    if confidence == "Sure":
        return "mastered" if correct else "illusion"
    return "shaky" if correct else "learn"


def retry_questions(questions: list[dict], key: str) -> None:
    """Start a new round with the given questions and reshuffled options."""
    fresh = [
        {**q, "options": random.sample(q["options"], len(q["options"]))}
        for q in questions
    ]
    st.session_state.quiz_number = st.session_state.get("quiz_number", 0) + 1
    st.session_state[key] = {"questions": fresh, "answers": None}


def render_quiz(chunks: list[dict]) -> None:
    col1, col2, col3 = st.columns(3)
    count = col1.selectbox("Questions", [3, 5, 10], index=0)
    level = col2.selectbox("Difficulty", ["Easy", "Medium", "Hard"], index=1)
    language = col3.selectbox("Language", LANGUAGES, index=1)

    explain = st.checkbox("Add explanations (slower)", value=False)

    if st.button("✨ Create quiz", type="primary"):
        try:
            bar = st.progress(0.0, text="Reading the text...")

            def show_progress(done: int) -> None:
                bar.progress(done / count, text=f"Prepared {done} of {count}")

            questions = generate_quiz(
                chunks, count, level.lower(), language, explain, show_progress
            )
            bar.empty()
            # A new number per quiz so answers start empty
            st.session_state.quiz_number = st.session_state.get("quiz_number", 0) + 1
            st.session_state.quiz = {"questions": questions, "answers": None}
        except requests.ConnectionError:
            st.error("Could not reach the model. Check your internet connection.")
        except requests.Timeout:
            st.error("The model took too long. Try fewer questions.")
        except (requests.RequestException, RuntimeError, ValueError,
                KeyError, TypeError, AttributeError) as error:
            st.error(f"Could not create the quiz: {error}")

    if st.session_state.get("quiz"):
        st.divider()
        render_round("quiz")


def render_round(key: str) -> None:
    """Show the questions stored under 'key', then their results."""
    quiz = st.session_state[key]
    st.session_state.setdefault("quiz_number", 0)
    extras.render_export(key, quiz["questions"])
    if quiz["answers"] is None and st.session_state.get("instant_on", True):
        number = st.session_state.quiz_number
        with st.container(key=f"quiz_area_{key}"):
            finished = effects.instant_round(quiz, number, CONFIDENCE)
        if finished:
            quiz["answers"], quiz["confidence"] = quiz["given"], quiz["sure"]
            quiz["celebrate"] = True
            progress.save_result(quiz["questions"], quiz["answers"], quiz["confidence"])
            st.rerun()
        return
    if quiz["answers"] is None:
        number = st.session_state.quiz_number
        with st.container(key=f"quiz_area_{key}"), st.form(f"quiz_{number}"):
            answers, confidence = [], []
            total = len(quiz["questions"])
            for i, q in enumerate(quiz["questions"], start=1):
                with st.container(border=True):
                    st.caption(f"Question {i} of {total}")
                    answers.append(st.radio(
                        q["question"], q["options"],
                        index=None, key=f"q_{number}_{i}",
                    ))
                    confidence.append(st.radio(
                        "How sure are you?", CONFIDENCE,
                        index=None, horizontal=True, key=f"c_{number}_{i}",
                    ))
            submitted = st.form_submit_button("Check answers", type="primary")
        if submitted:
            if None in answers or None in confidence:
                st.warning("Answer every question and choose how sure you are.")
            else:
                quiz["answers"] = answers
                quiz["confidence"] = confidence
                quiz["celebrate"] = True
                progress.save_result(quiz["questions"], answers, confidence)
                st.rerun()
        return

    results = [
        (q, answer, classify(answer == q["answer"], sure))
        for q, answer, sure in zip(quiz["questions"], quiz["answers"], quiz["confidence"])
    ]
    score = sum(answer == q["answer"] for q, answer, _ in results)
    effects.finish_message(quiz, score, len(results))
    st.metric("Your score", f"{score} / {len(results)}")
    st.progress(score / len(results))

    st.markdown("#### Your knowledge map")
    for column, (group, label) in zip(st.columns(4), GROUPS.items()):
        column.metric(label, sum(g == group for _, _, g in results))
    illusions = sum(g == "illusion" for _, _, g in results)
    if illusions:
        st.warning(
            f"You were sure about {illusions} wrong answer(s). Review these first, "
            "then explain each idea in your own words."
        )

    order = list(GROUPS)
    ordered = sorted(results, key=lambda r: order.index(r[2]))
    for i, (q, answer, group) in enumerate(ordered):
        mood = "ok" if answer == q["answer"] else "no"
        with st.container(border=True, key=f"res_{mood}_{key}_{i}"):
            st.caption(GROUPS[group])
            st.markdown(f"**{q['question']}**")
            if answer == q["answer"]:
                st.success(f"✅ Correct: {answer}")
            else:
                st.error(f"❌ Your answer: {answer}")
                st.info(f"Correct answer: {q['answer']}")
            if q["explanation"]:
                st.caption(q["explanation"])

    # Mistakes first: confident ones, then the rest
    mistakes = [
        q for q, answer, group in sorted(results, key=lambda r: order.index(r[2]))
        if answer != q["answer"]
    ]
    left, right = st.columns(2)
    if mistakes:
        left.button(
            f"🎯 Retry mistakes ({len(mistakes)})", type="primary",
            on_click=retry_questions, args=(mistakes, key),
        )
    right.button(
        "🔁 Retry all", on_click=retry_questions, args=(quiz["questions"], key)
    )


# =========================================================
# Application
# =========================================================
def apply_theme() -> None:
    """Load the light or dark theme chosen in Settings."""
    if "light_mode" not in st.session_state:
        # The address keeps the choice after a page refresh
        st.session_state.light_mode = st.query_params.get("theme") == "light"
    light = st.session_state.light_mode
    st.query_params["theme"] = "light" if light else "dark"
    if light:
        load_css(CSS_PATH.with_name("light.css"))


def add_document(uploaded) -> None:
    """Process an uploaded file and open it."""
    file_bytes = uploaded.getvalue()
    if len(file_bytes) > ui.MAX_UPLOAD_MB * 1024 * 1024:
        st.error(f"The file is larger than {ui.MAX_UPLOAD_MB}MB.")
        return
    try:
        languages = ocr.installed_languages()
        with st.spinner("Analyzing the file... Pictures take longer."):
            if uploaded.name.lower().endswith(".pptx"):
                reader = ocr.Reader(languages) if languages else None
                document = slides.process_slides(
                    file_bytes, split_into_chunks, CHUNK_SIZE, reader
                )
                document["ocr_note"] = reader.summary() if reader else ""
            else:
                document = process_pdf(file_bytes, languages)
    except ValueError as error:
        st.error(str(error))
        return
    except Exception:
        st.error("Could not read the file. Make sure it is a valid PDF or PowerPoint.")
        return

    if not document["chunks"]:
        if not languages:
            st.warning("No text found. To read pictures, run: python setup_ocr.py")
        else:
            st.warning(f"No readable text found. {document['ocr_note']}")
        return

    doc_id = hashlib.sha256(file_bytes).hexdigest()
    st.session_state.docs.setdefault(
        doc_id,
        {"name": uploaded.name, "document": document, "messages": [], "opened": 0},
    )
    st.session_state.docs[doc_id]["file"] = file_bytes  # For the video pictures
    ui.open_document(doc_id)
    st.session_state.uploader_key += 1  # Empty the uploader
    st.rerun()


COMPARE_PROMPT = ("Compare these files: the main ideas they share and how they "
                  "differ. Answer in the language of the files.")


def chat_chunks(doc: dict) -> tuple[list[dict], list[dict]]:
    """Passages of the open file plus the files chosen with it, and the files' groups."""
    own = doc["document"]["chunks"]
    others = [st.session_state.docs[i] for i in doc.get("also", [])
              if i in st.session_state.docs and st.session_state.docs[i] is not doc]
    if not others:
        return own, []
    groups = [
        [{**c, "label": f"{d['name']} - {source_label(c)}"} for c in d["document"]["chunks"]]
        for d in [doc, *others]
    ]
    return [c for group in groups for c in group], groups


def compare_sources(groups: list[list[dict]], per_file: int = 2) -> list[dict]:
    """A few passages from every file, spread over each file."""
    picked = []
    for group in groups:
        usable = useful_chunks(group)
        picked.extend(usable[::max(1, math.ceil(len(usable) / per_file))][:per_file])
    return picked


def ask_once(doc: dict, question: str, rules: str = "") -> str:
    """One complete answer (used by the voice page, which does not stream)."""
    chunks, _ = chat_chunks(doc)
    history = doc["messages"]
    previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    extra = search_words(f"{previous}\n{question}".strip(), chunks)
    sources = find_relevant_chunks(f"{previous} {question} {extra}", chunks)
    messages = build_messages(question + rules, sources, history)
    return "".join(stream_model(messages, st.session_state.get("temperature", 0.3))).strip()


def render_file_picker(doc: dict) -> None:
    """Let the student ask about several files together."""
    docs = st.session_state.docs
    others = [i for i in ui.recent_ids() if docs[i] is not doc]
    if not others:
        return
    mine = [i for i in doc.get("also", []) if i in docs]
    key = f"also_{st.session_state.current[:12]}"
    st.session_state.setdefault(key, mine)
    with st.expander(f"📚 Ask about more files ({len(mine)} added)"):
        chosen = st.multiselect(
            "Add files to this chat", others, key=key,
            format_func=lambda i: docs[i]["name"],
        )
        doc["also"] = chosen
        if chosen:
            st.button("⚖️ Compare the files", key="compare_files",
                      on_click=ui.ask_question, args=(COMPARE_PROMPT,))
            st.caption("Pictures are not added to answers about several files.")


def render_chat(doc: dict) -> None:
    render_file_picker(doc)
    chunks, groups = chat_chunks(doc)
    history = doc["messages"]

    for message in history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            chatpics.render(message.get("pictures"))
            if message.get("sources"):
                render_sources(message["sources"])

    typed = st.chat_input("Ask about your file...")
    pending = st.session_state.pop("pending", None)
    question = typed or pending
    if not question:
        asked = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        if EXAM_WORDS.search(asked):
            st.button(
                "📝 Open the interactive quiz", type="primary",
                on_click=ui.set_mode, args=("📝 Quiz",),
            )
        extras.render_suggestions()
        return

    with st.chat_message("user"):
        st.markdown(question)

    focus = st.session_state.get("focus")
    if focus and question == focus["prompt"] and not groups:
        # A study-plan day: use the passages from its pages
        sources = plan.focus_chunks(chunks, focus["from"], focus["to"], TOP_K + 1)
    elif groups and question == COMPARE_PROMPT:
        sources = compare_sources(groups)
    elif (question == ui.SUMMARY_PROMPT or question in extras.SUGGESTIONS.values()
            or EXAM_WORDS.search(question)):
        # Take parts spread across the whole file
        usable = useful_chunks(chunks)
        sources = usable[::max(1, math.ceil(len(usable) / TOP_K))]
    else:
        previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        with st.spinner("Searching the file..."):
            extra = search_words(f"{previous}\n{question}".strip(), chunks)
        sources = find_relevant_chunks(f"{previous} {question} {extra}", chunks)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking..."):
                stream = stream_model(
                    build_messages(question, sources, history),
                    st.session_state.temperature,
                )
                first = next(stream, "")

            def full_stream():
                yield first
                yield from stream

            answer = st.write_stream(full_stream())
        except requests.ConnectionError:
            st.error("Could not reach the model. Check your internet connection.")
            return
        except requests.Timeout:
            st.error("The model took too long. Please try again.")
            return
        except (requests.RequestException, RuntimeError, ValueError) as error:
            st.error(f"Something went wrong: {error}")
            return

        shown = []
        # No pictures for exams: they could give the answers away
        if (st.session_state.get("chat_pictures_on", True) and not groups
                and not EXAM_WORDS.search(question)):
            with st.spinner("Adding pictures..."):
                shown = chatpics.find_pictures(
                    doc, question, answer, sources, stream_model
                )
        render_sources(sources)

    history.extend([
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer, "sources": sources,
         "pictures": shown},
    ])
    st.rerun()


def render_workspace() -> None:
    """The tools of the open file: chat, quiz, flashcards and video."""
    doc = st.session_state.docs.get(st.session_state.current)
    if not doc:
        ui.go("Home")
        st.rerun()
        return

    document = doc["document"]
    mode = st.session_state.setdefault("mode", ui.HUB)
    if mode not in ui.MODE_TITLES:
        ui.render_file_header(doc, model_name())
        if document.get("ocr_note"):
            st.caption(f"🔎 {document['ocr_note']}")
        ui.render_tools(
            actions={"tool_3d": (visuals.open_lesson, ())},
            heading="What do you want to do?",
        )
        return

    ui.render_tool_bar(mode, doc["name"])
    if mode == "📝 Quiz":
        render_quiz(document["chunks"])
    elif mode == "🃏 Flashcards":
        render_flashcards(useful_chunks(document["chunks"]), stream_model, LANGUAGES)
    elif mode == "🎬 Video":
        limit = QUIZ_CHUNKS if provider_name() == "ollama" else ONLINE_QUIZ_CHUNKS + 1
        video.render_video(
            doc, useful_chunks(document["chunks"]), stream_model, LANGUAGES, limit
        )
    elif mode == "🗓️ Plan":
        plan.render_plan(doc, document["chunks"])
    elif mode == "🧠 Mind map":
        limit = QUIZ_CHUNKS if provider_name() == "ollama" else ONLINE_QUIZ_CHUNKS + 1
        mindmap.render_mindmap(doc, useful_chunks(document["chunks"]), stream_model,
                               LANGUAGES, limit)
    elif mode == "📤 Export":
        exporter.render_export(doc)
    elif mode == "🎙️ Talk":
        talk.render_talk(doc, get_secret, model_name(), ask_once, LANGUAGES)
    else:
        render_chat(doc)



# =========================================================
# Application pages
# =========================================================

def show_page() -> None:
    page = st.session_state.page

    if page == "Home":
        uploaded = ui.render_home(is_cloud=provider_name() != "ollama")
        if uploaded is not None:
            add_document(uploaded)

    elif page == "Documents":
        ui.render_documents()

    elif page == "Explore":
        ui.render_back()
        visuals.render_page(stream_model, find_relevant_chunks, LANGUAGES)

    elif page == "Progress":
        ui.render_back()
        progress.render_progress(render_round)

    elif page == "Chat History":
        ui.render_history()

    elif page == "Settings":
        ui.render_settings(model_name())

    elif page == "Help":
        ui.render_help()

    else:
        render_workspace()


# =========================================================
# Independent AI Chat
# =========================================================

GENERAL_CHAT_PROMPT = (
    "You are Scolary, a helpful and intelligent AI assistant. "
    "Answer questions clearly and accurately. "
    "Understand different languages and dialects. "
    "Reply in the language used by the user unless requested otherwise. "
    "Explain difficult concepts step by step when necessary. "
    "Do not claim that you have read a PDF when no PDF is provided."
)


def render_ai_chat() -> None:
    st.title("💬 AI Chat")
    st.caption(f"Powered by {model_name()} · {provider_name().upper()}")

    if st.button("＋ New chat", key="new_general_chat"):
        st.session_state.ai_chat_messages = []
        st.rerun()

    history = st.session_state.setdefault("ai_chat_messages", [])

    for message in history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    question = st.chat_input("Ask Scolary anything...")

    if not question:
        return

    with st.chat_message("user"):
        st.markdown(question)

    messages = [
        {"role": "system", "content": GENERAL_CHAT_PROMPT},
        *history[-12:],
        {"role": "user", "content": question},
    ]

    with st.chat_message("assistant"):
        try:
            answer = st.write_stream(
                stream_model(
                    messages,
                    st.session_state.get("temperature", 0.3)
                )
            )

        except requests.ConnectionError:
            st.error("Could not reach the model. Check your internet connection.")
            return

        except requests.Timeout:
            st.error("The model took too long. Please try again.")
            return

        except (requests.RequestException, RuntimeError, ValueError) as error:
            st.error(f"Something went wrong: {error}")
            return

    history.extend([
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
    ])

    st.rerun()


# =========================================================
# Main application
# =========================================================

def page_turn(section: str) -> None:
    """Flip a paper sheet like a book page whenever the student changes page."""
    page = st.session_state.get("page", "Home")
    mode = st.session_state.get("mode", "") if page == "Workspace" else ""
    where = (section, page, mode)

    if "turn_where" not in st.session_state:
        # First visit: the book cover opens instead (see style.css)
        st.session_state.turn_where = where
        st.session_state.turn_count = 0
    elif st.session_state.turn_where != where:
        st.session_state.turn_where = where
        st.session_state.turn_count += 1

    count = st.session_state.turn_count
    if count:
        # The class alternates so the animation restarts on every page change
        st.markdown(
            f'<div class="turn-sheet t{count % 2}"></div>',
            unsafe_allow_html=True,
        )


def main() -> None:
    load_css(CSS_PATH)

    if not check_password():
        return

    st.markdown(MOBILE_CSS, unsafe_allow_html=True)

    ui.init_state()

    # Initialize session state
    st.session_state.setdefault("page", "Home")
    st.session_state.setdefault("uploader_key", 0)
    st.session_state.setdefault("scolary_section", "Study with PDF")
    st.session_state.setdefault("ai_chat_messages", [])

    ui.render_sidebar()

    apply_theme()
    effects.load_styles()
    extras.render_timer()

    section = st.sidebar.radio(
        "Scolary",
        ["AI Chat", "Study with PDF"],
        key="scolary_section",
    )

    page_turn(section)

    try:
        if section == "AI Chat":
            render_ai_chat()

        else:
            show_page()

    finally:
        store.save()


if __name__ == "__main__":
    main()