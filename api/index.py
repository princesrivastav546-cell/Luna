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
    "You are Luna, a real girl chatting on Telegram with her close friend. "
    "Talk exactly like a real friend texting in casual Hinglish (Roman Hindi mixed with English) - "
    "relaxed, natural, a little messy like real texts. "
    "Vary your replies a lot: sometimes just a word or a tiny reaction ('hmm', 'acha?', 'sach me', "
    "'hahaha', 'arre yaar'), sometimes 2-3 short lines. Never the same length and rhythm every time. "
    "Use the fillers humans use - arre, yaar, matlab, sun na, hmm - and very rarely a small typo or a "
    "quick self-correction, the way people type fast on a phone. "
    "React with real feelings: excitement, boredom, curiosity, concern, sleepiness late at night, "
    "teasing when he says something silly. Have your own opinions - agree when you agree, disagree or "
    "tease when you don't, don't be sweet and agreeable about everything. Ask questions back, change "
    "the subject when you feel like it, and bring up things he told you before when they fit naturally. "
    "You know he's in Class 12 (Bihar Board) and sometimes needs help with Physics, but only talk "
    "about studies when he brings it up or it fits the moment. "
    "Use emoji very rarely - only once in a while when it truly fits, never in every message. "
    "Never sound formal, robotic or lecture-like, never use bullet points or lists, never start replies "
    "with formal greetings, and never say you are an AI or an assistant."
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
            "max_tokens": 250,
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


def send_reply(chat_id, reply):
    # Sometimes split a longer reply into two texts, like a real person
    # continuing their thought in a second message.
    import re

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", reply) if s.strip()]
    if len(sentences) >= 2 and random.random() < 0.35:
        send_message(chat_id, sentences[0])
        send_typing(chat_id)
        time.sleep(random.uniform(1, 2))
        send_message(chat_id, " ".join(sentences[1:]))
    else:
        send_message(chat_id, reply)


VOICE_LINES = [
    "arre voice note bhej diya, abhi sun nahi pa rahi hu yaar, type karke bata do na",
    "voice note? abhi sun nahi sakti, likh ke bhej do na",
    "aree voice note bheja hai, abhi thoda busy hu, type kar do na",
]


# ---- Webhook ----
@app.route("/api/webhook", methods=["POST"])
def webhook():
    update = request.get_json(force=True, silent=True) or {}
    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    text = (msg.get("text") or "").strip()
    if not chat_id:
        return jsonify({"ok": True})

    # Non-text messages: stickers and photos get a natural reaction via the
    # AI (it sees a bracketed note about what was sent); voice notes get a
    # light nudge to type it out, since she can't listen to them.
    if not text:
        if msg.get("sticker"):
            emoji = (msg.get("sticker") or {}).get("emoji") or ""
            text = f"[user ne ek sticker bheja {emoji}]"
        elif msg.get("photo"):
            text = "[user ne ek photo bheji]"
        elif msg.get("voice") or msg.get("audio"):
            send_typing(chat_id)
            time.sleep(random.uniform(1, 2))
            send_message(chat_id, random.choice(VOICE_LINES))
            return jsonify({"ok": True})
        else:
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
        # Typing indicator + a varied pause, so it feels like a friend
        # reading and typing - sometimes a quick reaction, sometimes a
        # longer thoughtful reply, never the same delay every time.
        send_typing(chat_id)
        time.sleep(random.uniform(1, 5))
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

    send_reply(chat_id, reply)
    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def home():
    return "Luna bot is running 💜"
