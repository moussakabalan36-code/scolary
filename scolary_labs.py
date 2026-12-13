# -*- coding: utf-8 -*-
"""
scolary_labs.py — «مختبر Scolary»
اثنا عشر نشاطاً غير تقليدي: ستة للاختبار وستة لطرق التعلّم.

الاستخدام في تطبيقك (Streamlit):

    from scolary_labs import render_labs
    render_labs(source_text=نص_الدرس, title=اسم_الملف)

قبل التشغيل اربط الدالة ask_llm بنموذجك (أمثلة أسفل الملف).
تحتاج Streamlit 1.37 أو أحدث (لأن الكود يستخدم st.container(key=...)).
"""
from __future__ import annotations

import html
import json
import math
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st


# =====================================================================
# ١) الربط بنموذجك: عدّل هذه الدالة فقط
# =====================================================================

def ask_llm(prompt: str, system: str = "") -> str:
    """أعد نص إجابة النموذج. اربطها بنموذجك (انظر الأمثلة في آخر الملف)."""
    raise NotImplementedError("اربط ask_llm بنموذجك: انظر الأمثلة في آخر الملف")


# =====================================================================
# ٢) أدوات عامة
# =====================================================================

STATE_FILE = Path("scolary_labs_state.json")   # حفظ الرسائل والحديقة والأخطاء بين الجلسات

SYS = (
    "أنت مدرّس ذكي وصبور داخل تطبيق دراسة. التزم بالمحتوى المعطى ولا تخترع حقائق من خارجه. "
    "اكتب بنفس لغة المحتوى (العربية غالباً) وبأسلوب واضح ومختصر."
)


def _now() -> datetime:
    return datetime.now()


def _strip(raw: str) -> str:
    # بعض النماذج (مثل Qwen) تكتب تفكيرها داخل <think>
    return re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S).strip()


def ask_text(prompt: str, system: str = SYS) -> str:
    return _strip(ask_llm(prompt, system))


def ask_json(prompt: str, system: str = SYS):
    raw = _strip(ask_llm(prompt + "\n\nأعد JSON صالحاً فقط، بلا شرح وبلا علامات ```.", system))
    m = re.search(r"[\[{].*[\]}]", raw, re.S)
    if not m:
        raise ValueError("لم يُرجع النموذج JSON صالحاً")
    return json.loads(m.group(0))


def _int(x, default: int = -1) -> int:
    try:
        return int(x)
    except (TypeError, ValueError):
        return default


def _ctx(source: str) -> str:
    src = (source or "").strip()[:12000]
    return f'المحتوى الدراسي:\n"""\n{src}\n"""\n'


def _once(key: str, make):
    """يولّد مرة واحدة ويحفظ في session_state."""
    if key not in st.session_state:
        with st.spinner("لحظة…"):
            try:
                st.session_state[key] = make()
            except Exception as e:  # noqa: BLE001
                st.error(f"تعذّر التوليد: {e}")
                return None
    return st.session_state[key]


def _reset(*keys: str) -> None:
    for k in keys:
        st.session_state.pop(k, None)


def _result(ok: bool, md: str, key: str) -> None:
    """صندوق نتيجة: تنسيقك الحالي يطبع عليه ختم «أحسنت» أو «تأمّل»."""
    with st.container(key=f"res_{'ok' if ok else 'no'}_{key}"):
        st.markdown(md)


def _note(md: str, key: str) -> None:
    """صندوق معلومة محايد (بدون ختم)."""
    with st.container(key=f"note_{key}"):
        st.markdown(md)


def _esc(x) -> str:
    return html.escape(str(x))


# ---- حفظ الحالة بين الجلسات ----

def _load_db() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _user() -> dict:
    uid = str(st.session_state.get("user_id", "default"))
    if "_labs_db" not in st.session_state:
        st.session_state["_labs_db"] = _load_db()
    db = st.session_state["_labs_db"]
    u = db.setdefault(uid, {})
    u.setdefault("mistakes", [])
    u.setdefault("garden", {})
    u.setdefault("letters", [])
    u.setdefault("bedtime", None)
    return u


def _commit() -> None:
    try:
        STATE_FILE.write_text(
            json.dumps(st.session_state["_labs_db"], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except Exception:  # noqa: BLE001
        pass


def log_mistake(topic: str, question: str, yours: str, correct: str) -> None:
    """استدعِها من أي اختبار عندك عند كل خطأ، فيدخل في «دفتر الأخطاء»."""
    u = _user()
    u["mistakes"].append({
        "id": uuid.uuid4().hex[:8], "t": _now().isoformat(timespec="seconds"),
        "topic": topic or "عام", "q": question, "yours": yours, "correct": correct, "kind": None,
    })
    u["mistakes"] = u["mistakes"][-300:]
    _commit()


def pending_letters() -> int:
    """عدد الرسائل التي حان وقت فتحها (يمكنك عرضه كشارة في القائمة)."""
    now = _now()
    return sum(1 for L in _user()["letters"] if not L["opened"] and datetime.fromisoformat(L["due"]) <= now)


def _mcq_block(q: dict, key: str):
    """سؤال اختيار من متعدد: يعيد (index, pressed)."""
    st.markdown(f"**{q['q']}**")
    pick = st.radio("اختر", range(len(q["options"])), format_func=lambda k: q["options"][k],
                    index=None, key=f"{key}_pick", label_visibility="collapsed")
    pressed = st.button("تحقق", type="primary", disabled=pick is None, key=f"{key}_go")
    return pick, pressed


# =====================================================================
# ٣) الاختبارات غير التقليدية
# =====================================================================

# ---- ١) اكتشف الكذبة ----
def lab_spot_lie(source: str) -> None:
    d = _once("lab_lie", lambda: ask_json(
        _ctx(source) + "اكتب فقرة من ست جمل مبنية على المحتوى، جملة واحدة فقط منها خاطئة بخفة "
        "(خطأ دقيق لا واضح). JSON: {\"sentences\": [ست جمل], \"wrong_index\": رقم الجملة الخاطئة "
        "ابتداءً من 0, \"correction\": \"الصواب\", \"why\": \"لماذا هي خاطئة\"}"))
    if not d:
        return
    st.markdown("اقرأ الفقرة بتمعّن: **فيها جملة واحدة خاطئة**. اكتشفها.")
    pick = st.radio("أي جملة خاطئة؟", range(len(d["sentences"])),
                    format_func=lambda i: f"{i + 1}. {d['sentences'][i]}", index=None, key="lie_pick")
    if st.button("تحقق", type="primary", disabled=pick is None, key="lie_go"):
        st.session_state["lie_done"] = True
        if pick != _int(d["wrong_index"]):
            log_mistake("اكتشف الكذبة", d["sentences"][_int(d["wrong_index"])], d["sentences"][pick], d["correction"])
    if st.session_state.get("lie_done"):
        wi = _int(d["wrong_index"])
        ok = pick == wi
        _result(ok, f"{'أصبت!' if ok else 'ليست هذه.'}\n\n"
                    f"**الجملة الخاطئة:** {d['sentences'][wi]}\n\n"
                    f"**الصواب:** {d['correction']}\n\n**السبب:** {d['why']}", "lie")
        if st.button("فقرة جديدة", key="lie_new"):
            _reset("lab_lie", "lie_pick", "lie_done")
            st.rerun()


# ---- ٢) راهن على ثقتك ----
LEVELS = ["أخمّن", "متردد", "واثق"]
PTS_OK = {0: 1, 1: 2, 2: 3}
PTS_BAD = {0: 0, 1: -1, 2: -3}


def lab_confidence(source: str) -> None:
    s = st.session_state.get("cq")
    if not s:
        st.markdown("قبل كل إجابة **راهن على ثقتك**. الإجابة الصحيحة الواثقة تربح أكثر، "
                    "والخاطئة الواثقة تخسر كثيراً. في النهاية ترى هل تعرف ما تظن أنك تعرفه.")
        n = st.select_slider("عدد الأسئلة", [4, 6, 8], value=6, key="cq_n")
        if st.button("ابدأ", type="primary", key="cq_start"):
            with st.spinner("لحظة…"):
                try:
                    qs = ask_json(_ctx(source) + f"اكتب {n} أسئلة اختيار من متعدد (4 خيارات) من المحتوى. "
                                  "JSON: [{\"q\":\"...\",\"options\":[4],\"answer\":رقم الصحيح من 0,\"why\":\"...\"}]")
                    st.session_state["cq"] = {"qs": qs, "i": 0, "log": [], "last": None}
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(f"تعذّر التوليد: {e}")
        return

    qs, i = s["qs"], s["i"]
    if s["last"]:
        _result(s["last"]["ok"], s["last"]["text"], f"cq{i}")

    if i >= len(qs):
        pts = sum(x["pts"] for x in s["log"])
        st.markdown(f"### نتيجتك: {pts} نقطة")
        rows = []
        for lv, name in enumerate(LEVELS):
            items = [x for x in s["log"] if x["lv"] == lv]
            if items:
                rows.append({"الثقة": name, "العدد": len(items),
                             "الدقة %": round(100 * sum(x["ok"] for x in items) / len(items))})
        if rows:
            df = pd.DataFrame(rows).set_index("الثقة")
            st.bar_chart(df["الدقة %"])
            st.dataframe(df, use_container_width=True)
            acc = {r["الثقة"]: r["الدقة %"] for r in rows}
            if acc.get("واثق", 100) < 70:
                st.warning("ثقتك أعلى من معرفتك: أخطأت في أشياء كنت واثقاً منها. راجعها بعناية.")
            elif acc.get("أخمّن", 0) >= 60:
                st.success("تعرف أكثر مما تظن: تخمينك كان صحيحاً في أغلبه، فثق بنفسك أكثر.")
            else:
                st.success("ثقتك متوازنة مع معرفتك. أحسنت.")
        if st.button("جولة جديدة", key="cq_new"):
            _reset("cq")
            st.rerun()
        return

    q = qs[i]
    st.progress(i / len(qs))
    st.markdown(f"**{i + 1} / {len(qs)}** — {q['q']}")
    conf = st.select_slider("ثقتك قبل أن تجيب", LEVELS, value=LEVELS[1], key=f"cq_c_{i}")
    pick = st.radio("اختر", range(len(q["options"])), format_func=lambda k: q["options"][k],
                    index=None, key=f"cq_p_{i}", label_visibility="collapsed")
    if st.button("أجب", type="primary", disabled=pick is None, key=f"cq_go_{i}"):
        ans = _int(q["answer"])
        ok = pick == ans
        lv = LEVELS.index(conf)
        pts = PTS_OK[lv] if ok else PTS_BAD[lv]
        s["log"].append({"ok": ok, "lv": lv, "pts": pts})
        s["last"] = {"ok": ok, "text": f"{'صحيح' if ok else 'خطأ'} ({pts:+d} نقطة)\n\n{q['why']}"}
        if not ok:
            log_mistake("اختبار الثقة", q["q"], q["options"][pick], q["options"][ans])
        s["i"] += 1
        st.rerun()


# ---- ٣) اللغز المعكوس ----
def lab_reverse(source: str) -> None:
    d = _once("lab_rr", lambda: ask_json(
        _ctx(source) + "اختر معلومة مهمة من المحتوى وأعطني «الجواب» فقط كعبارة قصيرة؛ ومهمة الطالب "
        "أن يكتب السؤال الذي جوابه هذه العبارة. JSON: {\"answer\":\"...\",\"hint\":\"تلميح قصير\"}"))
    if not d:
        return
    st.markdown(f"**الجواب:** {d['answer']}")
    with st.expander("تلميح"):
        st.write(d["hint"])
    q = st.text_input("اكتب سؤالاً جوابه ما سبق", key="rr_q")
    if st.button("قيّم سؤالي", type="primary", disabled=not q.strip(), key="rr_go"):
        with st.spinner("لحظة…"):
            try:
                st.session_state["rr_res"] = ask_json(
                    _ctx(source) + f"الجواب المقصود: {d['answer']}\nسؤال الطالب: {q}\n"
                    "قيّم: هل السؤال دقيق ويقود إلى هذا الجواب وحده؟ JSON: "
                    "{\"score\": من 0 إلى 10, \"feedback\": \"ملاحظة موجزة\", \"model_question\": \"سؤال نموذجي\"}")
            except Exception as e:  # noqa: BLE001
                st.error(f"تعذّر التقييم: {e}")
    r = st.session_state.get("rr_res")
    if r:
        _result(_int(r["score"], 0) >= 7, f"**الدرجة: {r['score']}/10**\n\n{r['feedback']}\n\n"
                                 f"**سؤال نموذجي:** {r['model_question']}", "rr")
        if st.button("لغز جديد", key="rr_new"):
            _reset("lab_rr", "rr_q", "rr_res")
            st.rerun()


# ---- ٤) قضية المحقق ----
def lab_detective(source: str) -> None:
    d = _once("lab_det", lambda: ask_json(
        _ctx(source) + "اكتب «قضية» قصيرة (قصة من 4 إلى 6 جمل) لا يُحلّ لغزها إلا بتطبيق مفهوم من المحتوى. "
        "JSON: {\"title\":\"عنوان القضية\",\"story\":\"...\",\"question\":\"ما الذي حدث/ما الحل؟\","
        "\"options\":[4 خيارات],\"answer\":رقم الصحيح من 0,\"why\":\"التفسير\"}"))
    if not d:
        return
    st.markdown(f"#### 🔍 {d['title']}")
    st.markdown(d["story"])
    pick, pressed = _mcq_block({"q": d["question"], "options": d["options"]}, "det")
    if pressed:
        st.session_state["det_done"] = True
        if pick != _int(d["answer"]):
            log_mistake("قضية المحقق", d["question"], d["options"][pick], d["options"][_int(d["answer"])])
    if st.session_state.get("det_done"):
        ok = pick == _int(d["answer"])
        _result(ok, f"{'حللت القضية!' if ok else 'ليس هذا.'}\n\n**الحل:** {d['options'][_int(d['answer'])]}\n\n{d['why']}", "det")
        if st.button("قضية جديدة", key="det_new"):
            _reset("lab_det", "det_pick", "det_done")
            st.rerun()


# ---- ٥) رسالة من الماضي ----
def lab_letters(source: str) -> None:
    u = _user()
    st.markdown("اختم رسالة فيها أسئلة من درس اليوم، **ولا تصلك إلا بعد أيام**. "
                "هكذا تختبر ما بقي في ذاكرتك فعلاً.")
    c1, c2 = st.columns([2, 1])
    days = c1.select_slider("تصلك بعد (أيام)", [1, 2, 3, 5, 7], value=3, key="lt_days")
    if c2.button("اختم رسالة", type="primary", key="lt_seal"):
        with st.spinner("لحظة…"):
            try:
                items = ask_json(_ctx(source) + "اكتب 3 أسئلة قصيرة مفتوحة من المحتوى مع إجابة موجزة لكل سؤال. "
                                 "JSON: [{\"q\":\"...\",\"a\":\"...\"}]")
                u["letters"].append({
                    "id": uuid.uuid4().hex[:8], "created": _now().isoformat(timespec="seconds"),
                    "due": (_now() + timedelta(days=days)).isoformat(timespec="seconds"),
                    "items": items, "opened": False,
                })
                _commit()
                st.success("خُتمت الرسالة. ستصلك في موعدها.")
            except Exception as e:  # noqa: BLE001
                st.error(f"تعذّر التوليد: {e}")

    letters = sorted(u["letters"], key=lambda L: L["due"])
    if not letters:
        return
    st.markdown("### رسائلك")
    now = _now()
    for L in letters:
        due = datetime.fromisoformat(L["due"])
        if L["opened"]:
            st.markdown(f"<div class='envelope'>📭 رسالة مفتوحة · كُتبت {_esc(L['created'][:10])}</div>", unsafe_allow_html=True)
            continue
        if due > now:
            left = due - now
            txt = f"{left.days} يوم" if left.days else f"{left.seconds // 3600} ساعة"
            st.markdown(f"<div class='envelope'>✉️ مختومة · تُفتح بعد {txt}</div>", unsafe_allow_html=True)
            continue
        with st.expander(f"💌 وصلتك رسالة (كتبتها بتاريخ {L['created'][:10]})", expanded=True):
            for k, it in enumerate(L["items"]):
                st.text_input(it["q"], key=f"lt_{L['id']}_{k}")
            show = st.session_state.get(f"lt_show_{L['id']}")
            if not show:
                if st.button("اكشف الإجابات", key=f"lt_reveal_{L['id']}"):
                    st.session_state[f"lt_show_{L['id']}"] = True
                    st.rerun()
            else:
                known = []
                for k, it in enumerate(L["items"]):
                    st.markdown(f"**{it['q']}**\n\nالجواب: {it['a']}")
                    known.append(st.checkbox("كنت أعرفها", key=f"lt_ok_{L['id']}_{k}"))
                if st.button("أنهيت الرسالة", type="primary", key=f"lt_done_{L['id']}"):
                    for k, it in enumerate(L["items"]):
                        if not known[k]:
                            log_mistake("رسالة من الماضي", it["q"], "—", it["a"])
                    L["opened"] = True
                    _commit()
                    st.rerun()


# ---- ٦) المناظرة ----
def _transcript(msgs: list, ai: str = "الخصم", me: str = "الطالب") -> str:
    return "\n".join(f"{ai if m['r'] == 'ai' else me}: {m['t']}" for m in msgs)


def lab_debate(source: str) -> None:
    d = _once("lab_deb", lambda: ask_json(
        _ctx(source) + "اختر قضية من المحتوى. اكتب «ادعاءً خاطئاً بخفة» يبدو مقنعاً، وأعطني الصواب. JSON: "
        "{\"topic\":\"...\",\"claim\":\"الادعاء الخاطئ\",\"truth\":\"الصواب\","
        "\"opening\":\"افتتاحية مقنعة من 3 جمل تدافع عن الادعاء\"}"))
    if not d:
        return
    msgs = st.session_state.setdefault("deb_msgs", [{"r": "ai", "t": d["opening"]}])
    st.markdown(f"**موضوع المناظرة:** {d['topic']}  \nخصمك يدافع عن رأي **فيه خطأ**. مهمتك تفنيده بالحجة.")
    for m in msgs:
        with st.chat_message("assistant" if m["r"] == "ai" else "user"):
            st.markdown(m["t"])
    verdict = st.session_state.get("deb_verdict")
    if verdict:
        _note(verdict, "deb")
    else:
        with st.form("deb_form", clear_on_submit=True):
            txt = st.text_area("ردّك", height=100, key="deb_txt")
            sent = st.form_submit_button("أرسل", type="primary")
        if sent and txt.strip():
            msgs.append({"r": "me", "t": txt.strip()})
            with st.spinner("الخصم يفكّر…"):
                try:
                    rep = ask_text(
                        f"أنت خصم في مناظرة وتدافع عن هذا الادعاء الخاطئ: «{d['claim']}». الصواب الذي تعرفه سراً: «{d['truth']}». "
                        "دافع بإقناع في 3 أو 4 جمل. لا تعترف بالخطأ إلا إذا هدم الطالب ادعاءك بحجة قوية، وحينها اعترف بصدق.\n\n"
                        f"المحتوى:\n{source[:6000]}\n\nالحوار حتى الآن:\n{_transcript(msgs)}\n\nردّك:")
                    msgs.append({"r": "ai", "t": rep})
                except Exception as e:  # noqa: BLE001
                    st.error(f"تعذّر الرد: {e}")
            st.rerun()
        if len(msgs) >= 3 and st.button("اطلب حُكم الحَكَم", key="deb_judge"):
            with st.spinner("الحَكَم يقرر…"):
                st.session_state["deb_verdict"] = ask_text(
                    f"الادعاء الخاطئ: {d['claim']}\nالصواب: {d['truth']}\n\nالمناظرة:\n{_transcript(msgs)}\n\n"
                    "اكتب حكماً: هل فنّد الطالب الادعاء؟ ما الحجج التي أصابت؟ ما الذي فاته؟ ثم اذكر الصواب في سطر.")
            st.rerun()
    if st.button("مناظرة جديدة", key="deb_new"):
        _reset("lab_deb", "deb_msgs", "deb_verdict")
        st.rerun()


# =====================================================================
# ٤) طرق التعلّم
# =====================================================================

# ---- ٧) أنت المعلم ----
def lab_teach(source: str) -> None:
    st.markdown("اشرح فكرة لـ«طالب» مرتبك يسأل أسئلة ساذجة. **لا تنجح إلا إذا فهمت فعلاً.**")
    concept = st.session_state.get("tb_concept")
    if not concept:
        c = st.text_input("ما الفكرة التي ستشرحها؟ (اتركها فارغة ليقترح لك النموذج)", key="tb_in")
        if st.button("ابدأ", type="primary", key="tb_start"):
            with st.spinner("لحظة…"):
                try:
                    if not c.strip():
                        c = ask_json(_ctx(source) + "اقترح فكرة مهمة واحدة من المحتوى. JSON: {\"concept\":\"...\"}")["concept"]
                    st.session_state["tb_concept"] = c.strip()
                    st.session_state["tb_msgs"] = [{"r": "ai", "t": f"مرحباً! سمعت أنك ستشرح «{c.strip()}». لم أفهمها أبداً، من أين نبدأ؟"}]
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(f"تعذّر البدء: {e}")
        return
    msgs = st.session_state["tb_msgs"]
    st.markdown(f"**الفكرة:** {concept}")
    for m in msgs:
        with st.chat_message("assistant" if m["r"] == "ai" else "user"):
            st.markdown(m["t"])
    fb = st.session_state.get("tb_fb")
    if fb:
        _note(fb, "tb")
    else:
        with st.form("tb_form", clear_on_submit=True):
            txt = st.text_area("شرحك", height=110, key="tb_txt")
            sent = st.form_submit_button("اشرح", type="primary")
        if sent and txt.strip():
            msgs.append({"r": "me", "t": txt.strip()})
            with st.spinner("الطالب يفكّر…"):
                try:
                    rep = ask_text(
                        "أنت طالب فضولي ومرتبك لا يعرف شيئاً عن الموضوع. اسأل سؤالاً أو سؤالين ساذجين متابعين "
                        "بحسب شرح المعلّم، وإن كان الشرح غامضاً قل بصدق أين ضعت. لا تشرح أنت أبداً.\n\n"
                        f"الفكرة: {concept}\nالحوار:\n{_transcript(msgs, ai='الطالب المرتبك', me='المعلّم')}\n\nردّك:")
                    msgs.append({"r": "ai", "t": rep})
                except Exception as e:  # noqa: BLE001
                    st.error(f"تعذّر الرد: {e}")
            st.rerun()
        if len(msgs) >= 3 and st.button("قيّم شرحي", key="tb_eval"):
            with st.spinner("لحظة…"):
                st.session_state["tb_fb"] = ask_text(
                    _ctx(source) + f"الفكرة: {concept}\nشرح الطالب (المعلّم):\n"
                    + "\n".join(m["t"] for m in msgs if m["r"] == "me")
                    + "\n\nقيّم الشرح: ما الواضح؟ ما الثغرات؟ هل فيه مفاهيم خاطئة؟ وما الذي كان يجب قوله؟")
            st.rerun()
    if st.button("فكرة جديدة", key="tb_new"):
        _reset("tb_concept", "tb_msgs", "tb_fb", "tb_in")
        st.rerun()


# ---- ٨) أفرغ كل ما تذكره ----
def lab_blurting(source: str) -> None:
    st.markdown("اكتب **كل ما تتذكره** عن الدرس دون النظر إليه، ثم نقارنه بالمصدر ونُظهر الثغرات.")
    txt = st.text_area("اكتب كل شيء", height=220, key="bl_txt")
    if st.button("قارن بالمصدر", type="primary", disabled=len(txt.strip()) < 20, key="bl_go"):
        with st.spinner("لحظة…"):
            try:
                res = ask_json(
                    _ctx(source) + f"ما كتبه الطالب من ذاكرته:\n\"\"\"{txt}\"\"\"\nقارنه بالمحتوى. JSON: "
                    "{\"score\":من 0 إلى 100,\"covered\":[نقاط ذكرها صحيحة],\"missing\":[نقاط مهمة نسيها],"
                    "\"wrong\":[أخطاء وقع فيها],\"tip\":\"نصيحة قصيرة\"}")
                st.session_state["bl_res"] = res
                for w in res.get("wrong", []):
                    log_mistake("أفرغ ما تذكره", str(w), "—", "راجع المصدر")
            except Exception as e:  # noqa: BLE001
                st.error(f"تعذّر التحليل: {e}")
    r = st.session_state.get("bl_res")
    if r:
        sc = min(max(_int(r["score"], 0), 0), 100)
        st.markdown(f"### تذكّرت {sc}٪")
        st.progress(sc / 100)
        c1, c2, c3 = st.columns(3)
        for col, title, key in ((c1, "تذكرتها ✅", "covered"), (c2, "نسيتها 🌫️", "missing"), (c3, "أخطأت فيها ⚠️", "wrong")):
            with col:
                st.markdown(f"**{title}**")
                for x in r.get(key, []) or ["—"]:
                    st.markdown(f"- {x}")
        st.info(r["tip"])


# ---- ٩) اختبار قبل الدراسة ----
def lab_pretest(source: str) -> None:
    st.markdown("جرّب الإجابة **قبل** أن تدرس. حتى لو أخطأت، فهذا يهيّئ دماغك لاستقبال المعلومة ويرسّخها أكثر.")
    qs = _once("lab_pre", lambda: ask_json(
        _ctx(source) + "اكتب 5 أسئلة قصيرة مفتوحة عن أهم ما في المحتوى، مع جواب موجز لكل سؤال. "
        "JSON: [{\"q\":\"...\",\"a\":\"...\"}]"))
    if not qs:
        return
    for k, it in enumerate(qs):
        st.text_input(f"{k + 1}. {it['q']}", key=f"pre_{k}")
    if st.button("اعرض الإجابات", type="primary", key="pre_go"):
        st.session_state["pre_show"] = True
    if st.session_state.get("pre_show"):
        close = 0
        for k, it in enumerate(qs):
            _note(f"**{it['q']}**\n\nالجواب: {it['a']}", f"pre{k}")
            if st.checkbox("كنت قريباً", key=f"pre_ok_{k}"):
                close += 1
        st.markdown(f"كنت قريباً في **{close} من {len(qs)}**. الآن اقرأ الدرس، وستلاحظ أن ما أخطأت فيه سيلتصق بذهنك.")
        if st.button("اختبار جديد", key="pre_new"):
            for k in range(len(qs)):
                _reset(f"pre_{k}", f"pre_ok_{k}")
            _reset("lab_pre", "pre_show")
            st.rerun()


# ---- ١٠) حديقة المعرفة ----
def _health(p: dict) -> float:
    days = (_now() - datetime.fromisoformat(p["last"])).total_seconds() / 86400
    stability = 2 * (2 ** p["reviews"])  # كل مراجعة تضاعف المدة التي تبقى فيها النبتة حية
    return math.exp(-days / stability)


def _plant(h: float) -> str:
    return "🌳" if h > 0.8 else "🌿" if h > 0.5 else "🌱" if h > 0.25 else "🥀"


def lab_garden(source: str) -> None:
    u = _user()
    g = u["garden"]
    st.markdown("كل موضوع نبتة. **تذبل** إذا تركتها، و**تقوى** كلما سقيتها بمراجعة في وقتها (كل سقاية ناجحة تطيل عمرها).")
    c1, c2 = st.columns(2)
    if c1.button("ازرع مواضيع من الدرس", key="g_auto"):
        with st.spinner("لحظة…"):
            try:
                topics = ask_json(_ctx(source) + "استخرج 5 مواضيع رئيسية قصيرة الأسماء. JSON: [\"موضوع\", ...]")
                for t in topics:
                    g.setdefault(str(t), {"reviews": 0, "last": _now().isoformat(timespec="seconds")})
                _commit()
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"تعذّر الاستخراج: {e}")
    new = c2.text_input("أو ازرع موضوعاً بنفسك", key="g_new", label_visibility="collapsed", placeholder="اسم الموضوع")
    if new.strip() and st.button("ازرع", key="g_add"):
        g.setdefault(new.strip(), {"reviews": 0, "last": _now().isoformat(timespec="seconds")})
        _commit()
        st.rerun()

    wq = st.session_state.get("g_q")
    if wq:
        st.markdown(f"#### 💧 سقاية: {wq['topic']}")
        ans = _int(wq["q"]["answer"])
        pick, pressed = _mcq_block(wq["q"], "gq")
        if pressed and "gq_ok" not in st.session_state:
            ok = pick == ans
            st.session_state["gq_ok"] = ok
            if ok:
                g[wq["topic"]]["reviews"] += 1
                g[wq["topic"]]["last"] = _now().isoformat(timespec="seconds")
                _commit()
            else:
                log_mistake(wq["topic"], wq["q"]["q"], wq["q"]["options"][pick], wq["q"]["options"][ans])
        if "gq_ok" in st.session_state:
            ok = st.session_state["gq_ok"]
            _result(ok, f"{'ارتوت النبتة!' if ok else 'لم تُسقَ بعد.'}\n\n{wq['q']['why']}", "gq")
            if st.button("تم", key="g_close"):
                _reset("g_q", "gq_pick", "gq_ok")
                st.rerun()
        return

    if not g:
        st.info("حديقتك فارغة. ازرع أول موضوع.")
        return
    for idx, (name, p) in enumerate(sorted(g.items(), key=lambda kv: _health(kv[1]))):
        h = _health(p)
        a, b, c = st.columns([1, 6, 3])
        a.markdown(f"<div style='font-size:1.9rem'>{_plant(h)}</div>", unsafe_allow_html=True)
        b.markdown(f"**{name}** · سُقيت {p['reviews']} مرة")
        b.progress(float(min(max(h, 0.0), 1.0)))
        if c.button("اسقِها", key=f"g_w_{idx}"):
            with st.spinner("لحظة…"):
                try:
                    q = ask_json(_ctx(source) + f"اكتب سؤال اختيار من متعدد واحداً عن الموضوع: «{name}». JSON: "
                                 "{\"q\":\"...\",\"options\":[4],\"answer\":رقم الصحيح من 0,\"why\":\"...\"}")
                    st.session_state["g_q"] = {"topic": name, "q": q}
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(f"تعذّر التوليد: {e}")


# ---- ١١) مراجعة ما قبل النوم ----
def lab_bedtime(source: str) -> None:
    u = _user()
    st.markdown("خمس بطاقات هادئة قبل النوم. النوم يثبّت ما راجعته قبله.")
    s = st.session_state.get("bed")
    if not s:
        if st.button("ابدأ مراجعة الليلة 🌙", type="primary", key="bed_go"):
            with st.spinner("لحظة…"):
                try:
                    cards = ask_json(_ctx(source) + "اكتب 5 بطاقات للأهم في المحتوى. JSON: [{\"front\":\"سؤال\",\"back\":\"جواب موجز\"}]")
                    st.session_state["bed"] = {"cards": cards, "i": 0, "flip": False}
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(f"تعذّر التوليد: {e}")
        if u["bedtime"]:
            st.caption(f"آخر مراجعة ليلية: {u['bedtime']}")
        return
    cards, i = s["cards"], s["i"]
    if i >= len(cards):
        u["bedtime"] = _now().strftime("%Y-%m-%d")
        _commit()
        st.markdown("<div class='flashcard'><span>انتهت المراجعة</span><p>تصبح على خير 🌙 دماغك سيكمل العمل وأنت نائم.</p></div>", unsafe_allow_html=True)
        if st.button("إغلاق", key="bed_close"):
            _reset("bed")
            st.rerun()
        return
    c = cards[i]
    st.progress(i / len(cards))
    if not s["flip"]:
        st.markdown(f"<div class='flashcard'><span>سؤال {i + 1}</span><p>{_esc(c['front'])}</p></div>", unsafe_allow_html=True)
        if st.button("اقلب البطاقة", type="primary", key=f"bed_flip_{i}"):
            s["flip"] = True
            st.rerun()
    else:
        st.markdown(f"<div class='flashcard back'><span>الجواب</span><p>{_esc(c['back'])}</p></div>", unsafe_allow_html=True)
        a, b = st.columns(2)
        if a.button("عرفتها ✅", key=f"bed_ok_{i}"):
            s["i"] += 1
            s["flip"] = False
            st.rerun()
        if b.button("لم أعرفها", key=f"bed_no_{i}"):
            log_mistake("مراجعة ما قبل النوم", c["front"], "—", c["back"])
            s["i"] += 1
            s["flip"] = False
            st.rerun()


# ---- ١٢) دفتر الأخطاء ----
KINDS = ["سهو", "مفهوم", "ذاكرة"]


def lab_journal(source: str) -> None:
    u = _user()
    ms = u["mistakes"]
    st.markdown("كل خطأ يقع فيه في أي نشاط يدخل هنا تلقائياً، ثم **نصنّفه ونعطيك علاجاً يناسب نوعه**.")
    if not ms:
        st.info("لا أخطاء مسجّلة بعد. وهذا يعني أنك لم تجرّب الأنشطة بعد 😉")
        return
    if st.button("حلّل أخطائي", type="primary", key="mj_go"):
        with st.spinner("لحظة…"):
            try:
                items = [{"i": k, "q": m["q"], "yours": m["yours"], "correct": m["correct"]} for k, m in enumerate(ms[-30:])]
                res = ask_json(
                    "صنّف كل خطأ لطالب إلى: «سهو» (يعرف لكن أخطأ بسرعة أو بانتباه)، «مفهوم» (لم يفهم الفكرة)، "
                    "«ذاكرة» (نسي معلومة). ثم اكتب خطة علاج مختصرة لكل نوع. JSON: "
                    "{\"kinds\":[{\"i\":رقم,\"kind\":\"سهو|مفهوم|ذاكرة\"}],\"plan\":{\"سهو\":\"...\",\"مفهوم\":\"...\",\"ذاكرة\":\"...\"}}\n"
                    + json.dumps(items, ensure_ascii=False))
                base = len(ms) - len(items)
                for k in res["kinds"]:
                    if k["kind"] in KINDS and 0 <= k["i"] < len(items):
                        ms[base + k["i"]]["kind"] = k["kind"]
                st.session_state["mj_plan"] = res["plan"]
                _commit()
            except Exception as e:  # noqa: BLE001
                st.error(f"تعذّر التحليل: {e}")
    counts = {k: sum(1 for m in ms if m["kind"] == k) for k in KINDS}
    if any(counts.values()):
        st.bar_chart(pd.DataFrame({"العدد": counts}))
        plan = st.session_state.get("mj_plan", {})
        for k in KINDS:
            if counts[k] and plan.get(k):
                st.markdown(f"**{k}** ({counts[k]}): {plan[k]}")
    st.markdown("### آخر الأخطاء")
    for m in reversed(ms[-12:]):
        st.markdown(f"- **{_esc(m['topic'])}**: {_esc(m['q'])} ← الصواب: {_esc(m['correct'])}"
                    + (f" · _{m['kind']}_" if m["kind"] else ""))


# =====================================================================
# ٥) الواجهة
# =====================================================================

GROUPS = {
    "اختبارات غير تقليدية": {
        "اكتشف الكذبة": (lab_spot_lie, "فقرة فيها جملة خاطئة واحدة خفية. اعثر عليها."),
        "راهن على ثقتك": (lab_confidence, "راهن على ثقتك قبل كل إجابة، ثم انظر هل تقدّر معرفتك بدقة."),
        "اللغز المعكوس": (lab_reverse, "نعطيك الجواب، وتكتب أنت السؤال."),
        "قضية المحقق": (lab_detective, "قصة قصيرة لا تُحلّ إلا بتطبيق المفهوم."),
        "رسالة من الماضي": (lab_letters, "اختم أسئلة اليوم لتصلك بعد أيام."),
        "مناظرة": (lab_debate, "خصم يدافع عن خطأ بإقناع. فنّده."),
    },
    "طرق تعلّم": {
        "أنت المعلم": (lab_teach, "اشرح لطالب مرتبك، فيكشف شرحك ما لم تفهمه."),
        "أفرغ ما تذكره": (lab_blurting, "اكتب كل ما تتذكره ثم قارنه بالمصدر."),
        "اختبار قبل الدراسة": (lab_pretest, "أجب قبل أن تدرس لتهيّئ دماغك."),
        "حديقة المعرفة": (lab_garden, "مواضيع تذبل إن أهملتها وتقوى بالمراجعة في وقتها."),
        "مراجعة ما قبل النوم": (lab_bedtime, "خمس بطاقات هادئة قبل النوم."),
        "دفتر الأخطاء": (lab_journal, "تصنيف أخطائك وعلاج كل نوع بما يناسبه."),
    },
}


def render_labs(source_text: str = "", title: str = "") -> None:
    st.markdown('<div class="section">مختبر Scolary</div>', unsafe_allow_html=True)
    source = (source_text or "").strip()
    if not source:
        source = st.text_input("ما موضوع دراستك؟ (أو افتح الدرس من ملف مرفوع)", key="labs_topic").strip()
        if not source:
            st.info("اكتب موضوعاً أو افتح ملفاً لتبدأ.")
            return
    elif title:
        st.caption(f"الدرس: {title}")

    n = pending_letters()
    if n and not st.session_state.get("_labs_notified"):
        st.session_state["_labs_notified"] = True
        st.toast(f"وصلتك {n} رسالة من الماضي ✉️")

    group = st.radio("القسم", list(GROUPS), horizontal=True, key="labs_group")
    name = st.selectbox("النشاط", list(GROUPS[group]), key=f"labs_pick_{group}")
    fn, desc = GROUPS[group][name]
    st.caption(desc)
    fn(source)


# =====================================================================
# أمثلة لربط ask_llm (انسخ واحداً منها مكان الدالة في الأعلى)
# =====================================================================
#
# ① Ollama (نموذج محلي على جهازك):
#
#   import requests
#   def ask_llm(prompt, system=""):
#       r = requests.post("http://localhost:11434/api/chat", json={
#           "model": "qwen3.5:4b", "stream": False,
#           "messages": [{"role": "system", "content": system},
#                        {"role": "user", "content": prompt}]}, timeout=300)
#       return r.json()["message"]["content"]
#
# ② Anthropic API:
#
#   import anthropic
#   _client = anthropic.Anthropic()          # يقرأ ANTHROPIC_API_KEY من البيئة
#   def ask_llm(prompt, system=""):
#       m = _client.messages.create(model="claude-sonnet-5-5", max_tokens=2000,
#                                   system=system, messages=[{"role": "user", "content": prompt}])
#       return m.content[0].text