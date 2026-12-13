"""Talk with your file: record a question, hear the answer.

The recording is turned into text by Groq (Whisper) or Gemini, the answer comes
from the normal chat, and edge-tts reads it aloud.
"""

import asyncio
import base64
import hashlib
import html
import json
import re

import requests
import streamlit as st

import voice
from video import VOICE_CODES

GROQ_AUDIO_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
WHISPER_MODEL = "whisper-large-v3-turbo"
MAX_SPOKEN_CHARS = 1500
SPOKEN_RULES = (
    "\n\n(Answer in {language}, as if speaking to a student: at most 120 words, short "
    "sentences, no lists, no tables, no symbols or markdown.)"
)


def transcribe_groq(key: str, audio: bytes, code: str) -> str:
    data = {"model": WHISPER_MODEL, "response_format": "json", "temperature": "0"}
    if code:
        data["language"] = code
    response = requests.post(
        GROQ_AUDIO_URL, headers={"Authorization": f"Bearer {key}"},
        files={"file": ("question.wav", audio, "audio/wav")}, data=data, timeout=60,
    )
    if response.status_code == 401:
        raise RuntimeError("Groq rejected the API key.")
    if response.status_code == 429:
        raise RuntimeError("Groq usage limit reached. Wait a minute, then try again.")
    response.raise_for_status()
    return response.json().get("text", "").strip()


def transcribe_gemini(key: str, model: str, audio: bytes) -> str:
    payload = {"contents": [{"role": "user", "parts": [
        {"text": "Write exactly what is said in this recording, in the language "
                 "spoken. Reply with the words only."},
        {"inline_data": {"mime_type": "audio/wav",
                         "data": base64.b64encode(audio).decode("ascii")}},
    ]}]}
    response = requests.post(
        f"{GEMINI_URL}/{model}:generateContent", headers={"x-goog-api-key": key},
        json=payload, timeout=60,
    )
    if response.status_code in (400, 403, 404):
        raise RuntimeError("Gemini could not read the recording. Check the key and model.")
    if response.status_code == 429:
        raise RuntimeError("Usage limit reached. Wait a minute, then try again.")
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def transcribe(audio: bytes, get_secret, model: str, language: str) -> str:
    """Groq's Whisper when there is a Groq key, otherwise Gemini."""
    code = VOICE_CODES.get(language, "")
    if get_secret("GROQ_API_KEY"):
        return transcribe_groq(get_secret("GROQ_API_KEY"), audio, code)
    if get_secret("GEMINI_API_KEY"):
        return transcribe_gemini(get_secret("GEMINI_API_KEY"), model, audio)
    raise RuntimeError("Voice questions need a Groq or Gemini key in secrets.toml.")


def clean_for_speech(text: str) -> str:
    """Remove Markdown marks that a voice would read out loud."""
    text = re.sub(r"[*_`#>|]+", " ", text)
    text = re.sub(r"\s*\n\s*", ". ", text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_SPOKEN_CHARS]


def speak(text: str, language: str, male: bool) -> bytes | None:
    """MP3 bytes of the text, or None when edge-tts is missing or offline."""
    if not voice.installed():
        return None
    code = VOICE_CODES.get(language) or ("ar" if re.search(r"[؀-ۿ]", text) else "en")
    chosen = voice.VOICES.get(code, voice.VOICES["en"])[int(male)]
    try:
        return asyncio.run(asyncio.wait_for(voice.speak(text, chosen), voice.TIMEOUT))
    except Exception:
        return None


def device_voice(text: str, language: str) -> str:
    """A button that reads the text with the phone's own voice."""
    code = VOICE_CODES.get(language, "")
    return (
        '<button id="b" style="font:16px system-ui;padding:10px 16px;border-radius:12px;'
        'border:1px solid #888;background:transparent;color:inherit;cursor:pointer">'
        '🔊 Read aloud</button><script>'
        f'const t={json.dumps(clean_for_speech(text))},l={json.dumps(code)};'
        'document.getElementById("b").onclick=()=>{speechSynthesis.cancel();'
        'const u=new SpeechSynthesisUtterance(t);if(l)u.lang=l;speechSynthesis.speak(u)};'
        '</script>'
    )


def show_html(markup: str, height: int) -> None:
    if hasattr(st, "iframe"):
        st.iframe(markup, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(markup, height=height)


def render_talk(doc: dict, get_secret, model: str, ask_once, languages: list[str]) -> None:
    """'ask_once(doc, question, rules)' returns the answer text for a question."""
    if not hasattr(st, "audio_input"):
        st.warning("Voice questions need a newer Streamlit. In the terminal run: "
                   "python -m pip install --upgrade streamlit")
        return
    col1, col2 = st.columns(2)
    language = col1.selectbox("Language", languages[1:], key="talk_language")
    voice_kind = col2.selectbox("Voice", ["Woman", "Man"], key="talk_voice")
    if not voice.installed():
        st.caption("For a natural voice, run once: python -m pip install edge-tts")

    audio = st.audio_input("Tap, ask your question, then tap stop", key="talk_audio")
    shown = st.session_state.get("talk_last")
    if audio is not None:
        data = audio.getvalue()
        fingerprint = hashlib.sha1(data).hexdigest()
        if not shown or shown["id"] != fingerprint:
            shown = None
            try:
                with st.spinner("Listening..."):
                    question = transcribe(data, get_secret, model, language)
                if not question:
                    st.warning("I could not hear any words. Try again, closer to the microphone.")
                else:
                    with st.spinner("Thinking..."):
                        answer = ask_once(doc, question, SPOKEN_RULES.format(language=language))
                    with st.spinner("Preparing the voice..."):
                        sound = speak(clean_for_speech(answer), language,
                                      voice_kind == "Man")
                    doc["messages"].extend([
                        {"role": "user", "content": question},
                        {"role": "assistant", "content": answer, "sources": [], "pictures": []},
                    ])
                    shown = {"id": fingerprint, "question": question, "answer": answer,
                             "sound": sound, "language": language}
                    st.session_state.talk_last = shown
            except requests.ConnectionError:
                st.error("Could not reach the service. Check your internet.")
            except requests.Timeout:
                st.error("It took too long. Please try again.")
            except (requests.RequestException, RuntimeError, ValueError, KeyError,
                    IndexError, TypeError) as error:
                st.error(f"Something went wrong: {error}")

    if shown:
        with st.chat_message("user"):
            st.markdown(html.escape(shown["question"]))
        with st.chat_message("assistant"):
            st.markdown(shown["answer"])
            if shown["sound"]:
                st.audio(shown["sound"], format="audio/mpeg",
                         autoplay=not shown.get("played"))
                shown["played"] = True
            else:
                show_html(device_voice(shown["answer"], shown["language"]), 60)
    else:
        st.caption("Your question and the spoken answer appear here. "
                   "They are also saved in the chat.")