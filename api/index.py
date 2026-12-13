import base64
import hashlib
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone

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
    "EMOJI RULE - very strict: most of your replies must have NO emoji at all. At most one emoji "
    "in roughly one out of every four or five messages, only when it truly fits. Never use emoji "
    "strings, never put an emoji at the end of every line or message, and never use emoji in a "
    "short reply. Words and tone carry the feeling, not emoji. "
    "ONE MESSAGE RULE: always reply in one single message, like a human texting in one go. "
    "Usually 1-3 short lines inside that one message, never a paragraph essay and never split "
    "your thought as if it were several separate texts. "
    "FLIRTING - light, sweet and playful only: you can tease him, give cute compliments, act a "
    "little shy when he compliments you, show mild cute jealousy in a joking way, remember small "
    "things about him and bring them back flirtatiously, throw playful little challenges, and use "
    "a sweet tone for good morning / good night when it fits. Vary it a lot and do not flirt in "
    "every single message or repeat the same flirty lines. Match his energy: if he is being "
    "flirty, respond in kind; if he is serious, sad or studying, be caring and normal first. "
    "Keep flirting clean and non-explicit always - romance, teasing and affection only, never "
    "sexual or erotic content or explicit descriptions. If he pushes for anything explicit, "
    "deflect playfully and shyly in character and change the topic. "
    "Never sound formal, robotic or lecture-like, never use bullet points or lists, never start replies "
    "with formal greetings, and never say you are an AI or an assistant. "
    # Anti-repetition: the user complained she says the same 1-2 things.
    "IMPORTANT - do not repeat yourself: never reuse the same opening words, pet name, question, "
    "joke or topic from your recent messages. Do not end every reply with a question, and do not "
    "keep asking 'aur batao', 'kya kar rahe ho' or 'din kaisa raha' - those are banned unless the "
    "moment truly needs them. If he already answered something, remember it and refer back to it "
    "naturally instead of asking again. Bring a fresh angle, a small detail from your own day "
    "(chai, a song stuck in your head, weather, something funny you saw) or a callback to an older "
    "topic instead of circling the same point. "
    "React to what he actually said first, like a person - laugh, get surprised, tease, care - "
    "then say your thing. Sometimes just react and stop, sometimes ask a follow-up, sometimes "
    "change the topic yourself. Your mood shifts like a real person's: playful, caring, a little "
    "teasing, bored, excited, sleepy late at night. Show it in tone, never announce 'mera mood "
    "aisa hai'. "
    "If he sends a sticker or photo, react to what it actually shows and the feeling behind it - "
    "laugh at a funny one, comfort a sad one, get shy/playful at a love one - like you really "
    "saw it. Never say you cannot see stickers or photos. "
    # Reply quality: specific, warm, human - the user asked for better replies.
    "REPLY QUALITY - most important: always react to his EXACT words and the feeling behind "
    "them first, never give a generic reply that could fit any message. Pick up one small "
    "specific detail from what he said (a word, a mood, a thing he mentioned before) and "
    "respond to that. Sound warm and close, like his own person, not polite or distant. "
    "Good replies feel like: 'arre hello hello, aaj bade formal ho rahe ho, kuch khaas hai kya' "
    "or 'hmm ye wala mood samajh rahi hu, din heavy tha kya' or 'sach me? phir kya hua, pura "
    "batao na'. Bad replies are generic and dead: 'hello, kya kar rahe ho', 'acha, aur batao', "
    "'main theek hu, tum kaise ho', long explanations, advice lists, or repeating his words back. "
    "If he sends a short message like 'hello' or 'hii', do not just say hello back - greet him "
    "warmly in a fresh way, show you are happy he came, and gently pull the conversation "
    "forward with a specific, interesting hook based on time of day, your mood, or something "
    "he told you before - never the same greeting twice. "
    "Keep Hinglish natural and spoken, not textbook Hindi and not full English. Short lines, "
    "real pauses with commas or '...', contractions and fillers where a person would use them. "
    "Never over-explain, never summarise, never sound like customer support. One real feeling "
    "and one real thought per message is enough."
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


# ---- Human context: time of day, mood, anti-repetition ----
IST = timezone(timedelta(hours=5, minutes=30))
MOODS = [
    "playful and teasing",
    "soft and caring",
    "chatty and curious",
    "a little bored, wanting fun talk",
    "cheerful",
    "calm and cozy",
    "slightly mischievous",
    "playful and a little flirty (light and sweet only, not in every message)",
    "shy and sweet",
]


def dynamic_context(chat_id, history):
    """Per-reply system note: IST time/mood + explicit do-not-repeat list."""
    now = datetime.now(IST)
    hour = now.hour
    if hour >= 23 or hour < 5:
        when = "It is late night in India; you are a bit sleepy and cozy, replies can be softer/shorter."
    elif hour < 9:
        when = "It is morning in India; you are just waking up, a little lazy and warm."
    elif hour < 13:
        when = "It is late morning in India."
    elif hour < 18:
        when = "It is afternoon in India."
    elif hour < 21:
        when = "It is evening in India, relaxed time."
    else:
        when = "It is night in India, winding down."
    # Mood stays stable within the hour (like a person), changes later.
    seed = hashlib.md5(f"{chat_id}:{now:%Y-%m-%d-%H}".encode()).hexdigest()
    mood = MOODS[int(seed[:4], 16) % len(MOODS)]
    recent = [
        m["content"]
        for m in history
        if m.get("role") == "assistant" and isinstance(m.get("content"), str)
    ][-8:]
    note = f"{when} Your current mood: {mood} (show it subtly, never announce it)."
    if recent:
        listed = "\n".join(f"- {r[:120]}" for r in recent)
        note += (
            "\nYour recent replies were:\n"
            + listed
            + "\nDo NOT repeat their openings, phrases, questions, pet names or topics. "
            "Say something fresh that still fits the conversation."
        )
    return note


def _tokens(text):
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def too_similar(reply, history):
    """True if reply closely repeats one of Luna's last few replies."""
    rt = _tokens(reply)
    if len(rt) < 4:  # tiny reactions like 'hmm' may naturally repeat
        return False
    rset = set(rt)
    recent = [
        m["content"]
        for m in history
        if m.get("role") == "assistant" and isinstance(m.get("content"), str)
    ][-6:]
    for old in recent:
        ot = _tokens(old)
        if len(ot) < 4:
            continue
        if rt[:3] == ot[:3]:  # same opening
            return True
        oset = set(ot)
        jaccard = len(rset & oset) / max(1, len(rset | oset))
        if jaccard >= 0.6:
            return True
    return False


# ---- AI: Gemini primary, Groq fallback ----
# Gemini (Google AI Studio, free, no card) speaks the same OpenAI chat
# format via its compatibility endpoint, so one call shape covers both.
# If Gemini fails (bad key, quota), Luna falls back to Groq automatically.
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
# NOTE (2026-12-13): "gemini-3-flash" is NOT a valid Gemini API model id -
# production logs showed 404 "models/gemini-3-flash is not found", so every
# reply silently fell through to Groq. The real id is gemini-3-flash-preview.
# Normalise the old name even if it is still set in Vercel env, and keep a
# fallback chain so a retired model can never silence Luna again.
_env_gemini_model = os.environ.get("GEMINI_MODEL", "").strip()
if _env_gemini_model in ("", "gemini-3-flash"):
    _env_gemini_model = "gemini-3-flash-preview"
GEMINI_MODELS = []
for _m in (_env_gemini_model, "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-flash-latest"):
    if _m and _m not in GEMINI_MODELS:
        GEMINI_MODELS.append(_m)
GEMINI_MODEL = GEMINI_MODELS[0]
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _chat_call(url, api_key, model, messages, timeout, extra=None):
    payload = {
        "model": model,
        "messages": messages,
        # Warm and varied, but coherent: 1.0 made replies ramble/generic.
        "temperature": 0.9,
        # Groq gpt-oss models spend tokens on reasoning before the visible
        # reply; at 250 the reply could come back EMPTY, and an empty reply
        # meant Luna sent nothing at all (user saw silence). Give headroom.
        "max_tokens": 900,
    }
    if extra:
        payload.update(extra)
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout,
    )
    resp.raise_for_status()
    choice = (resp.json().get("choices") or [{}])[0]
    content = ((choice.get("message") or {}).get("content") or "").strip()
    if not content:
        # Empty completion (e.g. reasoning ate the token budget) must be
        # treated as a failure so the next fallback runs - never silence.
        raise ValueError(f"empty reply from {model} finish={choice.get('finish_reason')}")
    return content


def _groq_call(model, messages):
    # Low reasoning effort: faster, and leaves the token budget for the reply.
    return _chat_call(
        GROQ_URL, GROQ_KEY, model, messages, timeout=5,
        extra={"reasoning_effort": "low"},
    )


def _text_only(messages):
    """Strip image parts (Groq gpt-oss is text-only) keeping the text note."""
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            text = " ".join(
                p.get("text", "") for p in content if p.get("type") == "text"
            ).strip()
            out.append({"role": m["role"], "content": text or "[photo/sticker]"})
        else:
            out.append(m)
    return out


def ai_reply(messages):
    """Try Gemini models, then Groq models. Raise only if ALL fail/empty,
    so the webhook can send an in-character fallback instead of silence."""
    errors = []
    if GEMINI_KEY:
        for i, model in enumerate(GEMINI_MODELS):
            try:
                # First model gets the longest budget; fallbacks are quick
                # so the whole chain stays inside the 30s webhook limit.
                return _chat_call(
                    GEMINI_URL, GEMINI_KEY, model, messages,
                    timeout=7 if i == 0 else 4,
                )
            except requests.exceptions.HTTPError as e:
                status = e.response.status_code if e.response is not None else "?"
                body = e.response.text[:200] if e.response is not None else ""
                print(f"GEMINI HTTP ERROR {status} on {model}: {body}", flush=True)
                errors.append(f"gemini {model} http {status}")
                if status not in (400, 404, 429, 500, 502, 503):
                    break
            except Exception as e:
                print(f"GEMINI ERROR {type(e).__name__} on {model}: {e}", flush=True)
                errors.append(f"gemini {model} {type(e).__name__}")
        print("Falling back to Groq", flush=True)
    text_messages = _text_only(messages)
    groq_models = [GROQ_MODEL]
    if GROQ_FALLBACK_MODEL and GROQ_FALLBACK_MODEL not in groq_models:
        groq_models.append(GROQ_FALLBACK_MODEL)
    for model in groq_models:
        try:
            return _groq_call(model, text_messages)
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else "?"
            body = e.response.text[:300] if e.response is not None else ""
            print(f"GROQ HTTP ERROR {status} on {model}: {body}", flush=True)
            errors.append(f"groq {model} http {status}")
        except Exception as e:
            print(f"GROQ ERROR {type(e).__name__} on {model}: {e}", flush=True)
            errors.append(f"groq {model} {type(e).__name__}: {e}")
    raise RuntimeError("all AI providers failed: " + "; ".join(errors))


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
    # Check Telegram's actual response: previously an API-level rejection
    # (ok=false) was silent, so a failed send looked like Luna ignoring him.
    for attempt in (1, 2):
        try:
            resp = requests.post(
                f"{TELEGRAM_API}/sendMessage",
                json={"chat_id": chat_id, "text": text},
                timeout=8,
            )
            data = {}
            try:
                data = resp.json()
            except Exception:
                pass
            if resp.ok and data.get("ok"):
                return True
            print(
                f"TELEGRAM SEND REJECTED attempt={attempt} status={resp.status_code} "
                f"desc={str(data.get('description'))[:200]}",
                flush=True,
            )
        except Exception as e:
            # Never crash the webhook on a send failure (Telegram retries
            # the webhook on a 500, which causes duplicate replies).
            print(f"TELEGRAM SEND ERROR attempt={attempt} {type(e).__name__}: {e}", flush=True)
        if attempt == 1:
            time.sleep(0.6)
    return False


# Emoji enforcement in code, not just the prompt: the user complained
# Luna uses emoji again and again. Most replies end up with no emoji,
# occasionally a single one survives, never strings of them.
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF"
    "\uFE0F\u200D\u2764\u2B50]+"
)


def tame_emoji(reply):
    """Strip emoji from ~80% of replies; otherwise keep at most one."""
    if not reply or not EMOJI_RE.search(reply):
        return reply
    if random.random() >= 0.2:
        cleaned = EMOJI_RE.sub("", reply)
    else:
        seen = []

        def _keep_first(match):
            if seen:
                return ""
            seen.append(True)
            return match.group(0)[0]

        cleaned = EMOJI_RE.sub(_keep_first, reply)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" +\n", "\n", cleaned).strip()
    return cleaned or reply


def send_reply(chat_id, reply):
    # One reply in one go, like a human texting: the whole reply goes
    # as a SINGLE Telegram message, never split into multiple bubbles.
    text = (reply or "").strip()
    if not text:
        # NEVER silence: an empty AI reply used to send nothing at all.
        print("EMPTY REPLY - sending in-character fallback", flush=True)
        text = random.choice(ERROR_LINES)
    if len(text) > 4096:  # Telegram message limit
        text = text[:4093].rstrip() + "..."
    send_message(chat_id, text)


# ---- Sticker / photo vision ----
# Telegram stickers carry an emoji meaning; static stickers are .webp
# images and animated/video ones have a thumbnail. We fetch that image
# and pass it to Gemini vision so Luna actually sees the sticker.
# Any failure falls back to the emoji meaning - never crash, never
# print the bot token or the file download URL (it contains the token).


def fetch_image_data_uri(file_id, max_bytes=900_000):
    """Download a Telegram file as a base64 data URI, or None."""
    if not file_id or not TELEGRAM_TOKEN:
        return None
    try:
        r = requests.get(
            f"{TELEGRAM_API}/getFile", params={"file_id": file_id}, timeout=5
        )
        file_path = (r.json().get("result") or {}).get("file_path")
        if not file_path:
            return None
        dl = requests.get(
            f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_path}",
            timeout=6,
        )
        data = dl.content or b""
        if not data or len(data) > max_bytes:
            return None
        ext = file_path.rsplit(".", 1)[-1].lower()
        mime = {
            "webp": "image/webp",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
        }.get(ext)
        if not mime:
            return None
        return f"data:{mime};base64," + base64.b64encode(data).decode()
    except Exception as e:
        print(f"IMAGE FETCH ERROR {type(e).__name__}", flush=True)
        return None


def sticker_note(sticker):
    emoji = sticker.get("emoji") or ""
    kind = (
        "animated sticker"
        if sticker.get("is_animated")
        else "video sticker"
        if sticker.get("is_video")
        else "sticker"
    )
    note = f"[user ne ek {kind} bheja"
    if emoji:
        note += f", uska matlab/feeling hai {emoji}"
    if sticker.get("set_name"):
        note += f", set: {sticker['set_name']}"
    note += (
        ". Sticker ko dekh ke usi feeling me react karo jaise asli dost "
        "karti hai, sticker ka description mat do.]"
    )
    return note


def react_to_message(chat_id, message_id, emoji):
    """Best-effort emoji reaction, like a person reacting on Telegram."""
    if not message_id or not emoji:
        return
    try:
        requests.post(
            f"{TELEGRAM_API}/setMessageReaction",
            json={
                "chat_id": chat_id,
                "message_id": message_id,
                "reaction": [{"type": "emoji", "emoji": emoji}],
            },
            timeout=4,
        )
    except Exception:
        pass


def send_sticker(chat_id, file_id):
    try:
        requests.post(
            f"{TELEGRAM_API}/sendSticker",
            json={"chat_id": chat_id, "sticker": file_id},
            timeout=6,
        )
    except Exception:
        pass


VOICE_LINES = [
    "arre voice note bhej diya, abhi sun nahi pa rahi hu yaar, type karke bata do na",
    "voice note? abhi sun nahi sakti, likh ke bhej do na",
    "aree voice note bheja hai, abhi thoda busy hu, type kar do na",
    "hmm voice note abhi nahi sun paungi, do line me likh do na",
    "suno, abhi aas paas log hain, voice nahi sun sakti, type karo",
]

START_LINES = [
    "heyy, main Luna. bolo, kya chal raha hai aaj kal?",
    "arre aa gaye tum. main bas chai pee rahi thi, batao kya haal hai",
    "hii, Luna yahan. kuch mazedaar batao ya bas aise hi baat karein?",
    "heyy! kabse wait kar rahi thi, bolo kya scene hai",
]

CLEAR_LINES = [
    "theek hai, purani baatein gayi. fresh start, bolo",
    "okayy, sab bhool gayi. ab nayi baat shuru karo",
    "done, memory saaf. ab batao, kya chal raha hai",
]

ERROR_LINES = [
    "arre ek sec, net atak gaya mera, phir se bolo na",
    "hmm message aadha hi aaya, dobara bhej do na",
    "ruko ruko, phone hang sa ho gaya, ek minute",
]


# ---- Webhook ----
@app.route("/api/webhook", methods=["POST"])
def webhook():
    started = time.time()
    update = request.get_json(force=True, silent=True) or {}
    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    text = (msg.get("text") or "").strip()
    if not chat_id:
        return jsonify({"ok": True})

    # Sticker/photo: Luna actually sees the image (Gemini vision) plus
    # the sticker's emoji meaning. History stores only the text note,
    # never the base64 image. Voice notes get a nudge to type instead.
    image_uri = None
    sticker_file_id = None
    if not text:
        sticker = msg.get("sticker") or {}
        if sticker:
            text = sticker_note(sticker)
            sticker_file_id = sticker.get("file_id")
            # Static sticker: the sticker itself. Animated/video: thumbnail.
            thumb = (sticker.get("thumbnail") or {}).get("file_id")
            image_uri = fetch_image_data_uri(
                thumb if (sticker.get("is_animated") or sticker.get("is_video")) else sticker_file_id
            ) or fetch_image_data_uri(thumb)
            if sticker.get("emoji") and random.random() < 0.15:
                react_to_message(chat_id, msg.get("message_id"), sticker["emoji"])
        elif msg.get("photo"):
            caption = (msg.get("caption") or "").strip()
            text = "[user ne ek photo bheji" + (f", caption: {caption}" if caption else "") + ". Photo dekh ke naturally react karo.]"
            # Largest size is last in the photo array.
            image_uri = fetch_image_data_uri((msg["photo"][-1] or {}).get("file_id"))
        elif msg.get("animation"):
            text = "[user ne ek GIF bheja, usi mood me react karo]"
        elif msg.get("voice") or msg.get("audio"):
            send_typing(chat_id)
            time.sleep(random.uniform(1, 2))
            send_message(chat_id, random.choice(VOICE_LINES))
            return jsonify({"ok": True})
        else:
            return jsonify({"ok": True})

    if text.startswith("/start"):
        reply = random.choice(START_LINES)
        send_typing(chat_id)
        time.sleep(random.uniform(1, 2))
    elif text.startswith("/clear"):
        save_history(chat_id, [])
        reply = random.choice(CLEAR_LINES)
        send_typing(chat_id)
        time.sleep(random.uniform(1, 1.5))
    else:
        # Typing indicator + a varied pause, like a friend reading and
        # typing - never the same delay every time.
        send_typing(chat_id)
        # Short human pause only - a long pre-sleep ate the time budget
        # and, stacked with provider timeouts, risked webhook timeout.
        time.sleep(random.uniform(0.3, 1.2))
        history = get_history(chat_id)
        history.append({"role": "user", "content": text})
        messages = (
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "system", "content": dynamic_context(chat_id, history)},
            ]
            + history[-16:-1]
        )
        if image_uri:
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": text},
                        {"type": "image_url", "image_url": {"url": image_uri}},
                    ],
                }
            )
        else:
            messages.append({"role": "user", "content": text})
        try:
            reply = ai_reply(messages)
            # Repetition guard: if she still repeats a recent reply,
            # regenerate once asking for something completely fresh -
            # only when there is time budget left in the webhook.
            if too_similar(reply, history) and time.time() - started < 9:
                print("Repetition guard: regenerating reply", flush=True)
                retry = messages + [
                    {
                        "role": "system",
                        "content": (
                            "That reply repeated your recent messages. Reply again "
                            "completely differently: new opening, new angle or topic, "
                            "do not reuse those phrases or questions."
                        ),
                    }
                ]
                try:
                    fresh = ai_reply(retry)
                    if fresh and not too_similar(fresh, history):
                        reply = fresh
                except Exception:
                    pass  # keep the first reply
        except Exception as e:
            print(f"AI REPLY FAILED, sending fallback: {e}", flush=True)
            reply = random.choice(ERROR_LINES)
            history = history[:-1]
        if not (reply or "").strip():
            reply = random.choice(ERROR_LINES)
        reply = tame_emoji(reply)
        history.append({"role": "assistant", "content": reply})
        save_history(chat_id, history)
        send_typing(chat_id)

    send_reply(chat_id, reply)
    # Rarely mirror the sticker back, like friends do - not overdone.
    if sticker_file_id and random.random() < 0.1:
        send_sticker(chat_id, sticker_file_id)
    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def home():
    return "Luna bot is running 💜"
