# Luna 💜

Friendly AI companion Telegram bot — chats in Hinglish, remembers your chats,
hosted free on Vercel (webhook mode) and powered by Groq.

## Setup

1. **Environment variables** (Vercel dashboard → Project → Settings → Environment Variables):
   - `TELEGRAM_BOT_TOKEN` — from @BotFather
   - `GROQ_API_KEY` — from Groq console (fallback if Gemini fails)
   - `GEMINI_API_KEY` — from Google AI Studio (primary AI, free, no card)
   - `GEMINI_MODEL` — optional, default `gemini-3-flash`
   - `GROQ_MODEL` — optional, default `openai/gpt-oss-120b`
     (fallback `openai/gpt-oss-20b` if the main model fails)
   - `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` — free Upstash
     Redis for permanent chat memory (30 days). Without it, memory is
     in-process and resets on cold start.

2. **Set the webhook** (open in browser after deploy, replace TOKEN and URL):
   `https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<your-app>.vercel.app/api/webhook`

3. Open Telegram, find your bot, send `/start` and start chatting!

## AI provider (Gemini primary, Groq fallback)

Luna talks via Google Gemini (`gemini-3-flash`) through Gemini's
OpenAI-compatible endpoint, which gives more natural, human-like replies.
Groq stays as an automatic fallback, so Luna keeps working if Gemini's
key is missing or its free quota runs out.

Get a free Gemini key (no card, just a Google account) at
https://aistudio.google.com/ → **Get API key** → **Create API key**,
then add it as `GEMINI_API_KEY` in Vercel env vars (Production) and redeploy.

Luna feels human because she shows "typing...", waits 2-3 seconds, and
replies short and casual with real emotions. For her to also *remember*
past chats across restarts:

1. Go to https://console.upstash.com/ → sign up with GitHub → **Create Database**
2. Choose **Redis**, name it `luna-memory`, pick the closest region (Mumbai `ap-south-1`)
3. In the database page, scroll to **REST API** and copy `UPSTASH_REDIS_REST_URL`
   and `UPSTASH_REDIS_REST_TOKEN`
4. Add both as env vars in Vercel (Project → Settings → Environment Variables,
   Production ticked) and redeploy

No code change needed — the bot uses Redis automatically when both vars exist.

## Commands

- `/start` — meet Luna
- `/clear` — forget previous chat history
