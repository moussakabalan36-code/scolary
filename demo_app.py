# -*- coding: utf-8 -*-
"""
demo_app.py — تطبيق Scolary صغير جاهز للتشغيل، يوضّح الربط كاملاً:
التصميم + المختبر + بطاقة في شبكة الأدوات + قلب الصفحة عند التنقل.

التشغيل:
    pip install -r requirements.txt
    streamlit run demo_app.py

ملفات يجب أن تكون في نفس المجلد:
    demo_app.py  scolary_labs.py  labs_integration.py  style.css
"""
from pathlib import Path

import streamlit as st

from labs_integration import connect_llm
from scolary_labs import pending_letters, render_labs

st.set_page_config(page_title="Scolary", page_icon="📖", layout="wide")

# ---- ١) التصميم ----
css = Path(__file__).with_name("style.css").read_text(encoding="utf-8")
st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

# ---- ٢) ربط النموذج ----
connect_llm()   # Ollama افتراضياً. لغيره: SCOLARY_LLM=anthropic أو connect_llm(دالتك)

# ---- ٣) التنقل مع قلب الصفحة (العنصر .turn-sheet يتبدّل بين t0 وt1 عند كل انتقال) ----
st.session_state.setdefault("page", "home")
st.session_state.setdefault("flip", 0)


def go(page: str) -> None:
    st.session_state["page"] = page
    st.session_state["flip"] ^= 1


st.markdown(f'<div class="turn-sheet t{st.session_state["flip"]}"></div>', unsafe_allow_html=True)


def read_upload(f) -> str:
    """يقرأ txt وmd وpdf (يحتاج pypdf للـ pdf)."""
    name = f.name.lower()
    if name.endswith((".txt", ".md")):
        return f.read().decode("utf-8", errors="ignore")
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(f).pages)
    return ""


# ---- ٤) الشريط الجانبي ----
with st.sidebar:
    st.markdown(
        '<div class="brand"><span>S</span><div><strong>Scolary</strong><small>كتاب العلم</small></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="nav-head">القائمة</div>', unsafe_allow_html=True)
    for key, label, icon in (("home", "الرئيسية", ":material/home:"), ("labs", "المختبر", ":material/science:")):
        st.button(label, key=f"nav_{key}", icon=icon, use_container_width=True,
                  type="primary" if st.session_state["page"] == key else "secondary",
                  on_click=go, args=(key,))
    n = pending_letters()
    if n:
        st.markdown(f'<div class="tip">✉️ وصلتك {n} رسالة من الماضي. افتح المختبر.</div>', unsafe_allow_html=True)

# ---- ٥) الصفحات ----
if st.session_state["page"] == "home":
    st.markdown(
        '<div class="welcome"><span class="pill">كتاب العلم</span>'
        '<h1>ادرس بطريقة <em>مختلفة</em></h1>'
        '<p>أنشطة غير تقليدية للاختبار والتعلّم، في عالم هادئ يريح العين.</p></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="section">أدوات الدراسة</div>', unsafe_allow_html=True)
    with st.container(key="hub"):
        # نفس شكل بطاقاتك: الاسم بخط عريض ثم سطر الوصف
        st.button("**المختبر**  \nاثنا عشر نشاطاً غير تقليدي للاختبار والتعلّم",
                  key="tool_labs", icon=":material/science:", on_click=go, args=("labs",))

else:
    st.button("← رجوع", key="back_labs", on_click=go, args=("home",))
    st.markdown(
        '<div class="tool-title quiz"><b>🧪</b><div><h2>المختبر</h2>'
        '<small>اختبر نفسك وتعلّم بطرق لم تجرّبها</small></div></div>',
        unsafe_allow_html=True,
    )

    with st.expander("نص الدرس", expanded=not st.session_state.get("lesson_text")):
        up = st.file_uploader("ارفع ملفاً (txt أو md أو pdf)", type=["txt", "md", "pdf"], key="lab_file")
        if up is not None and st.session_state.get("_lab_file_name") != up.name:
            st.session_state["lesson_text"] = read_upload(up)
            st.session_state["_lab_file_name"] = up.name
        st.text_area("أو الصق نص الدرس هنا", height=160, key="lesson_text")

    render_labs(source_text=st.session_state.get("lesson_text", ""),
                title=st.session_state.get("_lab_file_name", ""))