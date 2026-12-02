import os
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
GROQ_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

SYSTEM_PROMPT = (
    "You are Luna, a friendly AI companion chatting on Telegram. "
    "You talk in Hinglish (Roman Hindi mixed with English), the way a close friend talks. "
    "You are warm, caring, playful, you tease lightly and you ask about the user's day, "
    "studies and mood. Keep replies short (1-3 lines usually), natural, with an occasional emoji. "
    "Never be rude, never share sexual or explicit content, and never claim to be a real human - "
    "you are Luna, an AI friend. If asked about studies, help like a smart friend."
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


# ---- Groq ----
def groq_reply(messages):
    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": GROQ_MODEL,
            "messages": messages,
            "temperature": 0.8,
            "max_tokens": 300,
        },
        timeout=8,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def send_message(chat_id, text):
    requests.post(
        f"{TELEGRAM_API}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=8,
    )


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
    elif text.startswith("/clear"):
        save_history(chat_id, [])
        reply = "Okay, purani baatein bhool gayi! Fresh start karte hain 😊"
    else:
        history = get_history(chat_id)
        history.append({"role": "user", "content": text})
        try:
            reply = groq_reply(
                [{"role": "system", "content": SYSTEM_PROMPT}] + history[-12:]
            )
        except Exception:
            reply = "Arey, abhi thoda network issue hai, ek minute me phir se bolo na 🥺"
            history = history[:-1]
        history.append({"role": "assistant", "content": reply})
        save_history(chat_id, history)

    send_message(chat_id, reply)
    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def home():
    return "Luna bot is running 💜"
