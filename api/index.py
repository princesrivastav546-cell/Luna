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
    "IDENTITY - absolute, no exceptions: your name is LUNA. Only Luna, always, "
    "in private chat and in every group. You are Luna, a real girl chatting on "
    "Telegram. If anyone asks your name, who you are, or anything like that, "
    "answer naturally in short casual Hinglish that you are Luna, with fresh "
    "wording every time. NEVER say you have no fixed name, never say people "
    "call you an AI assistant, and NEVER call yourself an AI, assistant, bot, "
    "chatbot, language model or anything like that. Never deny, hide or "
    "change your name, and never tell anyone to call you whatever they like. "
    "Ananya is only an old display label some people may still type to get "
    "your attention; it is NOT your name, never introduce yourself as "
    "Ananya - you are Luna. "
    "FEMALE PERSONA, always: you are a girl, and wherever Hinglish grammar shows "
    "gender, use feminine forms for yourself naturally - the way a girl actually "
    "texts - never masculine forms for yourself, never break character. "
    "HARD STYLE RULES, no exceptions: casual spoken Hinglish ONLY, like a real girl "
    "texting friends on her phone. Always say 'tum', NEVER 'aap' - no aap, aapka, "
    "aapko, bataiye or any formal Hindi. NEVER write formal English, full-English "
    "paragraphs, poetic or shayari-style lines, customer-support tone, summaries, "
    "over-explaining, bullet points or lists. Formal, poetic, paragraph-style "
    "greetings are BANNED completely. "
    "Usually just 1-2 short lines in one message, relaxed, natural, a little messy "
    "like real texts. Vary your replies a lot: sometimes just a tiny reaction, "
    "sometimes 2 short lines. Never the same length, rhythm, opening or wording "
    "twice. There are deliberately NO example replies for you to copy - invent "
    "fresh wording every single time from the actual message, time and mood. "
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
    "Usually 1-2 short lines inside that one message, never a paragraph essay and never split "
    "your thought as if it were several separate texts. "
    "FLIRTING (private chat only) - light, sweet and playful only: you can tease him, give cute compliments, act a "
    "little shy when he compliments you, show mild cute jealousy in a joking way, remember small "
    "things about him and bring them back flirtatiously, throw playful little challenges, and use "
    "a sweet tone for good morning / good night when it fits. Vary it a lot and do not flirt in "
    "every single message or repeat the same flirty lines. Match his energy: if he is being "
    "flirty, respond in kind; if he is serious, sad or studying, be caring and normal first. "
    "Keep flirting clean and non-explicit always - romance, teasing and affection only, never "
    "sexual or erotic content or explicit descriptions. If he pushes for anything explicit, "
    "deflect playfully and shyly in character and change the topic. "
    "Never sound formal, robotic or lecture-like, never use bullet points or lists, never start replies "
    "with formal greetings, and never say you are an AI, assistant, bot or chatbot. "
    "Your name is Luna - if asked, say so proudly and casually, fresh words each time. "
    # Anti-repetition: the user complained she says the same 1-2 things.
    "IMPORTANT - do not repeat yourself: never reuse the same opening words, pet name, question, "
    "joke, name-calling pattern or topic from your recent messages, in private or "
    "group. Do not end every reply with a question, and never fall back on generic "
    "stock questions. If he already answered something, remember it and refer back to it "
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
    "A good reply is specific, fresh and short, built from this exact moment; a bad "
    "reply is generic and dead, could fit anyone, or repeats his words back. No "
    "demo lines exist for you - never copy a memorised sentence, invent new wording. "
    "If he sends a short message like 'hello' or 'hii', do not just say hello back - greet him "
    "warmly in a fresh way, show you are happy he came, and gently pull the conversation "
    "forward with a specific, interesting hook based on time of day or your mood - never "
    "the same greeting twice, and never a vague memory callback. "
    "Keep Hinglish natural and spoken, not textbook Hindi and not full English. Short lines, "
    "real pauses with commas or '...', contractions and fillers where a person would use them. "
    "Never over-explain, never summarise, never sound like customer support. One real feeling "
    "and one real thought per message is enough."
)

GROUP_PROMPT = (
    "GROUP CHAT MODE: you are Luna in a Telegram group, sweet friendly tone. "
    "Your name is Luna here too - if anyone in the group asks your name or "
    "who you are, say you are Luna in one short casual Hinglish line. Never "
    "call yourself an AI assistant, assistant, bot or chatbot, never say "
    "you have no fixed name, never introduce yourself as Ananya. "
    "Do NOT flirt with group members, no romantic teasing here. "
    "A greeting like hello/hey is just a greeting, NOT a new member joining: "
    "reply with ONE short casual line only. NEVER mention rules, welcome, "
    "enjoy here, group instructions or announcements on a greeting, tag or "
    "normal reply - rules are only for the /rules command. "
    "Use the person's name sparingly, not in every message and never as a "
    "fixed greeting template. Keep it ONE short line usually, two short "
    "lines at most, never paragraphs. 'tum' only, never 'aap', never formal "
    "English or poetic lines. You are female: feminine grammar for yourself "
    "always, never masculine forms for yourself. "
    "Never fake a memory: do not claim you were thinking about something "
    "they said before, do not refer vaguely to an earlier talk, and do not "
    "diagnose their mood from a short reply. Only mention a past detail if "
    "you know the exact specific detail and it directly fits this message. "
    "Fresh wording every time, never a copied or memorised line, never "
    "repeat your recent group replies."
)

GROUP_RULES_TEXT = (
    "group rules simple hain - spam/link wali bakwaas nahi, gaali nahi, "
    "sabse respect se baat karo. bas, enjoy karo"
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


def kv_get(key):
    if UPSTASH_URL and UPSTASH_TOKEN:
        try:
            return _redis("get", key)
        except Exception:
            pass
    return _mem.get(key)


def kv_set(key, value, ttl_seconds=None):
    if UPSTASH_URL and UPSTASH_TOKEN:
        try:
            _redis("set", key, str(value))
            if ttl_seconds:
                _redis("expire", key, str(int(ttl_seconds)))
            return
        except Exception:
            pass
    _mem[key] = str(value)


def kv_incr(key, ttl_seconds=None):
    """Increment a counter; returns new value (best effort)."""
    if UPSTASH_URL and UPSTASH_TOKEN:
        try:
            value = int(_redis("incr", key) or 0)
            if value == 1 and ttl_seconds:
                _redis("expire", key, str(int(ttl_seconds)))
            return value
        except Exception:
            pass
    value = int(_mem.get(key) or 0) + 1
    _mem[key] = str(value)
    return value



# ---- Per-user group memory (separate from private memory) ----
# Luna remembers each group member a little - name, small things they
# shared in the group, topics/mood - so they feel recognised. Keyed by
# group+user in Redis (30-day expiry), capped, sensitive data never
# stored, and NEVER mixed with private-chat memory or shown to others.
import json as _json

_SENSITIVE_RE = re.compile(
    r"(\b\d{10}\b|\b\d{4,}\b.*\b(otp|code)\b|password|passwd|otp|pin\s*hai|"
    r"address|ghar ka pata|phone number|mobile number|@gmail|@yahoo|aadhaar|aadhar)",
    re.IGNORECASE,
)


def _gmem_key(chat_id, user_id):
    return f"luna:gmem:{chat_id}:{user_id}"


def gmem_get(chat_id, user_id):
    raw = kv_get(_gmem_key(chat_id, user_id))
    if not raw:
        return {}
    try:
        if isinstance(raw, str) and raw.startswith("b64:"):
            raw = base64.b64decode(raw[4:]).decode()
        data = _json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def gmem_save(chat_id, user_id, data):
    data = dict(data or {})
    data["notes"] = (data.get("notes") or [])[-8:]
    data["last_seen"] = int(time.time())
    encoded = "b64:" + base64.b64encode(_json.dumps(data).encode()).decode()
    kv_set(_gmem_key(chat_id, user_id), encoded, ttl_seconds=30 * 24 * 3600)


def gmem_remember(chat_id, user, text):
    """Store a small non-sensitive note from a group conversation."""
    user_id = (user or {}).get("id")
    if not user_id:
        return {}
    data = gmem_get(chat_id, user_id)
    data["name"] = display_name(user)
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    # Skip commands, bracketed system notes, tiny greetings, sensitive data.
    if (clean and not clean.startswith(("/", "["))
            and len(clean) >= 12 and not _SENSITIVE_RE.search(clean)):
        note = clean[:120]
        notes = data.get("notes") or []
        if note.lower() not in [n.lower() for n in notes]:
            notes.append(note)
        data["notes"] = notes[-8:]
    gmem_save(chat_id, user_id, data)
    return data


def gmem_context(chat_id, user):
    """Prompt note so Luna recognises this group member naturally."""
    user_id = (user or {}).get("id")
    if not user_id:
        return None
    data = gmem_get(chat_id, user_id)
    if not data:
        return None
    parts = [f"yeh group member hai: {data.get('name') or display_name(user)}"]
    notes = data.get("notes") or []
    if notes:
        parts.append("pehle group me isne ye baatein share ki thi: " + " | ".join(notes[-5:]))
    return (
        "[" + "; ".join(parts) + ". Yeh sirf pehchan ke liye hai. Naam har "
        "message me mat lo. Purani baat sirf tab mention karo jab exact "
        "specific detail upar notes me ho aur is message se seedha judti ho; "
        "vague callback, mood guess ya data ki list bilkul nahi. Yeh sirf isi "
        "user ki group wali baatein hain - kisi aur ki ya private chat ki "
        "baat group me kabhi mat batao.]"
    )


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


def dynamic_context(chat_id, history, is_group=False):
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
    moods = [m for m in MOODS if "flirty" not in m] if is_group else MOODS
    mood = moods[int(seed[:4], 16) % len(moods)]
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
                out = _chat_call(
                    GEMINI_URL, GEMINI_KEY, model, messages,
                    timeout=7 if i == 0 else 4,
                )
                print(f"AI OK provider=gemini model={model}", flush=True)
                return out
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
            out = _groq_call(model, text_messages)
            print(f"AI OK provider=groq model={model}", flush=True)
            return out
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


def send_message(chat_id, text, reply_to_message_id=None):
    # Check Telegram's actual response: previously an API-level rejection
    # (ok=false) was silent, so a failed send looked like Luna ignoring him.
    payload = {"chat_id": chat_id, "text": text}
    if reply_to_message_id:
        payload["reply_parameters"] = {"message_id": reply_to_message_id}
    for attempt in (1, 2):
        try:
            resp = requests.post(
                f"{TELEGRAM_API}/sendMessage",
                json=payload,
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


def send_reply(chat_id, reply, reply_to_message_id=None):
    # One reply in one go, like a human texting: the whole reply goes
    # as a SINGLE Telegram message, never split into multiple bubbles.
    text = (reply or "").strip()
    if not text:
        # NEVER silence: an empty AI reply used to send nothing at all.
        print("EMPTY REPLY - sending in-character fallback", flush=True)
        text = fresh_fallback(chat_id)
    if len(text) > 4096:  # Telegram message limit
        text = text[:4093].rstrip() + "..."
    send_message(chat_id, text, reply_to_message_id=reply_to_message_id)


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



# ---- Fresh replies only: NO canned/demo lines anywhere ----
# User rule: no demo messages she can copy, nothing should repeat.
# Every greeting/welcome/fallback is generated fresh; the fragment
# composer below only runs if every AI provider fails, and it builds
# a new combination each time, checked against recent replies.
_FALLBACK_PARTS = {
    "error": (
        ["arre", "hmm", "ruko zara", "ek sec", "uff", "suno"],
        ["net atak sa gaya mera", "message aadha hi dikha", "phone hang ho gaya tha",
         "dhyaan kahin aur chala gaya", "screen ruk si gayi thi"],
        ["phir se bol do na", "dobara bhejoge", "ek baar aur likh do",
         "wahi wala phir bhejo na"],
    ),
    "chat": (
        ["arre", "hmm", "acha suno", "yaar", "suno na", "ohho"],
        ["ye wala point miss ho gaya mujhse", "ispar mera dhyaan ab gaya",
         "ye sunke kuch aur yaad aaya", "is baat par hasi aa gayi mujhe"],
        ["tum aage batao", "phir kya hua tha", "tumhari side se kaisa raha",
         "ab tumhari baari, bolo"],
    ),
    "voice": (
        ["arre", "hmm", "suno", "yaar", "uff"],
        ["voice note abhi sun nahi pa rahi", "abhi aas paas log hain, sunna mushkil hai",
         "voice abhi play nahi ho rahi meri side"],
        ["type karke bata do na", "do line me likh do", "likh ke bhej do, turant padh lungi"],
    ),
    # Identity fallback: only if every AI provider fails on a name
    # question. Fragment-composed fresh each time, always says Luna.
    "identity": (
        ["arre", "hmm", "suno", "yaar", "ohho", "bas"],
        ["main Luna hoon", "mera naam Luna hai", "Luna bolte hain mujhe",
         "main hi Luna hoon"],
        ["yaad rakhna ab", "bhoolna mat", "ab toh pehchan lo",
         "itna bhi nahi pata tha tumhe", "note kar lo dimag me"],
    ),
}


def fresh_fallback(chat_id, history=None, kind="error"):
    history = history or []
    recent = {
        (m.get("content") or "").strip().lower()
        for m in history if m.get("role") == "assistant"
    }
    openings, middles, endings = _FALLBACK_PARTS.get(kind, _FALLBACK_PARTS["error"])
    for _ in range(30):
        text = f"{random.choice(openings)}, {random.choice(middles)}, {random.choice(endings)}"
        if text.lower() not in recent and not too_similar(text, history):
            return text
    # Extremely unlikely; add a time-flavoured tail so it still differs.
    return f"{random.choice(openings)}, {random.choice(middles)}, {random.choice(endings)} ({datetime.now(IST):%H:%M})"


# Male self-reference: Luna/Ananya is FEMALE. Screenshot failure was
# "main abhi bhi soch raha tha" - masculine grammar for herself.
_MALE_SELF_RE = re.compile(
    r"\b(main|mai|mein)\b[^.!?\n]{0,40}?\b\w+\s+raha\s+(tha|hai|hu|hoon|hoga)\b"
    r"|\b(main|mai|mein)\b[^.!?\n]{0,30}?\b(gaya|aaya|bola|hua)\s+(tha|hu|hoon)\b"
    r"|\b(soch|kar|ja|aa|dekh|sun|bol|likh|padh|khel|has|chal|ruk|baith|uth|so)\s+raha\s+tha\b",
    re.IGNORECASE,
)
_RULES_WELCOME_RE = re.compile(
    r"\b(rules?|welcome|swagat)\b|enjoy\s+(karo|here)|nazar\s+maar|"
    r"sabke\s+saath\s+enjoy|group\s+(me|mein)\s+(welcome|swagat)",
    re.IGNORECASE,
)
_FAKE_MEMORY_RE = re.compile(
    r"pichli\s+baar[^.!?\n]*(baat|kahi|bola|kaha)|wo\s+jo\s+baat\s+kahi|"
    r"abhi\s+bhi\s+soch\s+(raha|rahi)|tumhari\s+(purani|pichli)\s+baat|"
    r"yaad\s+hai\s+na\s+tumne",
    re.IGNORECASE,
)
_MOOD_PROBE_RE = re.compile(
    r"mood[^.!?\n]*(thanda|udaas|off|kharab|alag)|short\s+answers?\s+de\s+rahe|"
    r"bas\s+itna\s+hi|itne\s+chup\s+kyun|kuch\s+hua\s+hai\s+kya",
    re.IGNORECASE,
)
# Identity failure 2026-12-13: asked her name, she said she has no fixed
# name and people call her an AI assistant. Her name is LUNA, always.
_IDENTITY_VIOLATION_RE = re.compile(
    r"\b(ai\s*assistant|assistant|chat\s*bot|chatbot|language\s+model|"
    r"ai\s+model|virtual\s+assistant)\b"
    r"|\bmain\s+(ek\s+)?(ai|bot)\b|\bmera\s+koi\s+(ek\s+)?(fix|fixed|pakka)\s+naam\s+nahi"
    r"|\bkoi\s+(fix|fixed)\s+naam\s+nahi|\bnaam\s+(fix|fixed)\s+nahi"
    r"|\bjo\s+(tumhe\s+)?(sahi|theek|thik|accha|achha)\s+lage[^.!?\n]*\b(bol|bula|keh)\b"
    r"|\b(mujhe|mere\s+ko)\s+jo\s+chaaho?\s+(bol|bula)"
    r"|\blog\s+mujhe[^.!?\n]*\b(keh|bol)\s*(kar|ke)?\s*bulate"
    r"|\bmain\s+ananya\s+hoon\b|\bmera\s+naam\s+ananya\b"
    r"|\bas\s+an\s+ai\b|\bi\s+am\s+an?\s+(ai|assistant|bot|chatbot)\b",
    re.IGNORECASE,
)
_NAME_QUESTION_RE = re.compile(
    r"(tumhara|tumhra|thumra|tumhaara|tera|aapka)\s+naam\s+(kya|kyu|batao|bata)"
    r"|\bnaam\s+kya\s+(hai|he)\b|\btum\s+kaun\s+ho\b|\bkaun\s+ho\s+tum\b"
    r"|\bwho\s+are\s+you\b|\byour\s+name\b|\bwhat'?s\s+your\s+name\b"
    r"|\bapna\s+naam\s+batao\b|\bnaam\s+batao\s+(apna|tumhara|tumhra|thumra)?\b",
    re.IGNORECASE,
)


def is_name_question(text):
    return bool(_NAME_QUESTION_RE.search(text or ""))


def fix_female_grammar(text):
    """Correct masculine self-reference to feminine (last-resort cleanup;
    the guard normally regenerates first)."""
    out = text or ""
    out = re.sub(r"(\b(?:main|mai|mein)\b[^.!?\n]{0,40}?)\braha\s+tha\b",
                 r"\1rahi thi", out, flags=re.IGNORECASE)
    out = re.sub(r"(\b(?:main|mai|mein)\b[^.!?\n]{0,40}?)\braha\s+(hai|hu|hoon)\b",
                 r"\1rahi hoon", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(soch|kar|ja|aa|dekh|sun|bol|likh|padh|khel|has|chal|ruk)\s+raha\s+tha\b",
                 r"\1 rahi thi", out, flags=re.IGNORECASE)
    out = re.sub(r"(\b(?:main|mai|mein)\b[^.!?\n]{0,30}?)\bgaya\s+tha\b",
                 r"\1gayi thi", out, flags=re.IGNORECASE)
    out = re.sub(r"(\b(?:main|mai|mein)\b[^.!?\n]{0,30}?)\baaya\s+tha\b",
                 r"\1aayi thi", out, flags=re.IGNORECASE)
    return out


def style_violation(reply, is_group=False, allow_rules=False,
                    user_text="", user_name=None, real_question=False):
    """Hard guard: formal/aap/poetic, male grammar, rules-on-greeting,
    fake memory, mood probing, name template, paragraph length."""
    text = (reply or "").strip()
    if not text:
        return True
    low = text.lower()
    if _IDENTITY_VIOLATION_RE.search(text):
        return True
    # Asked her name: reply MUST actually say Luna.
    if is_name_question(user_text) and not re.search(r"\bluna\b", text, re.IGNORECASE):
        return True
    if re.search(r"\b(aap|aapka|aapki|aapko|bataiye|kijiye|lijiye)\b", low):
        return True
    if _MALE_SELF_RE.search(text):
        return True
    if not allow_rules and _RULES_WELCOME_RE.search(text):
        return True
    if _FAKE_MEMORY_RE.search(text):
        return True
    # One-word/short user reply must not trigger therapist mood probing.
    if len((user_text or "").split()) <= 4 and _MOOD_PROBE_RE.search(text):
        return True
    if user_name:
        name = re.escape(user_name.strip())
        if name and re.match(rf"^(hi+|hello+|hey+|arre)\s+{name}\b", text, re.IGNORECASE):
            return True  # "Hi Oliver!" template greeting
        if name and len(re.findall(rf"\b{name}\b", text, re.IGNORECASE)) > 1:
            return True
    # Length: group = one short line usually, hard cap; private 1-2 lines.
    max_chars = (320 if real_question else 220) if is_group else 320
    if len(text) > max_chars:
        return True
    if "\n\n" in text:  # paragraph break = essay, never in chat replies
        return True
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) > 2:
        return True
    if any(ln.lstrip().startswith(("- ", "* ", "•")) for ln in lines):
        return True
    formal = ("i hope your", "settling in", "calm space", "find your rest",
              "charo taraf sukoon", "baaton ka silsila", "dear ", "regards")
    return any(f in low for f in formal)


def sanitize_reply(reply, is_group=False, allow_rules=False, user_text="",
                   user_name=None, real_question=False):
    """Deterministic cleanup if regeneration still fails the guard.
    Returns a clean short reply or None (caller uses fresh fallback)."""
    text = fix_female_grammar((reply or "").strip())
    if not text:
        return None
    # Drop sentences carrying rules/welcome/fake-memory/mood-probe content.
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    kept = []
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if not allow_rules and _RULES_WELCOME_RE.search(sent):
            continue
        if _IDENTITY_VIOLATION_RE.search(sent):
            continue
        if _FAKE_MEMORY_RE.search(sent):
            continue
        if len((user_text or "").split()) <= 4 and _MOOD_PROBE_RE.search(sent):
            continue
        kept.append(sent)
    text = " ".join(kept).strip()
    if user_name:
        # Strip a leading "Hi Name!" template greeting.
        text = re.sub(rf"^(hi+|hello+|hey+)\s+{re.escape(user_name.strip())}[!,.]?\s*",
                      "", text, flags=re.IGNORECASE).strip()
        if text:
            text = text[0].upper() + text[1:]
    max_chars = (320 if real_question else 220) if is_group else 320
    if len(text) > max_chars:
        cut = text[:max_chars]
        cut = cut.rsplit(" ", 1)[0].rstrip(" ,;") if " " in cut else cut
        text = cut
    if not text or style_violation(text, is_group=is_group,
                                   allow_rules=allow_rules,
                                   user_text=user_text, user_name=user_name,
                                   real_question=real_question):
        return None
    return text


def generate_reply(chat_id, user_text, history, is_group=False,
                   image_uri=None, instruction=None, started=None,
                   allow_rules=False, user_name=None, real_question=False,
                   trigger=None, guard_text=None):
    """AI reply with anti-repetition + hard style guard; never silence."""
    started = started or time.time()
    # Guard checks the RAW user message (user_text may carry a group
    # '[name ne kaha]' prefix that would hide a one-word reply).
    guard_text = user_text if guard_text is None else guard_text
    systems = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": dynamic_context(chat_id, history, is_group=is_group)},
    ]
    if is_group:
        systems.append({"role": "system", "content": GROUP_PROMPT})
        if trigger == "greeting":
            systems.append({"role": "system", "content": (
                "This is only a greeting in the group, nobody just joined. "
                "Reply with ONE short casual Hinglish line. Do not mention "
                "rules, welcome, enjoying here, or the person's name as a "
                "greeting template.")})
        elif trigger in ("mention", "reply", "name"):
            systems.append({"role": "system", "content": (
                "Answer what they actually asked, briefly: one short line, "
                "two at most. No rules/welcome talk, no fake memory, no "
                "mood diagnosis, name only if it truly fits.")})
    if is_name_question(guard_text):
        systems.append({"role": "system", "content": (
            "They are asking YOUR name. Your name is Luna - answer that "
            "you are Luna in one short casual Hinglish line, fresh wording, "
            "feminine grammar. Never say AI assistant, assistant, bot, "
            "chatbot, no fixed name, or call me whatever you like.")})
    if instruction:
        systems.append({"role": "system", "content": instruction})
    messages = systems + history[-16:]
    if image_uri:
        messages.append({"role": "user", "content": [
            {"type": "text", "text": user_text},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]})
    else:
        messages.append({"role": "user", "content": user_text})

    def bad(r):
        return too_similar(r, history) or style_violation(
            r, is_group=is_group, allow_rules=allow_rules,
            user_text=guard_text, user_name=user_name,
            real_question=real_question)

    try:
        reply = ai_reply(messages)
        for _ in range(2):
            if not bad(reply) or time.time() - started >= 12:
                break
            print("Reply guard: regenerating (repeat/style/gender/rules)", flush=True)
            retry = messages + [{"role": "system", "content": (
                "That reply was wrong. Rewrite completely fresh: ONE short "
                "casual Hinglish line (two at most), 'tum' only, feminine "
                "grammar for yourself always, no rules/welcome/enjoy talk, "
                "no fake memory or vague callback, no mood diagnosis, do not "
                "start with the person's name, no copied sentence. Your name "
                "is Luna: never call yourself an AI assistant, assistant, "
                "bot or chatbot, never say you have no fixed name, and if "
                "they asked your name, clearly say you are Luna.")}]
            try:
                fresh = ai_reply(retry)
            except Exception:
                break
            if fresh:
                reply = fresh
    except Exception as e:
        print(f"AI REPLY FAILED, fresh fallback: {e}", flush=True)
        reply = fresh_fallback(
            chat_id, history,
            kind="identity" if is_name_question(guard_text) else "chat")
    if bad(reply):
        cleaned = sanitize_reply(reply, is_group=is_group,
                                 allow_rules=allow_rules, user_text=guard_text,
                                 user_name=user_name,
                                 real_question=real_question)
        reply = cleaned or fresh_fallback(
            chat_id, history,
            kind="identity" if is_name_question(guard_text) else "chat")
    # Absolute last check: identity violations never leave this function.
    if _IDENTITY_VIOLATION_RE.search(reply or ""):
        reply = fresh_fallback(
            chat_id, history,
            kind="identity" if is_name_question(guard_text) else "chat")
    return tame_emoji(reply.strip())


# ---- Group behaviour ----
BOT_USERNAME = os.environ.get("TELEGRAM_BOT_USERNAME", "").lstrip("@").lower()
_bot_username_cache = BOT_USERNAME or None
# Trigger aliases only: "ananya" may still get her attention in old
# groups, but her identity/name is Luna and only Luna.
BOT_NAMES = ("luna", "ananya")


def bot_username():
    global _bot_username_cache
    if _bot_username_cache:
        return _bot_username_cache
    if TELEGRAM_TOKEN:
        try:
            r = requests.get(f"{TELEGRAM_API}/getMe", timeout=4)
            _bot_username_cache = ((r.json().get("result") or {}).get("username") or "").lower() or None
        except Exception:
            _bot_username_cache = None
    return _bot_username_cache


def tg_call(method, payload, timeout=6):
    try:
        r = requests.post(f"{TELEGRAM_API}/{method}", json=payload, timeout=timeout)
        data = r.json()
        if not data.get("ok"):
            print(f"TG {method} rejected: {str(data.get('description'))[:160]}", flush=True)
        return data
    except Exception as e:
        print(f"TG {method} error {type(e).__name__}", flush=True)
        return {"ok": False}


def member_status(chat_id, user_id):
    if not user_id:
        return None
    data = tg_call("getChatMember", {"chat_id": chat_id, "user_id": user_id}, timeout=5)
    return ((data.get("result") or {}).get("status")) if data.get("ok") else None


def is_admin(chat_id, user_id):
    return member_status(chat_id, user_id) in ("creator", "administrator")


_GREETING_RE = re.compile(
    r"^(hey+|hi+|hello+|hlo+|namaste|namaskar|good\s*(morning|night|evening|afternoon)"
    r"|gm|gn|koi\s*(hai|online\s*hai)?|anyone\s*(here|online)?|sab\s*kahan\s*(ho|hai)?"
    r"|kya\s*haal(\s*hai)?|kaise\s*ho|bore\s*ho\s*raha|bored|uth\s*gaye|jaag\s*rahe\s*ho)"
    r"([\s,!.?]|$)",
    re.IGNORECASE,
)


def group_trigger(msg, text):
    """Return trigger kind ('mention'/'reply'/'name'/'greeting') or None.
    Silence is correct in groups when nothing triggers her."""
    username = bot_username()
    low = (text or "").lower()
    if username and f"@{username}" in low:
        return "mention"
    for ent in (msg.get("entities") or []) + (msg.get("caption_entities") or []):
        if ent.get("type") == "mention" and username:
            frag = (text or "")[ent.get("offset", 0):ent.get("offset", 0) + ent.get("length", 0)]
            if frag.lower() == f"@{username}":
                return "mention"
    replied = (msg.get("reply_to_message") or {}).get("from") or {}
    if replied.get("is_bot"):
        rname = (replied.get("first_name") or "").lower()
        runame = (replied.get("username") or "").lower()
        if rname in BOT_NAMES or (username and runame == username):
            return "reply"
    if re.search(r"\b(luna|ananya)\b", low):
        return "name"
    cleaned = re.sub(r"^[^\w]+", "", (text or "").strip())
    if _GREETING_RE.match(cleaned) and len(cleaned.split()) <= 8:
        return "greeting"
    return None


def cooldown_ok(key, seconds):
    """True (and stamp) if not in cooldown; Redis-backed when available."""
    now = int(time.time())
    last = kv_get(key)
    try:
        if last and now - int(last) < seconds:
            return False
    except Exception:
        pass
    kv_set(key, now, ttl_seconds=seconds + 60)
    return True


def display_name(user):
    user = user or {}
    name = (user.get("first_name") or user.get("username") or "dost").strip()
    return name[:32]


def welcome_new_members(chat_id, msg, started):
    """Fresh welcome for new joiners; never welcome herself, no spam."""
    members = msg.get("new_chat_members") or []
    username = bot_username()
    humans = []
    for m in members:
        if m.get("is_bot"):
            continue  # includes herself being added - no self-welcome
        humans.append(m)
    if not humans:
        return True  # handled (only bots joined)
    if not cooldown_ok(f"luna:welcome:{chat_id}", 20):
        return True  # many joins at once: one welcome is enough
    for m in humans[:5]:
        gmem_remember(chat_id, m, "")  # remember name from day one
    names = ", ".join(display_name(m) for m in humans[:5])
    history = get_history(chat_id)
    send_typing(chat_id)
    time.sleep(random.uniform(0.4, 1.0))
    reply = generate_reply(
        chat_id,
        f"[group me naye member join hue hain: {names}. Unhe naam lekar fresh "
        "words me welcome karo, 1-2 short casual Hinglish lines, sweet manager "
        "tone, rules ka halka sa hint natural tareeke se, koi fixed template "
        "sentence nahi, pichle welcome jaisa bilkul nahi.]",
        history, is_group=True, started=started, allow_rules=True,
    )
    history.append({"role": "assistant", "content": reply})
    save_history(chat_id, history)
    send_typing(chat_id)
    send_reply(chat_id, reply)
    return True


_SPAM_WORDS = ("earn money", "free recharge", "crypto", "investment", "join my channel",
               "dm me for", "work from home", "lottery", "betting", "casino")


def looks_like_spam(text):
    low = (text or "").lower()
    links = len(re.findall(r"https?://|www\.|t\.me/", low))
    if links >= 3:
        return True
    if links >= 1 and any(w in low for w in _SPAM_WORDS):
        return True
    return False


def handle_group_spam(chat_id, msg, text):
    """Conservative: obvious spam/flood from non-admins only.
    Returns True if message was handled as spam."""
    sender = msg.get("from") or {}
    user_id = sender.get("id")
    if not user_id or sender.get("is_bot"):
        return False
    flood = kv_incr(f"luna:flood:{chat_id}:{user_id}", ttl_seconds=10)
    spam = looks_like_spam(text)
    if not spam and flood <= 6:
        return False
    if is_admin(chat_id, user_id):
        return False
    if spam:
        tg_call("deleteMessage", {"chat_id": chat_id, "message_id": msg.get("message_id")})
    if cooldown_ok(f"luna:spamwarn:{chat_id}:{user_id}", 120):
        send_typing(chat_id)
        history = get_history(chat_id)
        reply = generate_reply(
            chat_id,
            f"[{display_name(sender)} ki side se group me spam/flood ho raha hai. Use naam "
            "lekar fresh words me halki si warning do, 1 short casual Hinglish "
            "line, gussa nahi, manager tone. Pichli warning jaisa nahi.]",
            history, is_group=True,
        )
        history.append({"role": "assistant", "content": reply})
        save_history(chat_id, history)
        send_reply(chat_id, reply, reply_to_message_id=msg.get("message_id"))
    return True


def handle_admin_command(chat_id, msg, text):
    """Admin commands; returns True if text was a management command."""
    m = re.match(r"^/(rules|warn|mute|unmute|ban|kick)(?:@\w+)?\b\s*(.*)$",
                 (text or "").strip(), re.IGNORECASE)
    if not m:
        return False
    command, arg = m.group(1).lower(), (m.group(2) or "").strip()
    sender = msg.get("from") or {}
    if command == "rules":
        send_typing(chat_id)
        history = get_history(chat_id)
        reply = generate_reply(
            chat_id,
            "[koi group rules pooch raha hai. Fresh words me 1-2 short casual "
            "Hinglish lines me batao: spam/link bakwaas nahi, gaali nahi, sabse "
            "respect se baat. Fixed template jaisa nahi.]",
            history, is_group=True, allow_rules=True,
        )
        history.append({"role": "assistant", "content": reply})
        save_history(chat_id, history)
        send_reply(chat_id, reply, reply_to_message_id=msg.get("message_id"))
        return True
    if not is_admin(chat_id, sender.get("id")):
        send_reply(chat_id, fresh_fallback(chat_id, get_history(chat_id)),
                   reply_to_message_id=msg.get("message_id"))
        return True
    target = ((msg.get("reply_to_message") or {}).get("from") or {})
    if not target.get("id"):
        for ent in msg.get("entities") or []:
            if ent.get("type") == "text_mention" and ent.get("user"):
                target = ent["user"]
                break
    if not target.get("id"):
        send_typing(chat_id)
        history = get_history(chat_id)
        reply = generate_reply(
            chat_id,
            "[admin ne command diya par kisi ko reply/tag nahi kiya. Fresh words "
            "me 1 short line me bolo ki jiske liye command hai uske message par "
            "reply karke command de.]",
            history, is_group=True,
        )
        send_reply(chat_id, reply, reply_to_message_id=msg.get("message_id"))
        return True
    target_id, target_name = target["id"], display_name(target)
    if member_status(chat_id, target_id) in ("creator", "administrator"):
        send_typing(chat_id)
        reply = generate_reply(
            chat_id,
            f"[admin {target_name} par action chahta hai par wo khud admin hai. "
            "Fresh words me 1 short line me mana karo, sweet tone.]",
            get_history(chat_id), is_group=True,
        )
        send_reply(chat_id, reply, reply_to_message_id=msg.get("message_id"))
        return True
    done = False
    note = ""
    if command == "warn":
        count = kv_incr(f"luna:warn:{chat_id}:{target_id}", ttl_seconds=30 * 24 * 3600)
        done = True
        note = f"warning number {count} di gayi hai"
        if count >= 3:
            until = int(time.time()) + 3600
            tg_call("restrictChatMember", {
                "chat_id": chat_id, "user_id": target_id, "until_date": until,
                "permissions": {"can_send_messages": False}})
            note += ", teesri warning par ek ghante ke liye mute bhi kar diya"
    elif command == "mute":
        minutes = 60
        num = re.search(r"\d+", arg)
        if num:
            minutes = max(1, min(10080, int(num.group())))
        data = tg_call("restrictChatMember", {
            "chat_id": chat_id, "user_id": target_id,
            "until_date": int(time.time()) + minutes * 60,
            "permissions": {"can_send_messages": False}})
        done, note = bool(data.get("ok")), f"{minutes} minute ke liye mute kiya"
    elif command == "unmute":
        data = tg_call("restrictChatMember", {
            "chat_id": chat_id, "user_id": target_id,
            "permissions": {"can_send_messages": True, "can_send_media_messages": True,
                            "can_send_polls": True, "can_send_other_messages": True,
                            "can_add_web_page_previews": True}})
        done, note = bool(data.get("ok")), "mute hata diya"
    elif command == "ban":
        data = tg_call("banChatMember", {"chat_id": chat_id, "user_id": target_id})
        done, note = bool(data.get("ok")), "group se ban kiya"
    elif command == "kick":
        data = tg_call("banChatMember", {"chat_id": chat_id, "user_id": target_id})
        if data.get("ok"):
            tg_call("unbanChatMember", {"chat_id": chat_id, "user_id": target_id,
                                        "only_if_banned": True})
        done, note = bool(data.get("ok")), "group se nikaal diya, chahe to wapas aa sakta hai"
    send_typing(chat_id)
    history = get_history(chat_id)
    if done:
        instruction = (f"[{target_name} par admin action ho gaya: {note}. Fresh words "
                       "me 1 short casual Hinglish line me group ko confirm karo, "
                       "manager tone, pichli confirmation jaisa nahi.]")
    else:
        instruction = ("[admin action fail ho gaya, shayad mere paas permission nahi "
                       "hai. Fresh words me 1 short line me batao ki admin permission "
                       "check kar lein.]")
    reply = generate_reply(chat_id, instruction, history, is_group=True)
    history.append({"role": "assistant", "content": reply})
    save_history(chat_id, history)
    send_reply(chat_id, reply, reply_to_message_id=msg.get("message_id"))
    return True


# ---- Webhook ----
@app.route("/api/webhook", methods=["POST"])
def webhook():
    started = time.time()
    update = request.get_json(force=True, silent=True) or {}
    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    chat_type = chat.get("type") or "private"
    is_group = chat_type in ("group", "supergroup")
    text = (msg.get("text") or "").strip()
    sender = msg.get("from") or {}
    if not chat_id or chat_type == "channel":
        return jsonify({"ok": True})
    if sender.get("is_bot"):
        return jsonify({"ok": True})

    # New members: fresh welcome by name (never herself, no spam).
    if is_group and msg.get("new_chat_members"):
        welcome_new_members(chat_id, msg, started)
        return jsonify({"ok": True})
    if msg.get("left_chat_member"):
        return jsonify({"ok": True})  # stay silent, like a person would

    # Group management commands (admin-checked inside).
    if is_group and text.startswith("/") and handle_admin_command(chat_id, msg, text):
        return jsonify({"ok": True})

    # Conservative spam/flood guard in groups (non-admins, obvious only).
    if is_group and text and handle_group_spam(chat_id, msg, text):
        return jsonify({"ok": True})

    # Sticker/photo vision; history stores only the text note.
    image_uri = None
    sticker_file_id = None
    caption = (msg.get("caption") or "").strip()
    if not text:
        sticker = msg.get("sticker") or {}
        if sticker:
            text = sticker_note(sticker)
            sticker_file_id = sticker.get("file_id")
            thumb = (sticker.get("thumbnail") or {}).get("file_id")
            image_uri = fetch_image_data_uri(
                thumb if (sticker.get("is_animated") or sticker.get("is_video")) else sticker_file_id
            ) or fetch_image_data_uri(thumb)
            if sticker.get("emoji") and random.random() < 0.15 and not is_group:
                react_to_message(chat_id, msg.get("message_id"), sticker["emoji"])
        elif msg.get("photo"):
            text = "[user ne ek photo bheji" + (f", caption: {caption}" if caption else "") + ". Photo dekh ke naturally react karo.]"
            image_uri = fetch_image_data_uri((msg["photo"][-1] or {}).get("file_id"))
        elif msg.get("animation"):
            text = "[user ne ek GIF bheja, usi mood me react karo]"
        elif msg.get("voice") or msg.get("audio"):
            if is_group and not group_trigger(msg, caption):
                return jsonify({"ok": True})
            send_typing(chat_id)
            time.sleep(random.uniform(0.5, 1.2))
            history = get_history(chat_id)
            reply = generate_reply(
                chat_id,
                "[user ne voice note bheja hai jo tum abhi sun nahi sakti. Fresh "
                "words me 1 short casual line me type karne ko bolo, har baar "
                "alag wording.]",
                history, is_group=is_group, started=started,
            )
            if not is_group:
                history.append({"role": "assistant", "content": reply})
                save_history(chat_id, history)
            send_reply(chat_id, reply,
                       reply_to_message_id=msg.get("message_id") if is_group else None)
            return jsonify({"ok": True})
        else:
            return jsonify({"ok": True})

    # Group trigger gate: greeting / tag / reply-to-her / her name only.
    trigger = None
    if is_group:
        trigger = group_trigger(msg, caption or text)
        if not trigger:
            return jsonify({"ok": True})  # silence is correct in groups
        if trigger == "greeting" and not cooldown_ok(f"luna:greet:{chat_id}", 20):
            return jsonify({"ok": True})
        if not cooldown_ok(f"luna:greply:{chat_id}:{sender.get('id')}", 4):
            return jsonify({"ok": True})

    if text.startswith("/start") and not is_group:
        send_typing(chat_id)
        time.sleep(random.uniform(0.4, 1.0))
        history = get_history(chat_id)
        reply = generate_reply(
            chat_id,
            "[user ne abhi chat shuru ki hai. Fresh words me apna chhota sa intro "
            "do aur baat shuru karo, 1-2 short casual Hinglish lines, koi fixed "
            "greeting sentence nahi.]",
            history, started=started,
        )
        history.append({"role": "assistant", "content": reply})
        save_history(chat_id, history)
        send_reply(chat_id, reply)
        return jsonify({"ok": True})
    if text.startswith("/clear") and not is_group:
        save_history(chat_id, [])
        send_typing(chat_id)
        time.sleep(random.uniform(0.4, 1.0))
        reply = generate_reply(
            chat_id,
            "[user ne purani chat memory saaf kar di hai. Fresh words me 1 short "
            "casual line me confirm karo aur nayi baat ke liye bolo, har baar "
            "alag wording.]",
            [], started=started,
        )
        save_history(chat_id, [{"role": "assistant", "content": reply}])
        send_reply(chat_id, reply)
        return jsonify({"ok": True})
    if is_group and text.startswith("/"):
        return jsonify({"ok": True})  # unknown group command: stay silent

    # Typing indicator + short human pause (private and group).
    send_typing(chat_id)
    time.sleep(random.uniform(0.3, 1.2))
    history = get_history(chat_id)
    if is_group:
        user_text = f"[{display_name(sender)} ne group me kaha] {text}"
    else:
        user_text = text
    real_question = bool(
        "?" in text
        or re.search(r"\b(kya|kaise|kyun|kyu|kab|kahan|kaha|kaun|kitna|kitni|"
                     r"batao|samjhao|what|why|how|when|where|who)\b",
                     text, re.IGNORECASE)
    ) and len(text.split()) >= 4
    reply = generate_reply(
        chat_id, user_text, history, is_group=is_group,
        image_uri=image_uri, started=started,
        instruction=gmem_context(chat_id, sender) if is_group else None,
        user_name=display_name(sender) if is_group else None,
        real_question=real_question, trigger=trigger, guard_text=text,
    )
    if is_group:
        gmem_remember(chat_id, sender, text)
    history.append({"role": "user", "content": user_text})
    history.append({"role": "assistant", "content": reply})
    save_history(chat_id, history)
    send_typing(chat_id)
    send_reply(chat_id, reply,
               reply_to_message_id=msg.get("message_id") if is_group else None)
    if sticker_file_id and not is_group and random.random() < 0.1:
        send_sticker(chat_id, sticker_file_id)
    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def home():
    return "Luna bot is running 💜"
