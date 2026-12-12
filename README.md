# SmartStudyAI — AI study companion

A ChatGPT-style study assistant starter application built with FastAPI, Gemini, SQLite and a responsive browser UI.

## Included in this project
- Email/password registration and login
- Multi-conversation chat history
- Gemini-powered text chat
- Image attachment to chat (Gemini multimodal model support required)
- PDF upload and question answering for text-based PDFs
- Study notes and MCQ quiz generation
- Topic-specific Mermaid diagram syntax generation
- Download generated notes as PDF
- Browser speech-to-text input where supported
- Optional Stripe subscription checkout integration (requires Stripe setup)

## Run on Windows
1. Install Python 3.10 or newer.
2. Extract this ZIP.
3. Open the extracted folder in VS Code.
4. Copy `.env.example` to `.env`.
5. Put your Gemini API key in `.env` as `GEMINI_API_KEY=...`.
6. Run `run_windows.bat`.
7. Open http://127.0.0.1:8000 and create an account.

## Deploy on Render
Push the project to GitHub (do not upload `.env`, `.venv`, or the SQLite database). Create a Render Web Service from the repository. The included `render.yaml` sets the start command. Add `GEMINI_API_KEY` as a secret environment variable in Render.

**Persistence note:** SQLite on a free ephemeral host is not durable. Before public production use, switch to managed PostgreSQL and persistent file/object storage. Configure backups and account deletion/privacy policies.

## Paid subscriptions
The checkout endpoint is a Stripe integration starting point. To enable it:
1. Create Stripe products and recurring prices in your Stripe account.
2. Set `STRIPE_SECRET_KEY`, `STRIPE_PRO_PRICE_ID`, `STRIPE_PLUS_PRICE_ID`, and `APP_URL`.
3. Add a verified Stripe webhook and implement subscription status synchronization before granting paid access.
4. Add billing portal, cancellation, refunds, tax and terms/privacy pages before charging customers.

This starter does **not** include a verified Stripe webhook or enforce plan limits yet. Do not accept real payments until those are implemented and tested.

## Important limitations
This is an original starter app, not a copy of ChatGPT and not feature-equivalent to ChatGPT. It does not include OpenAI's proprietary models, browsing, real-time voice conversations, image generation, projects, connectors, team workspaces or enterprise controls. AI output and image/PDF handling depend on API/model availability and provider billing. Add rate limits, CSRF protection, secure cookie settings, managed database, monitoring and privacy/security review before production launch.
