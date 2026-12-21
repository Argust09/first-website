from datetime import datetime
import json
import math
import os
import uuid
from zoneinfo import ZoneInfo
import streamlit as st
import ast
import math
from argust_engine import (
    CREATOR_NAME,
    CREATOR_NICKNAME,
    delete_custom_memory,
    extract_document_text, 
    generate_exam_quiz,
    generate_light_response,
    get_category_updates,
    issue_new_api_key,
    load_custom_memory,
    load_keys,
    revoke_api_key,
    teach_argust,
    verify_exam_answers_online,
    generate_offline_quiz,
)

HISTORY_FILE = "argust_chats.json"

# 1. Page Configuration
icon_path = "argust_icon.png" if os.path.exists("argust_icon.png") else "🤖"
st.set_page_config(page_title="Argust AI Super-App", page_icon=icon_path, layout="centered")
if os.path.exists("argust_icon.png"):
    st.logo("argust_icon.png")

# 2. Chat History Helpers
def load_chats():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_chats(chats):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(chats, f, indent=2)

if "chats" not in st.session_state:
    st.session_state.chats = load_chats()

if (
    "current_chat_id" not in st.session_state
    or st.session_state.current_chat_id not in st.session_state.chats
):
    new_id = str(uuid.uuid4())
    st.session_state.chats[new_id] = {"title": "New Chat", "messages": list()}
    st.session_state.current_chat_id = new_id

# 3. Sidebar Navigation & Tools
with st.sidebar:
    st.title("Argust AI")
    st.caption("All-in-One Intelligent Super-App")

    active_page = st.radio(
    "Navigate",
    [
        "💬 AI Chat",
        "📚 Study & Exam Prep",
        "📰 Live Updates Hub",
        "🧮 Scientific Calculator",
        "🌐 World Clock",
    ],
)

    st.divider()

    if active_page == "💬 AI Chat":
        if st.button("➕ New Chat", use_container_width=True, type="primary"):
            new_id = str(uuid.uuid4())
            st.session_state.chats[new_id] = {"title": "New Chat", "messages": list()}
            st.session_state.current_chat_id = new_id
            save_chats(st.session_state.chats)
            st.rerun()

        use_web_search = st.toggle("🔍 Free Live Web Search", value=True)
        mode = st.selectbox(
            "Assistant Mode",
            ["Balanced", "Expert Coder & Bug Checker", "Concise & Direct"],
        )

        st.divider()
        st.subheader("Recent Chats")
        chat_ids = list(reversed(list(st.session_state.chats.keys())))
        for cid in chat_ids:
            chat_data = st.session_state.chats[cid]
            if len(chat_data["messages"]) == 0 and cid != st.session_state.current_chat_id:
                continue

            col1, col2 = st.columns([0.82, 0.18])
            is_active = cid == st.session_state.current_chat_id
            with col1:
                if st.button(
                    f"💬 {chat_data['title']}",
                    key=f"select_{cid}",
                    use_container_width=True,
                    type="secondary" if not is_active else "primary",
                ):
                    st.session_state.current_chat_id = cid
                    st.rerun()
            with col2:
                if st.button("🗑️", key=f"del_{cid}", help="Delete chat"):
                    del st.session_state.chats[cid]
                    if len(st.session_state.chats) == 0:
                        fresh_id = str(uuid.uuid4())
                        st.session_state.chats[fresh_id] = {"title": "New Chat", "messages": list()}
                        st.session_state.current_chat_id = fresh_id
                    elif cid == st.session_state.current_chat_id:
                        st.session_state.current_chat_id = list(st.session_state.chats.keys())[-1]
                    save_chats(st.session_state.chats)
                    st.rerun()

    with st.expander("🔑 Developer API Keys", expanded=False):
        key_label = st.text_input("App / User Name", placeholder="e.g., My Website")
        if st.button("Generate API Key", use_container_width=True):
            if key_label.strip():
                new_key = issue_new_api_key(key_label.strip())
                st.success("Copy now (shown once):")
                st.code(new_key)
            else:
                st.warning("Enter a name first.")

        stored_keys = load_keys()
        for k_hash, info in list(stored_keys.items()):
            c1, c2 = st.columns([0.8, 0.2])
            c1.caption(f"**{info['label']}**\n`{info['prefix']}`")
            if c2.button("🗑️", key=f"key_{k_hash}"):
                revoke_api_key(k_hash)
                st.rerun()

    st.divider()
    st.markdown(f"**Creator:** {CREATOR_NAME}  \n**Status:** 🟢 Light Mode Active")


# =========================================================
# PAGE 1: AI CHAT
# =========================================================
if active_page == "💬 AI Chat":
    current_chat = st.session_state.chats[st.session_state.current_chat_id]
    avatar_img = "argust_icon.png" if os.path.exists("argust_icon.png") else None

    st.title("Argust AI")
    st.caption(f"Created by {CREATOR_NAME} • {mode} • {'Web Search ON' if use_web_search else 'Search OFF'}")

    for message in current_chat["messages"]:
        icon = avatar_img if message["role"] == "assistant" else None
        with st.chat_message(message["role"], avatar=icon):
            st.markdown(message["content"])

    if prompt := st.chat_input("Ask Argust anything..."):
        if len(current_chat["messages"]) == 0:
            current_chat["title"] = prompt[:28] + ("..." if len(prompt) > 28 else "")

        current_chat["messages"].append({"role": "user", "content": prompt})
        save_chats(st.session_state.chats)

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant", avatar=avatar_img):
            with st.spinner("Searching & processing..."):
                reply = generate_light_response(prompt, style=mode, use_search=use_web_search)
                st.markdown(reply)
                current_chat["messages"].append({"role": "assistant", "content": reply})
                save_chats(st.session_state.chats)
                st.rerun()


# =========================================================
# PAGE 2: LIVE UPDATES HUB
# =========================================================
elif active_page == "📰 Live Updates Hub":
    st.title("📰 Argust Live Updates")
    st.caption("Real-time stories across World News, Football, Anime, Movies, and Fashion.")

    categories = ["🌍 World News", "⚽ Football", "🎌 Anime Updates", "🎬 Movies", "👗 Fashion"]
    selected_cat = st.segmented_control("Choose Category", categories, default="🌍 World News")
    if not selected_cat:
        selected_cat = "🌍 World News"

    _, col_r2 = st.columns([0.75, 0.25])
    with col_r2:
        refresh = st.button("🔄 Refresh Feed", use_container_width=True)

    @st.cache_data(ttl=600)
    def fetch_cached_feed(cat):
        return get_category_updates(cat)

    if refresh:
        fetch_cached_feed.clear()

    with st.spinner(f"Fetching latest {selected_cat}..."):
        articles = fetch_cached_feed(selected_cat)

    if not articles:
        st.warning("Could not load live updates right now. Check your internet connection and click Refresh.")
    else:
        for item in articles:
            title = item.get("title", "Untitled Story")
            body = item.get("body", item.get("snippet", ""))
            link = item.get("url", item.get("href", ""))
            source = item.get("source", "")
            date_str = item.get("date", "")

            with st.container(border=True):
                st.subheader(title)
                if source or date_str:
                    st.caption(f"{source} • {date_str}".strip(" •"))
                st.write(body)
                if link:
                    st.markdown(f"[Read Full Story ↗]({link})")


# =========================================================
# PAGE 3: ADVANCED SCIENTIFIC CALCULATOR & CONVERTER
# =========================================================
elif active_page == "🧮 Scientific Calculator":
    st.title("🧮 Argust Scientific Calculator")
    st.caption("Advanced scientific math, quadratic solver, and unit conversions.")

    tab_sci, tab_quad, tab_conv = st.tabs(["🔬 Scientific Math", "📐 Quadratic Solver", "⚖️ Unit Converter"])

    with tab_sci:
        st.markdown("Tap buttons below or type directly:")
        angle_mode = st.radio("Trigonometry Angle Mode", ["Degrees", "Radians"], horizontal=True)

        if "calc_expr" not in st.session_state:
            st.session_state.calc_expr = ""

        # Callback runs BEFORE widgets are drawn on rerun (prevents StreamlitWidgetAlreadyInstantiatedError)
        def press_calc_key(label: str):
            if label == "C":
                st.session_state.calc_expr = ""
            elif label == "⌫":
                st.session_state.calc_expr = st.session_state.calc_expr[:-1]
            else:
                st.session_state.calc_expr += label

        st.text_input("Expression", key="calc_expr", placeholder="e.g., sqrt(144) + sin(30) * 10")

        keypad_rows = [
            ["7", "8", "9", "/", "sqrt("],
            ["4", "5", "6", "*", "sin("],
            ["1", "2", "3", "-", "cos("],
            ["0", ".", "^", "+", "tan("],
            ["(", ")", "pi", "⌫", "C"]
        ]

        for r_idx, row in enumerate(keypad_rows):
            cols = st.columns(5)
            for c_idx, btn_label in enumerate(row):
                cols[c_idx].button(
                    btn_label,
                    key=f"pad_{r_idx}_{c_idx}",
                    use_container_width=True,
                    on_click=press_calc_key,
                    args=(btn_label,)
                )

        if st.session_state.calc_expr:
            try:
                def sin_fn(x):
                    return math.sin(math.radians(x)) if angle_mode == "Degrees" else math.sin(x)

                def cos_fn(x):
                    return math.cos(math.radians(x)) if angle_mode == "Degrees" else math.cos(x)

                def tan_fn(x):
                    return math.tan(math.radians(x)) if angle_mode == "Degrees" else math.tan(x)

                safe_env = {
                    "__builtins__": None,
                    "sqrt": math.sqrt,
                    "sin": sin_fn,
                    "cos": cos_fn,
                    "tan": tan_fn,
                    "log": math.log,
                    "log10": math.log10,
                    "exp": math.exp,
                    "factorial": math.factorial,
                    "abs": abs,
                    "round": round,
                    "pi": math.pi,
                    "e": math.e,
                }
                clean_expr = st.session_state.calc_expr.replace("^", "**")
                result = eval(clean_expr, safe_env, {})
                st.success(f"Result: {result}")
            except Exception:
                st.caption("Finish typing your expression (e.g., close parentheses `)`) to see the result.")

    with tab_quad:
        st.markdown("Solve $ax^2 + bx + c = 0$")
        col_a, col_b, col_c = st.columns(3)
        a = col_a.number_input("a", value=1.0)
        b = col_b.number_input("b", value=-5.0)
        c = col_c.number_input("c", value=6.0)
        if st.button("Solve Equation", type="primary"):
            if a == 0:
                st.error("'a' cannot be 0 in a quadratic equation.")
            else:
                d = (b ** 2) - (4 * a * c)
                if d > 0:
                    x1 = (-b + math.sqrt(d)) / (2 * a)
                    x2 = (-b - math.sqrt(d)) / (2 * a)
                    st.success(f"Two Real Roots: x₁ = {x1:.4f} and x₂ = {x2:.4f}")
                elif d == 0:
                    x = -b / (2 * a)
                    st.success(f"One Real Root: x = {x:.4f}")
                else:
                    real = -b / (2 * a)
                    imag = math.sqrt(abs(d)) / (2 * a)
                    st.info(f"Complex Roots: x₁ = {real:.4f} + {imag:.4f}i and x₂ = {real:.4f} - {imag:.4f}i")

    with tab_conv:
        conv_type = st.selectbox(
            "Conversion Type",
            ["Temperature (°C / °F / K)", "Length (km / miles / m / ft)", "Weight (kg / lbs / g)"]
        )
        val = st.number_input("Enter Value", value=1.0)
        if "Temperature" in conv_type:
            unit = st.selectbox("From Unit", ["Celsius (°C)", "Fahrenheit (°F)", "Kelvin (K)"])
            if "Celsius" in unit:
                st.write(f"**Fahrenheit:** {(val * 9/5) + 32:.2f} °F | **Kelvin:** {val + 273.15:.2f} K")
            elif "Fahrenheit" in unit:
                c_val = (val - 32) * 5/9
                st.write(f"**Celsius:** {c_val:.2f} °C | **Kelvin:** {c_val + 273.15:.2f} K")
            else:
                c_val = val - 273.15
                st.write(f"**Celsius:** {c_val:.2f} °C | **Fahrenheit:** {(c_val * 9/5) + 32:.2f} °F")
        elif "Length" in conv_type:
            unit = st.selectbox("From Unit", ["Kilometers (km)", "Miles", "Meters (m)", "Feet (ft)"])
            meters = {"Kilometers (km)": val * 1000, "Miles": val * 1609.34, "Meters (m)": val, "Feet (ft)": val * 0.3048}[unit]
            st.write(f"**km:** {meters/1000:.4f} | **Miles:** {meters/1609.34:.4f} | **Meters:** {meters:.2f} | **Feet:** {meters/0.3048:.2f}")
        elif "Weight" in conv_type:
            unit = st.selectbox("From Unit", ["Kilograms (kg)", "Pounds (lbs)", "Grams (g)"])
            kg = {"Kilograms (kg)": val, "Pounds (lbs)": val * 0.453592, "Grams (g)": val / 1000}[unit]
            st.write(f"**kg:** {kg:.4f} | **Pounds:** {kg / 0.453592:.4f} | **Grams:** {kg * 1000:.2f}")

# =========================================================
# PAGE 4: WORLD CLOCK
# =========================================================
elif active_page == "🌐 World Clock":
    st.title("🌐 Argust World Clock")
    st.caption("Live local times across major global cities.")

    if st.button("🔄 Refresh Time"):
        st.rerun()

    cities = [
        ("🇳🇬 Lagos", "Africa/Lagos"),
        ("🇬🇧 London", "Europe/London"),
        ("🇺🇸 New York", "America/New_York"),
        ("🇯🇵 Tokyo", "Asia/Tokyo"),
        ("🇦🇪 Dubai", "Asia/Dubai"),
        ("🇫🇷 Paris", "Europe/Paris"),
    ]

    cols = st.columns(2)
    for idx, (city_label, tz_name) in enumerate(cities):
        now_city = datetime.now(ZoneInfo(tz_name))
        with cols[idx % 2]:
            with st.container(border=True):
                st.subheader(city_label)
                st.markdown(f"### {now_city.strftime('%I:%M:%S %p')}")
                st.caption(now_city.strftime("%A, %b %d, %Y"))
# =========================================================
# PAGE 5: STUDY & EXAM PREP (PDF, WORD, POWERPOINT QUIZ)
# =========================================================
elif active_page == "📚 Study & Exam Prep":
  st.title("📚 Argust Study & Exam Prep")
  st.caption(
      "Upload PDF, Word (.docx), PowerPoint (.pptx), or TXT notes to summarize"
      " and take practice exams."
  )

  uploaded_doc = st.file_uploader(
      "Upload Your Study Material", type=["pdf", "docx", "pptx", "txt"]
  )

  if uploaded_doc is not None:
    # Extract text once per uploaded file
    if st.session_state.get("last_doc_name") != uploaded_doc.name:
      with st.spinner(f"Reading {uploaded_doc.name}..."):
        extracted = extract_document_text(uploaded_doc)
        st.session_state.doc_text = extracted
        st.session_state.last_doc_name = uploaded_doc.name
        st.session_state.exam_questions = []

    doc_text = st.session_state.get("doc_text", "")
    if doc_text.startswith("ERROR:") or not doc_text:
      st.error(
          doc_text
          or "Could not extract readable text from this file (it may be a"
          " scanned image PDF)."
      )
    else:
      st.success(
          f"Loaded **{uploaded_doc.name}** ({len(doc_text):,} characters"
          " extracted)"
      )

      with st.expander("📄 Preview Extracted Notes", expanded=False):
        st.text(doc_text[:2000] + ("..." if len(doc_text) > 2000 else ""))

      tab_quiz, tab_sum = st.tabs(
          ["📝 Practice Exam Quiz", "✨ Study Summary & Q&A"]
      )

      with tab_quiz:
                offline_quiz = st.toggle(
                    "✈️ Offline Quiz Mode (Works without internet — skips online answer cross-check)",
                    value=False
                )
                c1, c2 = st.columns(2)
                num_q = c1.slider("Number of Questions", min_value=3, max_value=15, value=5)
                diff = c2.selectbox(
                    "Difficulty Level",
                    ["Easy", "Medium", "Hard"],
                    index=1,
                    disabled=offline_quiz
                )

                if st.button("🎯 Generate Practice Exam", type="primary"):
                    st.session_state.quiz_was_offline = offline_quiz
                    if offline_quiz:
                        with st.spinner("Generating offline practice exam from your notes..."):
                            st.session_state.exam_questions = generate_offline_quiz(doc_text, num_questions=num_q)
                    else:
                        with st.spinner("Setting exam questions from your document..."):
                            ai_qs = generate_exam_quiz(doc_text, num_questions=num_q, difficulty=diff)
                            # Automatic offline fallback if internet is disconnected
                            if not ai_qs:
                                st.warning("No internet connection detected — switched to Offline Quiz Mode automatically.")
                                st.session_state.quiz_was_offline = True
                                ai_qs = generate_offline_quiz(doc_text, num_questions=num_q)
                            st.session_state.exam_questions = ai_qs

                questions = st.session_state.get("exam_questions", [])
                if questions:
                    st.divider()
                    with st.form("exam_form"):
                        user_answers = {}
                        for idx, q in enumerate(questions):
                            st.markdown(f"**Q{idx + 1}. {q['question']}**")
                            user_answers[idx] = st.radio(
                                "Select answer:",
                                q["options"],
                                key=f"q_opt_{idx}",
                                index=None,
                                label_visibility="collapsed",
                            )
                            st.write("")

                        submitted = st.form_submit_button("✅ Submit Exam & See Score")

                    if submitted:
                        if st.session_state.get("quiz_was_offline", False):
                            # Offline mode: grade directly from notes without online verification
                            verified_questions = questions
                        else:
                            with st.spinner("🔍 Argust is double-checking every answer on the live internet before grading..."):
                                verified_questions = verify_exam_answers_online(questions, doc_text)
                                st.session_state.exam_questions = verified_questions

                        score = 0
                        st.divider()
                        for idx, q in enumerate(verified_questions):
                            chosen = user_answers.get(idx)
                            correct = q["answer"]
                            badge = q.get("verified_source", "✈️ Offline Study Notes (No Web Check)")
                            if chosen == correct:
                                score += 1
                                st.success(f"**Q{idx + 1}: Correct!** ({correct})")
                            else:
                                st.error(
                                    f"**Q{idx + 1}: Incorrect.** You picked: `{chosen or 'No answer'}` | Correct answer: **{correct}**"
                                )
                            st.caption(f"{badge} • 💡 {q.get('explanation', '')}")

                        percent = round((score / len(verified_questions)) * 100)
                        st.subheader(
                            f"🏆 Final Exam Score: {score} / {len(verified_questions)} ({percent}%)"
                        )

      with tab_sum:
        if st.button("📖 Summarize Key Exam Points", use_container_width=True):
          with st.spinner("Summarizing key concepts..."):
            summary = generate_light_response(
                "Summarize the most important exam points, definitions, and"
                f" formulas from these study notes:\n\n{doc_text[:8000]}",
                style="Balanced",
                use_search=False,
            )
            st.markdown(summary)

        doc_question = st.text_input(
            "Ask a specific question about this document:",
            placeholder="e.g., Explain chapter 2 in simple terms",
        )
        if doc_question:
          with st.spinner("Checking your document..."):
            ans = generate_light_response(
                f"Answer this question using ONLY the document text"
                f" below.\nQuestion: {doc_question}\n\nDocument:\n{doc_text[:8000]}",
                style="Balanced",
                use_search=False,
            )
            st.markdown(ans)