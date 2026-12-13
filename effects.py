"""Effects: sounds, animations, confetti and the one-question-at-a-time quiz."""

import html
import io
import math
import random
import struct
import wave
from functools import lru_cache

import streamlit as st

RATE = 22050
# Sound name -> notes as (frequency, seconds)
SOUNDS = {
    "correct": ((659, 0.09), (988, 0.22)),
    "wrong": ((233, 0.14), (175, 0.26)),
    "win": ((523, 0.12), (659, 0.12), (784, 0.12), (1047, 0.4)),
}
PRAISE = ["Correct!", "Great job!", "Excellent!", "Well done!", "You got it!"]

CSS = """
<style>
.fx-banner { text-align: center; font-size: 1.35rem; font-weight: 700; padding: 14px;
             border-radius: 14px; margin: 4px 0 12px; }
.fx-banner small { display: block; font-size: .9rem; font-weight: 500; margin-top: 4px; }
.fx-banner.good { background: rgba(46, 184, 114, .18); border: 1px solid #2EB872;
                  animation: fx-pop .55s ease; }
.fx-banner.bad { background: rgba(229, 83, 75, .16); border: 1px solid #E5534B;
                 animation: fx-shake .5s ease; }
.fx-option { padding: 11px 14px; border-radius: 12px; margin-bottom: 8px;
             line-height: 1.6; border: 1px solid rgba(128, 128, 128, .35);
             unicode-bidi: plaintext; text-align: start; }
.fx-option.right { background: rgba(46, 184, 114, .2); border-color: #2EB872;
                   animation: fx-glow 1s ease; }
.fx-option.chosen-wrong { background: rgba(229, 83, 75, .18); border-color: #E5534B;
                          animation: fx-shake .5s ease; }
.fx-option.other { opacity: .55; }
[class*="st-key-res_ok"] { animation: fx-pop .6s ease; }
[class*="st-key-res_no"] { animation: fx-shake .6s ease; }
.flashcard.front { animation: fx-turn-front .45s ease; }
.flashcard.back { animation: fx-turn-back .45s ease; }
[class*="st-key-sfx"] { position: absolute; width: 0; height: 0; overflow: hidden;
                        opacity: 0; }
.fx-confetti { position: fixed; inset: 0; overflow: hidden; pointer-events: none;
               z-index: 999999; }
.fx-confetti i { position: absolute; top: -5vh; width: 9px; height: 15px;
                 border-radius: 2px; animation: fx-fall linear forwards; }
@keyframes fx-pop { 0% { transform: scale(.85); opacity: 0; }
                    60% { transform: scale(1.04); opacity: 1; } 100% { transform: none; } }
@keyframes fx-shake { 0%, 100% { transform: none; } 20%, 60% { transform: translateX(-9px); }
                      40%, 80% { transform: translateX(9px); } }
@keyframes fx-glow { 0% { box-shadow: 0 0 0 0 rgba(46, 184, 114, .8); }
                     100% { box-shadow: 0 0 0 14px rgba(46, 184, 114, 0); } }
@keyframes fx-turn-front { from { transform: rotateX(-80deg); opacity: .2; }
                           to { transform: none; opacity: 1; } }
@keyframes fx-turn-back { from { transform: rotateY(90deg); opacity: .2; }
                          to { transform: none; opacity: 1; } }
@keyframes fx-fall { to { transform: translateY(115vh) rotate(720deg); opacity: .2; } }
@media (prefers-reduced-motion: reduce) {
  .fx-banner, .fx-option, [class*="st-key-res_"], .flashcard { animation: none !important; }
  .fx-confetti { display: none; }
}
</style>
"""


def load_styles() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


# =========================================================
# Sound and confetti
# =========================================================
@lru_cache(maxsize=None)
def sound(name: str) -> bytes:
    """Build a short WAV sound, so no sound files are needed."""
    samples = bytearray()
    for frequency, seconds in SOUNDS[name]:
        total = int(RATE * seconds)
        for i in range(total):
            # Fade in and out to avoid clicks
            volume = min(1.0, i / 200) * (1 - i / total)
            value = math.sin(2 * math.pi * frequency * i / RATE)
            samples += struct.pack("<h", int(value * volume * 12000))
    output = io.BytesIO()
    with wave.open(output, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(bytes(samples))
    return output.getvalue()


def play(name: str) -> None:
    if not st.session_state.get("sound_on", True):
        return
    with st.container(key=f"sfx_{name}"):
        st.audio(sound(name), format="audio/wav", autoplay=True)


def confetti() -> None:
    colours = ["#9AA5FF", "#2EB872", "#38C8D8", "#E5534B", "#8B7CF6", "#F5C542"]
    pieces = "".join(
        f'<i style="left:{random.uniform(0, 100):.1f}%;background:{random.choice(colours)};'
        f'animation-duration:{random.uniform(2.2, 3.8):.2f}s;'
        f'animation-delay:{random.uniform(0, .9):.2f}s"></i>'
        for _ in range(90)
    )
    st.markdown(f'<div class="fx-confetti">{pieces}</div>', unsafe_allow_html=True)


def banner(good: bool, title: str, note: str = "") -> None:
    st.markdown(
        f'<div class="fx-banner {"good" if good else "bad"}">{html.escape(title)}'
        f'<small>{html.escape(note)}</small></div>',
        unsafe_allow_html=True,
    )


def finish_message(quiz: dict, score: int, total: int) -> None:
    """The message at the end. Sound and confetti happen only once."""
    first_time = quiz.pop("celebrate", False)
    if score >= 0.8 * total:
        banner(True, "🏆 Excellent!", "You really know this lesson.")
        if first_time:
            confetti()
            play("win")
    elif score >= 0.5 * total:
        banner(True, "👏 Good work!", "Review your mistakes to reach the top.")
        if first_time:
            play("correct")
    else:
        banner(False, "💪 Keep going!", "Mistakes show you what to study next.")
        if first_time:
            play("wrong")


# =========================================================
# One question at a time
# =========================================================
def streak(questions: list[dict], answers: list[str]) -> int:
    """How many correct answers in a row, counting from the last one."""
    count = 0
    for question, answer in reversed(list(zip(questions, answers))):
        if answer != question["answer"]:
            break
        count += 1
    return count


def instant_round(quiz: dict, number: int, confidence_options: list[str]) -> bool:
    """Ask, then show right or wrong at once. True when the quiz is finished."""
    questions = quiz["questions"]
    given = quiz.setdefault("given", [])
    sure = quiz.setdefault("sure", [])
    checking = quiz.get("checking", False)
    index = len(given) - 1 if checking else len(given)
    question, total = questions[index], len(questions)

    st.progress(len(given) / total, text=f"Question {index + 1} of {total}")

    if not checking:
        with st.form(f"quiz_{number}_{index}"):
            answer = st.radio(
                question["question"], question["options"],
                index=None, key=f"q_{number}_{index + 1}",
            )
            confidence = st.radio(
                "How sure are you?", confidence_options,
                index=None, horizontal=True, key=f"c_{number}_{index + 1}",
            )
            submitted = st.form_submit_button("Check answer", type="primary")
        if submitted:
            if answer is None or confidence is None:
                st.warning("Choose an answer and how sure you are.")
            else:
                given.append(answer)
                sure.append(confidence)
                quiz["checking"] = True
                quiz["effect"] = "correct" if answer == question["answer"] else "wrong"
                st.rerun()
        return False

    answer = given[index]
    correct = answer == question["answer"]
    row = streak(questions, given)
    if correct:
        note = f"🔥 {row} correct in a row!" if row > 1 else "Keep it up."
        banner(True, "✅ " + PRAISE[index % len(PRAISE)], note)
    else:
        banner(False, "❌ Not quite", "The correct answer is shown in green.")
    effect = quiz.pop("effect", None)
    if effect:
        play(effect)

    with st.container(border=True):
        st.markdown(f"**{question['question']}**")
        for option in question["options"]:
            if option == question["answer"]:
                kind, mark = "right", "✅ "
            elif option == answer:
                kind, mark = "chosen-wrong", "❌ "
            else:
                kind, mark = "other", ""
            st.markdown(
                f'<div class="fx-option {kind}" dir="auto">'
                f"{mark}{html.escape(option)}</div>",
                unsafe_allow_html=True,
            )
        if question["explanation"]:
            st.caption(question["explanation"])

    last = len(given) == total
    if st.button(
        "🏁 See my results" if last else "Next question ➡️",
        type="primary", key=f"next_{number}_{index}",
    ):
        quiz["checking"] = False
        if last:
            return True
        st.rerun()
    return False