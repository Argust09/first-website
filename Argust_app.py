import ast
import math
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from argust_engine import (
    CREATOR_NAME,
    CREATOR_NICKNAME,
    authenticate_user,
    clear_device_session,
    delete_custom_memory,
    extract_document_text,
    generate_exam_quiz,
    generate_light_response,
    generate_offline_quiz,
    get_category_updates,
    get_user_notebook,
    issue_new_api_key,
    load_custom_memory,
    load_keys,
    load_users,
    log_user_activity,
    register_user,
    revoke_api_key,
    save_user_notebook,
    set_user_ban_status,
    teach_argust,
    verify_exam_answers_online,
)

# 1. Page Configuration
icon_path = "argust_icon.png" if os.path.exists("argust_icon.png") else "🤖"
st.set_page_config(page_title="Argust AI Super-App", page_icon=icon_path, layout="centered")

# Capture visitor IP address and browser/device info from request headers
try:
    headers = st.context.headers
    forwarded_for = headers.get("X-Forwarded-For", "")
    client_ip = forwarded_for.split(",")[0].strip() if forwarded_for else headers.get("Remote-Addr", "Unknown")
    client_device = headers.get("User-Agent", "Unknown Browser")
except Exception:
    client_ip = "Unknown"
    client_device = "Unknown Browser"

if "logged_in_user" not in st.session_state:
    st.session_state.logged_in_user = None

# Double-check user hasn't been banned mid-session
if st.session_state.logged_in_user:
    all_u = load_users()
    if all_u.get(st.session_state.logged_in_user, {}).get("banned", False):
        st.session_state.logged_in_user = None

if not st.session_state.logged_in_user:
    col_left, col_mid, col_right = st.columns([1, 2, 1])
    with col_mid:
        if os.path.exists("argust_icon.png"):
            st.image("argust_icon.png", width=85)
        st.title("Welcome to Argust AI")
        st.caption(
            f"Engineered by {CREATOR_NAME} ({CREATOR_NICKNAME}) • Sign in to open your private chat notebook."
        )

        auth_tab1, auth_tab2 = st.tabs(["🔐 Sign In", "✨ Create Account"])

        with auth_tab1:
            l_user = st.text_input("Username", key="login_user_input")
            l_pass = st.text_input("PIN or Password", type="password", key="login_pass_input")
            if st.button("🚀 Enter Argust AI", type="primary", use_container_width=True, key="login_submit_btn"):
                if not l_user.strip() or not l_pass.strip():
                    st.warning("Please type both your Username and PIN/Password.")
                else:
                    ok, res, token = authenticate_user(l_user, l_pass, client_ip, client_device)
                    if ok:
                        st.session_state.logged_in_user = res
                        st.session_state.device_token = token
                        st.rerun()
                    else:
                        st.error(res)

        with auth_tab2:
            s_user = st.text_input("Choose a Username", placeholder="e.g., tunde_01", key="signup_user_input")
            s_pass = st.text_input("Create a PIN or Password (min 4 chars)", type="password", key="signup_pass_input")
            if st.button("📓 Create My Private Notebook", type="primary", use_container_width=True, key="signup_submit_btn"):
                if not s_user.strip() or not s_pass.strip():
                    st.warning("Please enter a Username and a 4+ character PIN/Password.")
                else:
                    ok, res, token = register_user(s_user, s_pass, client_ip, client_device)
                    if ok:
                        st.session_state.logged_in_user = res
                        st.session_state.device_token = token
                        st.rerun()
                    else:
                        st.error(res)

    st.stop()

current_user = st.session_state.logged_in_user

if os.path.exists("argust_icon.png"):
    st.logo("argust_icon.png")
# 2. Private User Notebook Helpers ("Textbook & Sheets")
user_notebook = get_user_notebook(current_user)
if not user_notebook:
    user_notebook = {
        "Sheet 1 — Welcome": [
            {
                "role": "assistant",
                "content": f"Welcome back to your private Argust Notebook, **{current_user}**! 📓"
            }
        ]
    }
    save_user_notebook(current_user, user_notebook)

sheet_names = list(user_notebook.keys())

if "active_sheet" not in st.session_state or st.session_state.active_sheet not in sheet_names:
    st.session_state.active_sheet = sheet_names[0]

# 3. Sidebar Navigation & Tools
if "admin_view" not in st.session_state:
    st.session_state.admin_view = False

with st.sidebar:
    # Top-left Argust AI Logo + Secret Developer Portal Trigger
    logo_col, title_col = st.columns([1, 2.5])
    with logo_col:
        if os.path.exists("argust_icon.png"):
            st.image("argust_icon.png", width=52)
    with title_col:
        if st.button("Argust AI", key="secret_logo_btn", help="Argust AI Super-App"):
            st.session_state.admin_view = not st.session_state.admin_view
            st.rerun()

    st.caption("All-in-One Intelligent Super-App")
    st.markdown(f"👤 Signed in as **`{current_user}`**")
    if st.button("🚪 Sign Out", use_container_width=True):
        clear_device_session(current_user, st.session_state.get("device_token", ""))
        st.session_state.logged_in_user = None
        st.session_state.device_token = ""
        st.session_state.is_argust_admin = False
        st.rerun()

    st.divider()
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
    st.subheader("📓 My Chat Notebook")
    st.session_state.active_sheet = st.selectbox(
        "Select Chat Sheet",
        sheet_names,
        index=sheet_names.index(st.session_state.active_sheet),
    )

    c_new, c_del = st.columns(2)
    if c_new.button("➕ New Sheet", use_container_width=True):
        new_sheet_name = f"Sheet {len(sheet_names) + 1}"
        user_notebook[new_sheet_name] = [
            {
                "role": "assistant",
                "content": f"New private sheet opened for **{current_user}**. How can I help?",
            }
        ]
        save_user_notebook(current_user, user_notebook)
        st.session_state.active_sheet = new_sheet_name
        st.rerun()

    if c_del.button("🗑️ Delete Sheet", use_container_width=True):
        if len(sheet_names) > 1:
            del user_notebook[st.session_state.active_sheet]
            save_user_notebook(current_user, user_notebook)
            st.session_state.active_sheet = list(user_notebook.keys())[0]
            st.rerun()
        else:
            st.warning("You must keep at least 1 sheet in your notebook.")

    st.divider()
    st.subheader("⚙️ Assistant Settings")
    use_web_search = st.toggle("🌐 Free Live Web Search", value=True)
    response_style = st.selectbox(
        "Assistant Mode",
        ["Balanced", "Concise & Direct", "Expert Coder & Bug Checker"],
    )

    with st.expander("🧠 Teach Argust (Custom Memory)"):
        t_trig = st.text_input("Trigger Phrase", placeholder="e.g., my school")
        t_ans = st.text_area("Custom Reply", placeholder="e.g., University of Lagos")
        if st.button("💾 Save Memory", use_container_width=True):
            if t_trig.strip() and t_ans.strip():
                teach_argust(t_trig, t_ans)
                st.success("Saved to permanent memory!")
                st.rerun()

        mem_items = load_custom_memory()
        for m_key in list(mem_items.keys()):
            mc1, mc2 = st.columns([4, 1])
            mc1.caption(f"**{m_key}**: {mem_items[m_key][:40]}...")
            if mc2.button("🗑️", key=f"delmem_{m_key}"):
                delete_custom_memory(m_key)
                st.rerun()

    with st.expander("🔑 Developer API Keys"):
        st.caption("Create a personal API key with a custom request limit.")
        new_label = st.text_input("Key Name", placeholder="e.g., My Portfolio Bot", key="user_key_lbl")
        limit_choice = st.selectbox(
            "Request Limit (Groq-style Quota)",
            (0, 10, 50, 100, 500, 1000),
            format_func=lambda x: (
                "Unlimited Requests" if x == 0 else f"Max {x} Requests"
            ),
        )
        if st.button("➕ Create My API Key", use_container_width=True):
            if new_label.strip():
                fresh_key = issue_new_api_key(
                    new_label.strip(),
                    owner=current_user,
                    max_requests=limit_choice,
                )
                st.success("Save this key now — it will never be shown again:")
                st.code(fresh_key, language="text")
            else:
                st.warning("Enter a Key Name first.")

        all_keys = load_keys()
        my_keys = {h: m for h, m in all_keys.items() if m.get("owner") == current_user}
        if my_keys:
            st.markdown("**Your Active Keys:**")
            for k_hash, meta in list(my_keys.items()):
                lim = meta.get("max_requests", 0)
                used = meta.get("used_requests", 0)
                quota_txt = f"{used}/{lim}" if lim > 0 else f"{used}/∞"
                c1, c2 = st.columns([4, 1])
                c1.markdown(f"**{meta.get('label')}** (`{quota_txt}`)\n`{meta.get('prefix')}`")
                if c2.button("🗑️", key=f"myrev_{k_hash}", help="Revoke your key"):
                    revoke_api_key(k_hash)
                    st.rerun()

# =========================================================
# SECRET DEVELOPER ADMIN CONTROL PANEL (TRIGGERED BY LOGO)
# =========================================================
if st.session_state.get("admin_view", False):
    col_back, _ = st.columns([1, 4])
    if col_back.button("← Back to Argust AI", use_container_width=True):
        st.session_state.admin_view = False
        st.rerun()

    st.title("🛡️ Argust Developer Control Center")
    st.caption(f"Restricted Owner Portal • Engineered by {CREATOR_NAME} ({CREATOR_NICKNAME})")

    try:
        admin_pin = str(st.secrets.get("ARGUST_ADMIN_PIN", os.getenv("ARGUST_ADMIN_PIN", "0909")))
    except Exception:
        admin_pin = os.getenv("ARGUST_ADMIN_PIN", "0909")

    if "is_argust_admin" not in st.session_state:
        st.session_state.is_argust_admin = False

    if not st.session_state.is_argust_admin:
        with st.form("dev_pin_gate"):
            pin_try = st.text_input("Enter Developer PIN to unlock Admin Control Panel", type="password")
            if st.form_submit_button("🔓 Unlock Developer Panel", type="primary"):
                if pin_try == admin_pin:
                    st.session_state.is_argust_admin = True
                    st.rerun()
                else:
                    st.error("Access Denied: Invalid Developer PIN.")
    else:
        if st.button("🔒 Lock Developer Panel"):
            st.session_state.is_argust_admin = False
            st.rerun()

        st.divider()
        users_db = load_users()
        all_keys = load_keys()

        m1, m2 = st.columns(2)
        m1.metric("Total Registered Users", len(users_db))
        m2.metric("Total Active API Keys", len(all_keys))
        import argust_engine
        if argust_engine.get_supabase() and not argust_engine.LAST_SUPABASE_ERROR:
            st.success("☁️ Supabase Permanent Cloud Database: CONNECTED")
        else:
            st.error(f"⚠️ Supabase Issue: {argust_engine.LAST_SUPABASE_ERROR or 'Client not initialized'}")

        st.subheader("👥 Registered Users, Devices, Search Logs & Bans")
        if not users_db:
            st.info("No registered users yet.")
        else:
            for uname, udata in users_db.items():
                is_banned = udata.get("banned", False)
                status_badge = "🚫 BANNED" if is_banned else "✅ Active"
                with st.expander(f"{status_badge} — {uname} (IP: {udata.get('last_ip', 'Unknown')})"):
                    st.markdown(
                        f"**Display Name:** {udata.get('display_name', uname)} | "
                        f"**Joined:** `{udata.get('created', 'N/A')}` | "
                        f"**Notebook Sheets:** `{len(udata.get('notebook', {}))}`"
                    )
                    st.caption(f"🌐 **Last IP Address:** `{udata.get('last_ip', 'Unknown')}`")
                    st.caption(f"📱 **Device / Browser:** `{udata.get('last_device', 'Unknown')}`")

                    # Ban / Unban Toggle
                    if uname != current_user:
                        if not is_banned:
                            if st.button(f"🚫 Ban '{uname}' From Argust", key=f"ban_{uname}", type="primary"):
                                set_user_ban_status(uname, True)
                                st.warning(f"User '{uname}' has been banned and logged out.")
                                st.rerun()
                        else:
                            if st.button(f"✅ Unban '{uname}'", key=f"unban_{uname}"):
                                set_user_ban_status(uname, False)
                                st.success(f"User '{uname}' has been unbanned.")
                                st.rerun()

                    # Recent Search & Chat Activity Log
                    logs = udata.get("activity_log", [])
                    if not logs:
                        st.caption("No searches or prompts logged yet.")
                    else:
                        st.markdown("**Recent Searches & Prompts:**")
                        for entry in reversed(logs[-10:]):
                            st.markdown(f"- `{entry.get('time')}` (`{entry.get('ip')}`): {entry.get('query')}")

        st.divider()
        st.subheader("🔑 All Platform API Keys (Monitor & Revoke)")
        if not all_keys:
            st.info("No active API keys on the server.")
        else:
            for k_hash, meta in list(all_keys.items()):
                lim = meta.get("max_requests", 0)
                used = meta.get("used_requests", 0)
                quota_txt = f"{used} / {lim}" if lim > 0 else f"{used} / Unlimited"

                k_col1, k_col2, k_col3 = st.columns([3, 2, 1])
                k_col1.markdown(f"**{meta.get('label', 'Key')}**\n`{meta.get('prefix', '')}`")
                k_col2.markdown(f"Owner: **`{meta.get('owner', 'unknown')}`**\nUsage: `{quota_txt}`")
                if k_col3.button("🚫 Revoke", key=f"adm_full_rev_{k_hash}", type="primary"):
                    revoke_api_key(k_hash)
                    st.rerun()

# =========================================================
# PAGE 1: AI CHAT (PRIVATE USER NOTEBOOK SHEET)
# =========================================================
elif active_page == "💬 AI Chat":

    st.title(f"💬 Argust AI — {st.session_state.active_sheet}")
    current_messages = user_notebook[st.session_state.active_sheet]

    for msg in current_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if prompt := st.chat_input("Ask Argust anything..."):
        current_messages.append({"role": "user", "content": prompt})
        log_user_activity(current_user, prompt, client_ip)
        save_user_notebook(current_user, user_notebook)
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                reply = generate_light_response(
                    prompt,
                    style=response_style,
                    use_search=use_web_search,
                    history=current_messages[:-1],
                )
                st.markdown(reply)

        current_messages.append({"role": "assistant", "content": reply})
        save_user_notebook(current_user, user_notebook)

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
                or "Could not extract readable text from this file (it may be a scanned image PDF)."
            )
        else:
            st.success(
                f"Loaded **{uploaded_doc.name}** ({len(doc_text):,} characters extracted)"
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
