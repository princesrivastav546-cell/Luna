# Luna 💜

Friendly AI companion Telegram bot — chats in Hinglish, remembers your chats,
hosted free on Vercel (webhook mode) and powered by Groq.

## Setup

1. **Environment variables** (Vercel dashboard → Project → Settings → Environment Variables):
   - `TELEGRAM_BOT_TOKEN` — from @BotFather
   - `GROQ_API_KEY` — from Groq console
   - `GROQ_MODEL` — optional, default `llama-3.3-70b-versatile`
   - `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` — optional, free Upstash
     Redis for chat memory that survives restarts. Without it, memory is
     in-process and resets on cold start.

2. **Set the webhook** (open in browser after deploy, replace TOKEN and URL):
   `https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<your-app>.vercel.app/api/webhook`

3. Open Telegram, find your bot, send `/start` and start chatting!

## Commands

- `/start` — meet Luna
- `/clear` — forget previous chat history
