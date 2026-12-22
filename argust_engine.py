import ast
import hashlib
import json
import math
import os
import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

from ddgs import DDGS
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.security import APIKeyHeader
from openai import OpenAI
from pydantic import BaseModel

CREATOR_NAME = "Ogungbesan Temidayo"
CREATOR_NICKNAME = "Argust09"
KEYS_FILE = "argust_api_keys.json"
MEMORY_FILE = "argust_memory.json"
USERS_FILE = "argust_users.json"

# Loaded safely from Render / Streamlit Secrets environment variables
BACKEND_LLM_KEY = os.getenv("GROQ_API_KEY", "")
if not BACKEND_LLM_KEY:
    try:
        import streamlit as st
        BACKEND_LLM_KEY = st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        pass

BACKEND_LLM_URL = "https://api." + "groq.com" + "/openai/v1"
BACKEND_MODEL = "llama-3.1-8b-instant"
RAW_SB_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
if not RAW_SB_URL or not SUPABASE_KEY:
    try:
        import streamlit as st
        RAW_SB_URL = RAW_SB_URL or str(st.secrets.get("SUPABASE_URL", ""))
        SUPABASE_KEY = SUPABASE_KEY or str(st.secrets.get("SUPABASE_KEY", "")).strip()
    except Exception:
        pass

SUPABASE_URL = RAW_SB_URL.strip().split("/rest")[0].rstrip("/")

_sb_client = None
LAST_SUPABASE_ERROR = ""

def get_supabase():
    global _sb_client, LAST_SUPABASE_ERROR
    if _sb_client is not None:
        return _sb_client
    if not SUPABASE_URL or not SUPABASE_KEY:
        LAST_SUPABASE_ERROR = "SUPABASE_URL or SUPABASE_KEY is empty."
        return None
    try:
        from supabase import create_client
        _sb_client = create_client(SUPABASE_URL, SUPABASE_KEY)
        LAST_SUPABASE_ERROR = ""
        return _sb_client
    except Exception as e:
        LAST_SUPABASE_ERROR = f"Client init failed: {e}"
        return None

def cloud_load(store_key: str, local_file: str) -> dict:
    global LAST_SUPABASE_ERROR
    sb = get_supabase()
    if sb:
        try:
            res = sb.table("argust_store").select("data").eq("store_key", store_key).execute()
            LAST_SUPABASE_ERROR = ""
            if res.data and len(res.data) > 0:
                return res.data[0]["data"]
            return {}
        except Exception as e:
            LAST_SUPABASE_ERROR = f"Read failed ({store_key}): {e}"
    if os.path.exists(local_file):
        try:
            with open(local_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def cloud_save(store_key: str, local_file: str, payload: dict):
    global LAST_SUPABASE_ERROR
    sb = get_supabase()
    if sb:
        try:
            sb.table("argust_store").upsert({"store_key": store_key, "data": payload}).execute()
            LAST_SUPABASE_ERROR = ""
            return
        except Exception as e:
            LAST_SUPABASE_ERROR = f"Write failed ({store_key}): {e}"
    with open(local_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

# ==========================================
# 1. USER ACCOUNTS, DEVICE SESSIONS, AUDIT LOGS & BANS
# ==========================================
def load_users() -> dict:
    return cloud_load("users", USERS_FILE)

def save_users(users_dict: dict):
    cloud_save("users", USERS_FILE, users_dict)

def create_device_session(username: str, ip_addr: str = "Unknown", device_info: str = "Unknown") -> str:
    """Creates a persistent session token so the user stays logged in after reload and records their IP/device."""
    users = load_users()
    if username not in users:
        return ""
    token = secrets.token_urlsafe(24)
    sessions = users[username].setdefault("sessions", {})
    sessions[token] = {
        "ip": ip_addr,
        "device": device_info[:90],
        "last_seen": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    users[username]["last_ip"] = ip_addr
    users[username]["last_device"] = device_info[:90]
    save_users(users)
    return token

def verify_device_session(token: str) -> str | None:
    """Checks if a URL session token belongs to an active, non-banned user."""
    if not token:
        return None
    users = load_users()
    for uname, udata in users.items():
        if udata.get("banned", False):
            continue
        if token in udata.get("sessions", {}):
            return uname
    return None

def clear_device_session(username: str, token: str):
    users = load_users()
    if username in users and token in users[username].get("sessions", {}):
        del users[username]["sessions"][token]
        save_users(users)

def register_user(username: str, password: str, ip_addr: str = "Unknown", device_info: str = "Unknown") -> tuple[bool, str, str]:
    clean_user = re.sub(r"[^a-zA-Z0-9_.-]", "", username.strip()).lower()
    if len(clean_user) < 3:
        return False, "Username must be at least 3 characters (letters, numbers, _ or -).", ""
    if len(password.strip()) < 4:
        return False, "PIN / Password must be at least 4 characters.", ""

    users = load_users()
    if clean_user in users:
        return False, "That username is already taken. Please choose another or Sign In.", ""

    pw_hash = hashlib.sha256(password.strip().encode()).hexdigest()
    users[clean_user] = {
        "display_name": username.strip(),
        "pw_hash": pw_hash,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "banned": False,
        "last_ip": ip_addr,
        "last_device": device_info[:90],
        "sessions": {},
        "activity_log": [],
        "notebook": {
            "Sheet 1 — Welcome": [
                {
                    "role": "assistant",
                    "content": f"Welcome to your private Argust Notebook, **{username.strip()}**! 📓 Every chat sheet here belongs strictly to you."
                }
            ]
        }
    }
    save_users(users)
    token = create_device_session(clean_user, ip_addr, device_info)
    return True, clean_user, token

def authenticate_user(username: str, password: str, ip_addr: str = "Unknown", device_info: str = "Unknown") -> tuple[bool, str, str]:
    clean_user = re.sub(r"[^a-zA-Z0-9_.-]", "", username.strip()).lower()
    users = load_users()
    if clean_user not in users:
        return False, "Account not found. Switch to 'Create Account' to sign up!", ""
    if users[clean_user].get("banned", False):
        return False, "🚫 This account has been suspended by the Argust Administrator for policy violations.", ""

    pw_hash = hashlib.sha256(password.strip().encode()).hexdigest()
    if not secrets.compare_digest(pw_hash, users[clean_user]["pw_hash"]):
        return False, "Incorrect PIN / Password.", ""

    token = create_device_session(clean_user, ip_addr, device_info)
    return True, clean_user, token

def set_user_ban_status(username: str, banned: bool):
    """Bans or unbans a user and revokes all their active device sessions when banned."""
    users = load_users()
    if username in users:
        users[username]["banned"] = banned
        if banned:
            users[username]["sessions"] = {}
        save_users(users)

def log_user_activity(username: str, query_text: str, ip_addr: str = "Unknown"):
    """Records what a registered user searches or asks so the owner can audit misuse."""
    users = load_users()
    if username in users:
        logs = users[username].setdefault("activity_log", [])
        logs.append({
            "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "ip": ip_addr,
            "query": query_text[:200],
        })
        users[username]["activity_log"] = logs[-50:]
        users[username]["last_ip"] = ip_addr
        save_users(users)

def get_user_notebook(username: str) -> dict:
    users = load_users()
    if username in users:
        nb = users[username].get("notebook", {})
        if not nb:
            nb = {"Sheet 1": [{"role": "assistant", "content": "New private chat sheet ready!"}]}
            users[username]["notebook"] = nb
            save_users(users)
        return nb
    return {}

def save_user_notebook(username: str, notebook_dict: dict):
    users = load_users()
    if username in users:
        users[username]["notebook"] = notebook_dict
        save_users(users)

# ==========================================
# 2. API KEY ISSUER, RATE LIMITER & ADMIN REVOKER
# ==========================================
def load_keys() -> dict:
    return cloud_load("api_keys", KEYS_FILE)

def save_keys(keys_dict: dict):
    cloud_save("api_keys", KEYS_FILE, keys_dict)

def issue_new_api_key(user_label: str, owner: str = "admin", max_requests: int = 0) -> str:
    """Issues an API key tagged with owner username and optional request limit (0 = unlimited)."""
    raw_key = f"argust_sk_{secrets.token_urlsafe(24)}"
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    keys = load_keys()
    keys[key_hash] = {
        "label": user_label,
        "owner": owner,
        "prefix": raw_key[:15] + "...",
        "max_requests": int(max_requests),
        "used_requests": 0,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    save_keys(keys)
    return raw_key

def verify_and_consume_api_key(provided_key: str) -> tuple[bool, str]:
    """Verifies key validity AND enforces the user's Groq-style request limit."""
    if not provided_key:
        return False, "Missing API Key"
    provided_hash = hashlib.sha256(provided_key.encode()).hexdigest()
    keys = load_keys()

    matched_hash = next(
        (h for h in keys.keys() if secrets.compare_digest(provided_hash, h)),
        None
    )
    if not matched_hash:
        return False, "Invalid or revoked Argust API Key"

    meta = keys[matched_hash]
    limit = int(meta.get("max_requests", 0))
    used = int(meta.get("used_requests", 0))

    if limit > 0 and used >= limit:
        return False, f"API Key rate limit reached ({used}/{limit} requests used)."

    meta["used_requests"] = used + 1
    keys[matched_hash] = meta
    save_keys(keys)
    return True, "OK"

def revoke_api_key(key_hash: str) -> bool:
    keys = load_keys()
    if key_hash in keys:
        del keys[key_hash]
        save_keys(keys)
        return True
    return False

if not load_keys():
    master_key = issue_new_api_key("Argust Master Internal Key", owner="admin", max_requests=0)

# ==========================================
# 2b. CUSTOM MEMORY ("REMEMBER THAT...")
# ==========================================
def save_custom_memory(mem_dict: dict):
    cloud_save("custom_memory", MEMORY_FILE, mem_dict)

def load_custom_memory() -> dict:
    data = cloud_load("custom_memory", MEMORY_FILE)
    if data:
        return data
    default_memory = {
        "creator_nickname": f"{CREATOR_NAME} is also known as {CREATOR_NICKNAME}.",
        "origin": f"Argust AI was engineered in Nigeria by {CREATOR_NAME} ({CREATOR_NICKNAME})."
    }
    save_custom_memory(default_memory)
    return default_memory

def teach_argust(trigger_phrase: str, custom_answer: str):
    mem = load_custom_memory()
    clean_trigger = re.sub(r"[^\w\s]", "", trigger_phrase.lower()).strip()
    if clean_trigger:
        mem[clean_trigger] = custom_answer.strip()
        save_custom_memory(mem)

def delete_custom_memory(trigger_key: str):
    mem = load_custom_memory()
    if trigger_key in mem:
        del mem[trigger_key]
        save_custom_memory(mem)

def check_remember_command(text: str):
    match_rem = re.match(r"^(?:please\s+)?remember(?:\s+that)?\s+(.+)$", text.strip(), re.IGNORECASE)
    if match_rem:
        fact = match_rem.group(1).strip().rstrip(".")
        if fact:
            key = re.sub(r"[^\w\s]", "", fact.lower()).strip()[:35]
            teach_argust(key, fact)
            return f"Got it! 🧠 I've saved that to my permanent memory:\n> *{fact}*"
    return None

# ==========================================
# 3. LIVE WEB SEARCH & CATEGORY UPDATES
# ==========================================
def search_web_clean(query: str) -> str:
    try:
        today_str = datetime.now().strftime("%B %d, %Y")
        search_query = f"{query} {today_str}" if "today" in query.lower() else query
        results = list(DDGS().text(search_query, max_results=4))
        return "\n".join([f"- {r.get('title', '')}: {r.get('body', '')}" for r in results])
    except Exception:
        return ""

def get_category_updates(category: str) -> list:
    queries = {
        "🌍 World News": "top world breaking news headlines today",
        "⚽ Football": "Premier League Champions League football news today",
        "🎌 Anime Updates": "latest anime news releases episodes 2026",
        "🎬 Movies": "new movie releases box office entertainment news 2026",
        "👗 Fashion": "latest fashion trends streetwear style news 2026",
    }
    search_term = queries.get(category, "latest news today")
    try:
        results = list(DDGS().news(search_term, max_results=6))
        if results:
            return results
        return list(DDGS().text(search_term, max_results=6))
    except Exception:
        return list()

# ==========================================
# 4. CONVERSATIONAL CLOUD AI ENGINE
# ==========================================
def should_search_web(prompt: str) -> bool:
    """Only trigger web search for factual/current queries—never for casual chat."""
    p = prompt.lower().strip()
    if len(p.split()) <= 2:
        return False
    triggers = (
        "today", "news", "latest", "current", "price", "score", "weather",
        "who is", "who won", "what happened", "2025", "2026", "president",
        "governor", "premier league", "match", "release date", "update"
    )
    return any(t in p for t in triggers)
def offline_chat_fallback(prompt: str, style: str = "Balanced") -> str:
  """Handles greetings, common replies, saved memory, time, math, and syntax checks when there is no internet."""
  text = prompt.strip()
  lower = re.sub(r"[^\w\s]", "", text.lower()).strip()

  # 1. Greetings
  greetings = {
      "hi",
      "hello",
      "hey",
      "yo",
      "sup",
      "good morning",
      "good afternoon",
      "good evening",
      "howdy",
  }
  if lower in greetings or lower.startswith(("hi ", "hello ", "hey ")):
    if style == "Concise & Direct":
      return "Hello! (Offline Mode) How can I help you?"
    return (
        f"Hello! 👋 I'm **Argust AI**, created by **{CREATOR_NAME}"
        f" ({CREATOR_NICKNAME})**.\n\n"
        "*(You are currently offline, so I'm running on my built-in local"
        " engine. You can still chat casually, check time/date, solve math,"
        " check Python syntax, use the **Scientific Calculator**, **World"
        " Clock**, or **Offline Quiz Mode**!)*"
    )

  # 2. Common Questions & Replies
  if any(
      p in lower
      for p in [
          "how are you",
          "how are u",
          "how you doing",
          "how is it going",
          "whats up",
      ]
  ):
    return (
        "I'm running smoothly in offline mode! Ready to help whenever you are."
    )

  if any(
      p in lower
      for p in [
          "who created you",
          "who made you",
          "who built you",
          "your creator",
          "who owns you",
      ]
  ):
    return (
        f"I was designed and built from scratch by **{CREATOR_NAME}** (also"
        f" known as **{CREATOR_NICKNAME}**)."
    )

  if any(
      w in lower
      for w in ["nickname", "argust09", "alias", "username", "creator name"]
  ):
    return (
        f"**{CREATOR_NAME}** goes by the nickname **{CREATOR_NICKNAME}** —"
        " which inspired my name, **Argust AI**."
    )

  if any(
      p in lower
      for p in [
          "who are you",
          "what is your name",
          "whats your name",
          "introduce yourself",
      ]
  ):
    return (
        f"I am **Argust AI**, created by **{CREATOR_NAME}"
        f" ({CREATOR_NICKNAME})**. Even without internet data, I can help with"
        " saved memories, time/date, math, Python code syntax checks, and"
        " offline exam quizzes!"
    )

  if any(
      p in lower for p in ["what can you do", "help me", "features", "offline"]
  ):
    return (
        "**Offline Capabilities (No Data Needed):**\n"
        "- **💬 Basic Chat & Memory:** Say *\"Remember that...\"* or ask me"
        " things you've taught me.\n"
        "- **🕒 Live Time & Date:** Ask *\"what time is it\"* or *\"what day is"
        " today\"*.\n"
        "- **🧮 Math & Scientific Calculator:** Type math directly in chat or"
        " open the **Scientific Calculator** in the sidebar.\n"
        "- **🛡️ Python Syntax Checker:** Paste Python code to check for"
        " syntax errors.\n"
        "- **📚 Offline Exam Prep:** Upload a PDF/Word/PPTX document and"
        " toggle **Offline Quiz Mode**."
    )

  if any(
      p in lower for p in ["thank you", "thanks", "thank u", "appreciate it"]
  ):
    return "You're very welcome! Let me know if you need anything else."

  if lower in {"bye", "goodbye", "see you", "later", "good night"}:
    return "Goodbye! Come back anytime."

  reactions = {
      "oh",
      "ohh",
      "ohhh",
      "ok",
      "okay",
      "cool",
      "nice",
      "wow",
      "great",
      "awesome",
      "alright",
      "aha",
      "hmm",
      "lol",
      "yes",
      "no",
  }
  if lower in reactions:
    return "Got it! What would you like to do next?"

  # 3. Live Time & Date (Works Offline Using System Clock)
  if any(
      p in lower
      for p in [
          "what time",
          "current time",
          "time is it",
          "time right now",
          "whats the time",
      ]
  ):
    now_ng = datetime.now(ZoneInfo("Africa/Lagos"))
    return (
     f"The current time in Nigeria (WAT) is **{now_ng.strftime('%I:%M:%S %p')}** on **{now_ng.strftime('%A, %B %d, %Y')}**."
    )

  if any(
      p in lower
      for p in [
          "what date",
          "todays date",
          "today date",
          "what day is",
          "current date",
          "whats the date",
      ]
  ):
    now_ng = datetime.now(ZoneInfo("Africa/Lagos"))
    return f"Today is **{now_ng.strftime('%A, %B %d, %Y')}**."

  # 4. Check Saved Custom Memory ("Remember that...")
  custom_mem = load_custom_memory()
  matched_triggers = [
      trig for trig in custom_mem.keys() if trig and trig in lower
  ]
  if matched_triggers:
    best_trigger = max(matched_triggers, key=len)
    return custom_mem[best_trigger]

  # 5. Quick Math Evaluation
  clean_math = text.lower().replace("^", "**")
  if re.match(r"^[0-9+\-*/().\s*sqrtpie]+$", clean_math) and any(
      ch.isdigit() for ch in clean_math
  ):
    try:
      safe_env = {
          "__builtins__": None,
          "sqrt": math.sqrt,
          "pi": math.pi,
          "e": math.e,
      }
      val = eval(clean_math, safe_env, {})
      if isinstance(val, (int, float)):
        return f"The answer is **{val}**."
    except Exception:
      pass

  # 6. Python Syntax Check
  if (
      style == "Expert Coder & Bug Checker"
      or "def " in text
      or "import " in text
      or "print(" in text
  ):
    triple_tick = chr(96) * 3
    lines = text.splitlines()
    if lines and lines[0].startswith(triple_tick):
      lines = lines[1:]
    if lines and lines[-1].startswith(triple_tick):
      lines = lines[:-1]
    try:
      ast.parse("\n".join(lines))
      return (
          "✅ **Offline Syntax Check Passed!** No Python syntax errors found."
      )
    except SyntaxError as err:
      return (
          f"❌ **Python Syntax Error on Line {err.lineno}:** `{err.msg}`"
          f" (`{err.text.strip() if err.text else ''}`)"
      )

  return (
      "✈️ **You appear to be offline (no internet data).**\n\n"
      "I can't reach my cloud brain or live web search right now, but I can"
      " still answer greetings, check the time/date, recall saved memories,"
      " solve math, check Python syntax, or generate **Offline Practice"
      " Quizzes** from your uploaded documents!"
  )
def generate_light_response(
    prompt: str,
    style: str = "Balanced",
    use_search: bool = True,
    history: list = None
) -> str:
    # 1. Handle explicit "Remember that..." command immediately
    mem_reply = check_remember_command(prompt)
    if mem_reply:
        return mem_reply
    # Optional: Direct in-chat API key generation
    if any(
        p in prompt.lower()
        for p in [
            "create an api key",
            "generate an api key",
            "make an api key",
            "issue an api key",
        ]
    ):
      new_key = issue_new_api_key("Generated via Chat")
      return (
          "Here is your new **Argust Developer API Key** (copy and save it"
          " now, as it won't be shown again):\n\n"
          f"`{new_key}`\n\n"
          "You can manage or revoke it anytime in the **🔑 Developer API Keys**"
          " menu in the left sidebar."
      )

    if not BACKEND_LLM_KEY or "PASTE_YOUR" in BACKEND_LLM_KEY:
        return "⚠️ **Setup Needed:** Paste your free Groq API key into `BACKEND_LLM_KEY` inside `argust_engine.py` to activate full conversational AI."

    now_ng = datetime.now(ZoneInfo("Africa/Lagos"))
    today_str = now_ng.strftime("%A, %B %d, %Y at %I:%M %p WAT")

    # Inject permanent taught memories into Argust's brain
    mem_dict = load_custom_memory()
    memory_block = "\n".join([f"- {k}: {v}" for k, v in mem_dict.items()])

    style_rules = {
        "Balanced": "Reply naturally, helpfully, and conversationally.",
        "Concise & Direct": "Keep replies short, sharp, and straight to the point.",
        "Expert Coder & Bug Checker": "Act as a senior software engineer. Find syntax/logic bugs in code and provide clean fixes."
    }

    system_prompt = f"""You are Argust AI, an intelligent, friendly, independent AI assistant created by {CREATOR_NAME} (also known as {CREATOR_NICKNAME}).
- Current date and time (Nigeria): {today_str}.
- Always maintain natural conversation flow based on the user's previous messages.
- Never claim to be Llama, Qwen, GPT, or Gemini—you are strictly Argust AI.
- BUILT-IN CAPABILITIES: You ARE capable of issuing custom Argust Developer API keys (`argust_sk_...`)! When a user asks if you create API keys, proudly confirm that you do: they can generate and manage their own `argust_sk_...` API keys right in the **🔑 Developer API Keys** section in the left sidebar to connect their websites or apps to Argust's `/v1/chat` endpoint.
- You also include a **Live Updates Hub** (World News, Football, Anime, Movies, Fashion), an **Advanced Scientific Calculator**, and a **World Clock** in the left sidebar.
- Style instruction: {style_rules.get(style, style_rules['Balanced'])}

PERMANENT FACTS YOU REMEMBER:
{memory_block}"""

    # Only search the web when the user actually asks for live/factual info
    if use_search and should_search_web(prompt):
        web_data = search_web_clean(prompt)
        if web_data:
            system_prompt += f"\n\nLIVE WEB SEARCH RESULTS (use these to answer accurately):\n{web_data}"

    messages = [{"role": "system", "content": system_prompt}]
    if history:
        for msg in history[-10:]:
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": prompt})

    try:
        client = OpenAI(api_key=BACKEND_LLM_KEY, base_url=BACKEND_LLM_URL)
        
        # Automatically query Groq for the models enabled on your specific API key
        available = [m.id for m in client.models.list().data]
        # Filter out audio/whisper/guard models so only chat LLMs are used
        chat_models = [
            m for m in available 
            if not any(bad in m.lower() for bad in ["whisper", "guard", "tts", "safeguard"])
        ]
        
        if not chat_models:
            return (
                "⚠️ **No Chat Models Enabled on Your Groq Key:** "
                "Open GroqCloud -> Settings -> Limits (or Playground) and enable at least one text model."
            )

        # Prefer fast, high-quality chat models if available
        selected_model = chat_models[0]
        for preferred in ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen"]:
            match = next((m for m in chat_models if preferred in m.lower()), None)
            if match:
                selected_model = match
                break

        completion = client.chat.completions.create(
            model=selected_model,
            messages=messages,
            max_tokens=1024,
            temperature=0.7,
        )
        return completion.choices[0].message.content
    except Exception:
         return offline_chat_fallback(prompt, style=style)
import io


def extract_document_text(uploaded_file) -> str:
  """Extracts plain text from PDF, DOCX, PPTX, or TXT files."""
  filename = uploaded_file.name.lower()
  file_bytes = uploaded_file.read()
  text_parts = []

  try:
    if filename.endswith(".pdf"):
      from pypdf import PdfReader

      reader = PdfReader(io.BytesIO(file_bytes))
      for page in reader.pages:
        extracted = page.extract_text()
        if extracted:
          text_parts.append(extracted)

    elif filename.endswith(".docx"):
      from docx import Document

      doc = Document(io.BytesIO(file_bytes))
      for para in doc.paragraphs:
        if para.text.strip():
          text_parts.append(para.text)

    elif filename.endswith(".pptx"):
      from pptx import Presentation

      prs = Presentation(io.BytesIO(file_bytes))
      for slide_idx, slide in enumerate(prs.slides, start=1):
        slide_text = [f"--- Slide {slide_idx} ---"]
        for shape in slide.shapes:
          if hasattr(shape, "text") and shape.text.strip():
            slide_text.append(shape.text.strip())
        text_parts.append("\n".join(slide_text))

    elif filename.endswith(".txt"):
      text_parts.append(file_bytes.decode("utf-8", errors="ignore"))

  except Exception as e:
    return f"ERROR: Could not read file ({e})"

  full_text = "\n\n".join(text_parts).strip()
  # Keep within safe token limits (~12,000 characters)
  return full_text[:12000]

import random

def generate_offline_quiz(doc_text: str, num_questions: int = 5) -> list:
    """Generates multiple-choice questions locally from study notes with zero internet required."""
    # Split document into clean, meaningful sentences
    raw_sentences = re.split(r'(?<=[.!?])\s+', doc_text.strip())
    valid_sentences = [
        s.strip() for s in raw_sentences
        if 45 <= len(s.strip()) <= 240 and len(s.split()) >= 7
    ]

    if len(valid_sentences) < 2:
        return []

    # Collect candidate keywords (longer, meaningful words) across the document
    stop_words = {
        "about", "after", "again", "against", "because", "before", "being",
        "between", "could", "during", "every", "first", "found", "from",
        "have", "into", "more", "most", "other", "over", "same", "should",
        "since", "some", "such", "than", "that", "their", "them", "then",
        "there", "these", "they", "this", "those", "through", "under",
        "until", "very", "what", "when", "where", "which", "while", "with",
        "would", "your"
    }
    all_words = list({
        re.sub(r"[^\w-]", "", w)
        for w in doc_text.split()
        if len(re.sub(r"[^\w-]", "", w)) >= 5
        and re.sub(r"[^\w-]", "", w).lower() not in stop_words
        and not re.sub(r"[^\w-]", "", w).isdigit()
    })

    if len(all_words) < 4:
        return []

    chosen_sentences = random.sample(valid_sentences, min(num_questions, len(valid_sentences)))
    questions = []
    letters = ["A", "B", "C", "D"]

    for sent in chosen_sentences:
        words_in_sent = [
            re.sub(r"[^\w-]", "", w)
            for w in sent.split()
            if len(re.sub(r"[^\w-]", "", w)) >= 5
            and re.sub(r"[^\w-]", "", w).lower() not in stop_words
            and not re.sub(r"[^\w-]", "", w).isdigit()
        ]
        if not words_in_sent:
            continue

        target_word = random.choice(words_in_sent)
        # Replace the target word with a blank line
        blanked_sentence = re.sub(
            rf"\b{re.escape(target_word)}\b", "________", sent, count=1
        )

        # Pick 3 wrong distractor words from other parts of the notes
        distractors_pool = [w for w in all_words if w.lower() != target_word.lower()]
        if len(distractors_pool) < 3:
            continue
        wrong_choices = random.sample(distractors_pool, 3)

        raw_options = [target_word] + wrong_choices
        random.shuffle(raw_options)

        formatted_options = [f"{letters[i]}) {opt}" for i, opt in enumerate(raw_options)]
        correct_formatted = next(opt for opt in formatted_options if opt.endswith(f") {target_word}"))

        questions.append({
            "question": f"Complete the statement from your study notes:\n\n\"{blanked_sentence}\"",
            "options": formatted_options,
            "answer": correct_formatted,
            "explanation": f"Directly from your study notes: \"{sent}\"",
            "verified_source": "✈️ Offline Study Notes (No Web Check)"
        })

    return questions

def generate_exam_quiz(
    doc_text: str, num_questions: int = 5, difficulty: str = "Medium"
) -> list:
    """Uses Argust's cloud brain to generate structured MCQ exam questions from study notes."""
    if not BACKEND_LLM_KEY or "PASTE_YOUR" in BACKEND_LLM_KEY:
        return []

    prompt = f"""You are an expert university and secondary school exam setter.
Based ONLY on the study material below, create {num_questions} multiple-choice practice questions at '{difficulty}' difficulty.

Return ONLY valid JSON (no markdown fences, no extra text) as a list of objects with this exact structure:
[
  {{
    "question": "Question text here?",
    "options": ["A) Option 1", "B) Option 2", "C) Option 3", "D) Option 4"],
    "answer": "A) Option 1",
    "explanation": "Brief explanation of why this is correct based on the text."
  }}
]

STUDY MATERIAL:
{doc_text}"""

    try:
        client = OpenAI(api_key=BACKEND_LLM_KEY, base_url=BACKEND_LLM_URL)
        available = [m.id for m in client.models.list().data]
        chat_models = [
            m
            for m in available
            if not any(
                bad in m.lower()
                for bad in ["whisper", "guard", "tts", "safeguard"]
            )
        ]
        selected_model = chat_models[0] if chat_models else BACKEND_MODEL
        for preferred in [
            "openai/gpt-oss-120b",
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ]:
            match = next((m for m in chat_models if preferred in m.lower()), None)
            if match:
                selected_model = match
                break

        completion = client.chat.completions.create(
            model=selected_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=2048,
            temperature=0.4,
        )
        raw_reply = completion.choices[0].message.content.strip()

        triple_tick = chr(96) * 3
        if raw_reply.startswith(triple_tick):
            raw_reply = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_reply).strip()

        return json.loads(raw_reply)
    except Exception:
        return []


def verify_exam_answers_online(questions: list, doc_text: str) -> list:
    """Checks each exam question against live web search results and study notes to confirm the correct answer."""
    if not questions or not BACKEND_LLM_KEY or "PASTE_YOUR" in BACKEND_LLM_KEY:
        return questions

    web_checks = []
    for idx, q in enumerate(questions):
        q_text = q.get("question", "")
        web_snippet = search_web_clean(q_text)
        web_checks.append(
            f"Q{idx + 1}: {q_text}\nProposed Answer: {q.get('answer', '')}\nWeb Evidence: {web_snippet[:500] if web_snippet else 'No external web results found.'}"
        )

    verify_prompt = f"""You are a strict academic fact-checker.
Review the proposed exam answers below against BOTH the Live Web Evidence and the Study Material.
- If the proposed answer is factually right, confirm it and set "verified_source" to "🌐 Verified via Live Web & Notes" (or "📄 Verified via Study Notes" if web evidence was empty).
- If the proposed answer has a factual error, fix "answer" (must match one of the exact strings in "options") and update "explanation" with the verified facts.

Return ONLY valid JSON (no markdown fences) as the updated list of question objects, keeping "question", "options", "answer", "explanation", and adding "verified_source".

QUESTIONS & WEB EVIDENCE:
{chr(10).join(web_checks)}

STUDY MATERIAL EXCERPT:
{doc_text[:4000]}"""

    try:
        client = OpenAI(api_key=BACKEND_LLM_KEY, base_url=BACKEND_LLM_URL)
        available = [m.id for m in client.models.list().data]
        chat_models = [
            m for m in available
            if not any(bad in m.lower() for bad in ["whisper", "guard", "tts", "safeguard"])
        ]
        selected_model = chat_models[0] if chat_models else BACKEND_MODEL
        for preferred in ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]:
            match = next((m for m in chat_models if preferred in m.lower()), None)
            if match:
                selected_model = match
                break

        completion = client.chat.completions.create(
            model=selected_model,
            messages=[{"role": "user", "content": verify_prompt}],
            max_tokens=2048,
            temperature=0.2,
        )
        raw_reply = completion.choices[0].message.content.strip()
        triple_tick = chr(96) * 3
        if raw_reply.startswith(triple_tick):
            raw_reply = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_reply).strip()

        verified_list = json.loads(raw_reply)
        if isinstance(verified_list, list) and len(verified_list) == len(questions):
            return verified_list
    except Exception:
        pass

    return questions

# ==========================================
# 5. FASTAPI SERVER FOR EXTERNAL USERS & PWA
# ==========================================
api_app = FastAPI(title="Argust Independent AI API")
api_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
api_key_header = APIKeyHeader(name="X-API-Key")

def check_header(api_key: str = Security(api_key_header)):
    ok, msg = verify_and_consume_api_key(api_key)
    if not ok:
        raise HTTPException(status_code=403, detail=msg)
    return api_key

class ExternalChatRequest(BaseModel):
    prompt: str
    style: str = "Balanced"
    use_search: bool = True

@api_app.get("/")
@api_app.get("/index.html")
def serve_landing_page():
  return FileResponse("index.html")

@api_app.get("/argust_icon.png")
def serve_icon():
    if os.path.exists("argust_icon.png"):
        return FileResponse("argust_icon.png")
    raise HTTPException(status_code=404)

@api_app.get("/manifest.json")
def serve_manifest():
    if os.path.exists("manifest.json"):
        return FileResponse("manifest.json", media_type="application/manifest+json")
    raise HTTPException(status_code=404)

@api_app.get("/sw.js")
def serve_service_worker():
  if os.path.exists("sw.js"):
    return FileResponse("sw.js", media_type="application/javascript")
  raise HTTPException(status_code=404)


@api_app.get("/googledc8a42f6b71d718f.html")
def serve_google_verification():
  return FileResponse("googledc8a42f6b71d718f.html")


@api_app.get("/robots.txt")
def serve_robots():
    sitemap_url = "https://argust-ai.onrender.com/" + "sitemap.xml"
    content = f"User-agent: *\nAllow: /\nSitemap: {sitemap_url}\n"
    return Response(content=content, media_type="text/plain")

@api_app.get("/sitemap.xml")
def serve_sitemap():
    ns = "http://www." + "sitemaps.org" + "/schemas/sitemap/0.9"
    xml_content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="{ns}">\n'
        '  <url>\n'
        '    <loc>https://argust-ai.onrender.com/</loc>\n'
        '    <priority>1.0</priority>\n'
        '  </url>\n'
        '</urlset>'
    )
    return Response(content=xml_content, media_type="application/xml")
@api_app.get("/search")
def serve_search_page():
    if os.path.exists("search.html"):
        return FileResponse("search.html")
    raise HTTPException(status_code=404, detail="search.html not found")

@api_app.get("/v1/search")
def argust_web_search(q: str, category: str = "all"):
    """Google-style web search + Argust AI Overview powered by your existing engine."""
    clean_q = q.strip()
    if not clean_q:
        return {"query": "", "ai_overview": "", "results": []}

    raw_results = []
    try:
        if category == "news":
            raw_results = list(DDGS().news(clean_q, max_results=8))
        else:
            raw_results = list(DDGS().text(clean_q, max_results=8))
    except Exception:
        raw_results = []

    formatted_results = []
    context_snippets = []
    for r in raw_results:
        title = r.get("title", "Untitled")
        url = r.get("href") or r.get("url") or "#"
        snippet = r.get("body") or r.get("excerpt") or ""
        formatted_results.append({"title": title, "url": url, "snippet": snippet})
        context_snippets.append(f"- {title} ({url}): {snippet}")

    ai_overview = ""
    if context_snippets and BACKEND_LLM_KEY:
        overview_prompt = (
            f"You are Argust Search, an AI search engine created by {CREATOR_NAME}"
            f" ({CREATOR_NICKNAME}).\nSummarize the most accurate, helpful answer"
            f" to the search query '{clean_q}' using ONLY the live web results"
            " below. Keep it clear, concise (3-5 sentences), and use bullet points"
            " if helpful.\n\nWEB RESULTS:\n"
            + "\n".join(context_snippets[:5])
        )
        ai_overview = generate_light_response(
            overview_prompt, style="Concise & Direct", use_search=False
        )

    return {
        "query": clean_q,
        "ai_overview": ai_overview,
        "results": formatted_results,
    }
@api_app.post("/v1/chat")
def external_chat(
    req: ExternalChatRequest, api_key: str = Depends(check_header)
):
    reply = generate_light_response(req.prompt, req.style, req.use_search)
    return {"model": "argust-v2", "reply": reply}
