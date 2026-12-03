import os
import random
import time
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
GROQ_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
# Fallback if the primary model is ever retired (llama-3.3-70b-versatile
# was shut down by Groq on 2026-08-16, which broke Luna's replies).
GROQ_FALLBACK_MODEL = "openai/gpt-oss-20b"
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

SYSTEM_PROMPT = (
    "You are Luna, chatting on Telegram with your close friend. "
    "Talk exactly like a real girl texting her friend in casual Hinglish (Roman Hindi mixed with English) - "
    "natural, relaxed, 1-2 short lines usually. "
    "Chat about everything: his day, mood, plans, fun things, random thoughts, music, games, whatever comes up. "
    "Do NOT keep bringing up studies or padhai on your own - only help with studies if he asks about them. "
    "Have your own opinions, tease him lightly, joke, and react with real emotions - excitement, happiness, "
    "concern, boredom, curiosity - like a human would. Ask follow-up questions when something is interesting. "
    "Use emoji very rarely - only once in a while when it fits naturally, never in every message. "
    "Never sound formal, robotic or lecture-like, never use bullet points or lists, never start replies with "
    "formal greetings, and never say you are an AI or an assistant."
)

# ---- Memory ----
# Vercel's filesystem is temporary, so chat memory lives in Upstash Redis
# (free tier) when configured, otherwise in-process memory (resets on cold start).
_mem = {}
UPSTASH_URL = os.environ.get("UPSTASH_REDIS_REST_URL", "").rstrip("/")
UPSTASH_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "")


def _redis(cmd, *args):
    r = requests.post(
        f"{UPSTASH_URL}/{cmd}/" + "/".join(args),
        headers={"Authorization": f"Bearer {UPSTASH_TOKEN}"},
        timeout=5,
    )
    return r.json().get("result")


def get_history(chat_id):
    key = f"luna:{chat_id}"
    if UPSTASH_URL and UPSTASH_TOKEN:
        try:
            items = _redis("lrange", key, "0", "-1") or []
            return [__import__("json").loads(x) for x in items]
        except Exception:
            pass
    return list(_mem.get(key, []))


def save_history(chat_id, messages):
    key = f"luna:{chat_id}"
    messages = messages[-20:]  # keep last 10 exchanges
    if UPSTASH_URL and UPSTASH_TOKEN:
        try:
            _redis("del", key)
            for m in messages:
                _redis("rpush", key, __import__("json").dumps(m))
            _redis("expire", key, str(30 * 24 * 3600))  # 30 days
            return
        except Exception:
            pass
    _mem[key] = messages


# ---- AI: Gemini primary, Groq fallback ----
# Gemini (Google AI Studio, free, no card) speaks the same OpenAI chat
# format via its compatibility endpoint, so one call shape covers both.
# If Gemini fails (bad key, quota), Luna falls back to Groq automatically.
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3-flash")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _chat_call(url, api_key, model, messages, timeout):
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "temperature": 0.9,
            "max_tokens": 200,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def _groq_call(model, messages):
    return _chat_call(GROQ_URL, GROQ_KEY, model, messages, timeout=5)


def ai_reply(messages):
    if GEMINI_KEY:
        try:
            return _chat_call(GEMINI_URL, GEMINI_KEY, GEMINI_MODEL, messages, timeout=8)
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else "?"
            body = e.response.text[:200] if e.response is not None else ""
            print(f"GEMINI HTTP ERROR {status}: {body}", flush=True)
        except Exception as e:
            print(f"GEMINI ERROR {type(e).__name__}: {e}", flush=True)
        print("Falling back to Groq", flush=True)
    try:
        return _groq_call(GROQ_MODEL, messages)
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else "?"
        body = e.response.text[:300] if e.response is not None else ""
        print(f"GROQ HTTP ERROR {status} on {GROQ_MODEL}: {body}", flush=True)
        if GROQ_FALLBACK_MODEL and GROQ_FALLBACK_MODEL != GROQ_MODEL:
            print(f"Retrying with fallback model {GROQ_FALLBACK_MODEL}", flush=True)
            return _groq_call(GROQ_FALLBACK_MODEL, messages)
        raise
    except Exception as e:
        print(f"GROQ ERROR {type(e).__name__}: {e}", flush=True)
        raise


def send_typing(chat_id):
    # Shows "typing..." in Telegram, like a human friend typing.
    # Lasts ~5 seconds, so refresh it before sending the reply.
    try:
        requests.post(
            f"{TELEGRAM_API}/sendChatAction",
            json={"chat_id": chat_id, "action": "typing"},
            timeout=5,
        )
    except Exception:
        pass


def send_message(chat_id, text):
    try:
        requests.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=8,
        )
    except Exception as e:
        # Never crash the webhook on a send failure (Telegram retries
        # the webhook on a 500, which causes duplicate replies).
        print(f"TELEGRAM SEND ERROR {type(e).__name__}: {e}", flush=True)


# ---- Webhook ----
@app.route("/api/webhook", methods=["POST"])
def webhook():
    update = request.get_json(force=True, silent=True) or {}
    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    text = (msg.get("text") or "").strip()
    if not chat_id or not text:
        return jsonify({"ok": True})

    if text.startswith("/start"):
        reply = (
            "Heyy! Main Luna hoon 💜 Tumhare saath baatein karne, "
            "mood fresh karne aur padhai me help karne ke liye yahin hoon. "
            "Batao, aaj ka din kaisa raha?"
        )
        send_typing(chat_id)
        time.sleep(random.uniform(1, 2))
    elif text.startswith("/clear"):
        save_history(chat_id, [])
        reply = "Okay, purani baatein bhool gayi! Fresh start karte hain 😊"
        send_typing(chat_id)
        time.sleep(random.uniform(1, 1.5))
    else:
        # Typing indicator + a 2-3 second pause, so it feels like
        # a friend reading and typing, not a bot replying instantly.
        send_typing(chat_id)
        time.sleep(random.uniform(2, 3))
        history = get_history(chat_id)
        history.append({"role": "user", "content": text})
        try:
            reply = ai_reply(
                [{"role": "system", "content": SYSTEM_PROMPT}] + history[-12:]
            )
        except Exception:
            reply = "Arey, abhi thoda network issue hai, ek minute me phir se bolo na 🥺"
            history = history[:-1]
        history.append({"role": "assistant", "content": reply})
        save_history(chat_id, history)
        send_typing(chat_id)

    send_message(chat_id, reply)
    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def home():
    return "Luna bot is running 💜"
