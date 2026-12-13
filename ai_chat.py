import streamlit as st
import requests

from mindmap import page

GROQ_API_KEY = st.secrets["GROQ_API_KEY"]

API_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"

# بدء محادثة جديدة
if "general_chat" not in st.session_state:
    st.session_state.general_chat = []

st.title("Scolary AI")
st.caption("Your personal AI assistant")

# عرض الرسائل السابقة
for message in st.session_state.general_chat:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# استقبال سؤال المستخدم
prompt = st.chat_input("Ask Scolary anything...")

if prompt:
    # عرض سؤال المستخدم
    st.chat_message("user").markdown(prompt)

    # حفظ السؤال
    st.session_state.general_chat.append({
        "role": "user",
        "content": prompt
    })

    # تعليمات شخصية الذكاء الاصطناعي
    messages = [
        {
            "role": "system",
            "content": """
You are Scolary AI, a helpful and intelligent assistant.

Answer questions about any topic.
Explain concepts clearly and step by step.
Help with education, programming, science,
mathematics, writing and general knowledge.

Respond in the same language as the user.
Be friendly, accurate and useful.
"""
        }
    ]

    # إرسال آخر الرسائل حتى يتذكر سياق المحادثة
    messages.extend(st.session_state.general_chat[-20:])

    with st.chat_message("assistant"):
        with st.spinner("Scolary is thinking..."):

            try:
                response = requests.post(
                    API_URL,
                    headers={
                        "Authorization": f"Bearer {GROQ_API_KEY}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": MODEL,
                        "messages": messages,
                        "temperature": 0.7,
                        "max_completion_tokens": 2048
                    },
                    timeout=120
                )

                response.raise_for_status()

                answer = response.json()[
                    "choices"
                ][0]["message"]["content"]

                st.markdown(answer)

                # حفظ إجابة الذكاء الاصطناعي
                st.session_state.general_chat.append({
                    "role": "assistant",
                    "content": answer
                })

            except requests.exceptions.RequestException:
                st.error(
                    "Connection error. Please try again."
                )
   