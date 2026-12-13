"""Flashcards: generate cards from the PDF and review them."""

import html
import json
import random

import requests
import streamlit as st

import effects


def generate_cards(chunks: list[dict], count: int, language: str, stream_model) -> list[dict]:
    """Ask the model for flashcards based on random parts of the file."""
    sample = random.sample(chunks, min(2, len(chunks)))
    context = "\n\n".join(chunk["text"] for chunk in sample)
    text = {"type": "string"}
    schema = {
        "type": "object",
        "properties": {
            "cards": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"front": text, "back": text},
                    "required": ["front", "back"],
                },
                "minItems": count,
                "maxItems": count,
            }
        },
        "required": ["cards"],
    }
    if language == "Same as file":
        language = "the same language as the excerpts"
    prompt = (
        f"Write {count} different study flashcards in {language}, based only on "
        "the PDF excerpts below. 'front' is a short question and 'back' is a short "
        f"answer. Respond in JSON.\n\nPDF EXCERPTS:\n{context}"
    )
    messages = [{"role": "user", "content": prompt}]
    return parse_cards("".join(stream_model(messages, 0.5, schema)))


def parse_cards(raw: str) -> list[dict]:
    """Keep complete, unique cards only."""
    try:
        items = json.loads(raw)["cards"]
    except json.JSONDecodeError:
        raise ValueError("The model's reply was incomplete. Try fewer cards.")
    cards, seen = [], set()
    for item in items:
        front, back = item["front"].strip(), item["back"].strip()
        if front and back and front.lower() not in seen:
            seen.add(front.lower())
            cards.append({"front": front, "back": back})
    if not cards:
        raise ValueError("The model produced no valid cards. Try again.")
    return cards


def new_deck(cards: list[dict]) -> dict:
    return {"cards": cards, "queue": list(cards), "show": False}


def flip(deck: dict) -> None:
    deck["show"] = not deck["show"]


def mark(deck: dict, knew: bool) -> None:
    """Remove a known card; move an unknown one to the end of the queue."""
    card = deck["queue"].pop(0)
    if not knew:
        deck["queue"].append(card)
    deck["show"] = False
    if not deck["queue"]:
        deck["effect"] = "win"
    else:
        deck["effect"] = "correct" if knew else None


def render_flashcards(chunks: list[dict], stream_model, languages: list[str]) -> None:
    col1, col2 = st.columns(2)
    count = col1.selectbox("Cards", [5, 10, 15], index=0)
    language = col2.selectbox("Card language", languages, index=1)

    if st.button("✨ Create flashcards", type="primary"):
        try:
            with st.spinner("Creating cards..."):
                cards = generate_cards(chunks, count, language, stream_model)
            st.session_state.deck = new_deck(cards)
        except requests.ConnectionError:
            st.error("Could not reach the model. Check your internet or Ollama.")
        except requests.Timeout:
            st.error("The model took too long. Try fewer cards.")
        except (requests.RequestException, RuntimeError, ValueError,
                KeyError, TypeError, AttributeError) as error:
            st.error(f"Could not create the cards: {error}")

    deck = st.session_state.get("deck")
    if not deck:
        return

    effect = deck.pop("effect", None)
    if effect == "win":
        effects.confetti()
    if effect:
        effects.play(effect)

    total, left = len(deck["cards"]), len(deck["queue"])
    st.progress((total - left) / total, text=f"Learned {total - left} of {total}")

    if not left:
        st.success("🎉 You learned all the cards!")
        if st.button("🔁 Review again"):
            st.session_state.deck = new_deck(deck["cards"])
            st.rerun()
        return

    card = deck["queue"][0]
    side, label = ("back", "ANSWER") if deck["show"] else ("front", "QUESTION")
    st.markdown(
        f'<div class="flashcard {side}"><span>{label}</span>'
        f'<p dir="auto">{html.escape(card[side])}</p></div>',
        unsafe_allow_html=True,
    )

    if not deck["show"]:
        st.button("🔄 Show answer", on_click=flip, args=(deck,))
    else:
        yes, no = st.columns(2)
        yes.button("✅ I knew it", on_click=mark, args=(deck, True), type="primary")
        no.button("🔁 Not yet", on_click=mark, args=(deck, False))