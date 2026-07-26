# Voice Executive Assistant

An agentic voice assistant that schedules meetings, drafts and sends emails,
sets reminders, and checks for calendar conflicts — with a confirmation gate
in front of every action that changes real-world state.

Built with:
- **LLM**: Groq (free tier, OpenAI-compatible API) — default model `llama-3.3-70b-versatile`
- **STT/TTS**: Deepgram (Nova-2 for transcription, Aura for speech)
- **Calendar/Email**: local JSON mock backends by default, or real Google
  Calendar/Gmail if you set up OAuth credentials

## Two ways to interact

Both talk to the same **FastAPI backend** — there's no logic duplicated
between them, and this is exactly the seam a future React frontend would
plug into as well.

1. **Streamlit web UI** (`streamlit_app.py`) — pure HTTP client of the API.
   Mic input via your browser, voice replies play back automatically,
   calendar sidebar, and confirmations are actual **Yes / No buttons**.
2. **CLI** (`main.py`) — talks to the agent/tools directly in-process
   (no HTTP hop), text mode or native push-to-talk voice mode.

## Architecture

```
 Streamlit UI                     FastAPI backend (api/main.py)
 (browser mic +      ──HTTP──▶    ┌─────────────────────────┐
  audio playback)                 │  Agent (one per session)  │
                                   └────────────┬─────────────┘
                                                │
                                   ┌────────────┴─────────────┐
                                   │     Confirmation Gate     │
                                   │   (mutating tools only)   │
                                   └────────────┬─────────────┘
                                                 │
                                   ┌────────────┴─────────────┐
                                   │       Tool registry        │
                                   └──────┬─────────────┬──────┘
                                          │             │
                                 Calendar tools     Email tools
                                 (mock JSON or      (mock JSON or
                                  Google Calendar)   Gmail API)

                                          │
                                   Groq LLM (tool-calling)
```

The FastAPI layer (`api/main.py`) is the one interface boundary between
"agent logic" and "any UI." It exposes: `POST /session` (create a
conversation), `POST /chat` (send a message), `POST /confirm` (yes/no on a
pending action), `GET /calendar`, `POST /transcribe` (audio → text), and
`POST /speak` (text → audio bytes). `api/session_manager.py` holds one
`Agent` instance per session in memory — fine for personal use; swap for
Redis if this ever needs multiple concurrent real users.

Within the agent itself: **read-only tools** (`check_conflicts`,
`list_meetings`, `search_email`, `draft_reply`) execute immediately.
**Mutating tools** (`schedule_meeting`, `reschedule_meeting`,
`cancel_meeting`, `send_email`) are intercepted and routed through
`ConfirmationGate` instead — the LLM proposes the action in words, the
*next* turn is checked for a clear yes/no by the gate itself (not by
re-prompting the LLM), and only on a clear "yes" does the tool run. See
`src/agent.py` and `src/confirmation.py`.

## Project layout

```
.
├── streamlit_app.py          # web UI — pure API client (recommended)
├── main.py                   # CLI entry point (talks to agent directly, no HTTP)
├── api/
│   ├── main.py                # FastAPI app — the shared backend for any UI
│   ├── schemas.py              # request/response models
│   └── session_manager.py      # in-memory per-session Agent instances
├── src/
│   ├── agent.py                # core agent loop + confirmation routing
│   ├── confirmation.py         # yes/no/unclear gate logic
│   ├── config.py               # env var loading
│   ├── logger.py                # console + rotating file logging
│   ├── llm_client.py            # Groq client (OpenAI-compatible)
│   ├── prompts.py                # system prompt
│   ├── stt.py                    # Deepgram speech-to-text
│   ├── tts.py                     # Deepgram text-to-speech
│   └── tools/
│       ├── registry.py            # tool schemas + mutating/read-only flags
│       ├── calendar_tools.py       # mock + Google Calendar backends
│       ├── email_tools.py           # mock + Gmail backends
│       └── reminder_tools.py         # reminder store + background checker
├── data/                      # JSON mock data (calendar, emails, reminders)
├── logs/                      # rotating log files
├── requirements.txt
├── Dockerfile
├── docker-compose.yml         # api + streamlit services
└── .env.example
```

## Features

1. **Schedule meetings by voice**, with automatic conflict detection
   (overlaps, buffer time between meetings, "no meetings before X")
2. **Draft emails** (never auto-sends — always reads the draft back first)
3. **Send emails** — only after explicit confirmation
4. **Reschedule / cancel meetings**
5. **Reminders** — spoken aloud when due, via a background checker thread
6. **Confirmation gate** — every mutating action (book/reschedule/cancel a
   meeting, send an email) is proposed in plain language first; nothing
   executes until you say "yes" / "send it" / "book it" etc.

## Setup

### 1. Get API keys (both free, no credit card required)
- **Groq**: https://console.groq.com — free developer tier, ~30 req/min
- **Deepgram**: https://console.deepgram.com — free trial credit

### 2. Configure environment
```bash
cp .env.example .env
# edit .env and fill in GROQ_API_KEY and DEEPGRAM_API_KEY
```

Leave `USE_MOCK_BACKEND=true` to run against local JSON files with zero
extra setup — this is the fastest way to try everything end to end,
including conflict detection (a couple of sample events are seeded on
first run).

### 3a. Run the Streamlit UI (recommended)
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```
Opens at `http://localhost:8501`. Mic capture and audio playback both
happen in the browser (via `st.audio_input` and `st.audio(autoplay=True)`),
so there's no server-side audio device dependency at all — this is what
makes it work cleanly in Docker too, unlike the CLI's push-to-talk mode.

Note: browsers block audio autoplay until you've interacted with the page
at least once — if the very first reply doesn't play automatically, click
anywhere on the page first; every reply after that autoplays normally.

### 3b. Run the CLI
```bash
python main.py
```
Set `VOICE_MODE=push_to_talk` in `.env` for native mic/speaker I/O (best
run outside Docker), or leave it as `text` to type and read responses.

### 3c. Run with Docker
Since everything here is API calls (Groq, Deepgram, Google) with no local
model weights, the container itself is tiny — this is a clean fit for
containerizing.

```bash
docker compose up --build
```
Opens the Streamlit UI at `http://localhost:8501`. `data/` and `logs/` are
mounted as volumes so your mock calendar/emails and logs persist across
container restarts. Because the Streamlit UI handles mic/audio in the
browser, no `--device` audio passthrough is needed — this is the easiest
path to voice I/O in Docker.

To use the CLI inside a container instead:
```bash
docker compose run api python main.py
```
(CLI voice mode inside Docker still needs `--device /dev/snd` on Linux, or
just run the CLI natively — see 3b.)

## Using real Google Calendar / Gmail instead of the mock backend

1. Create a project in [Google Cloud Console](https://console.cloud.google.com),
   enable the **Calendar API** and **Gmail API**.
2. Create an **OAuth 2.0 Client ID** (type: Desktop app), download the JSON,
   save it as `data/credentials.json`.
3. Set `USE_MOCK_BACKEND=false` in `.env`.
4. First run will open a browser for the OAuth consent flow and cache a
   token at `data/token.json`. Subsequent runs won't need to re-auth until
   the token expires.

Nothing else in the codebase changes — `get_calendar_backend()` and
`get_email_backend()` are the only two switch points.

## Example interaction (text mode)

```
you> schedule a call with priya tomorrow at 3pm for 30 minutes
assistant> You're free then — should I book "Call with Priya" tomorrow
           3:00–3:30 PM with priya@example.com? Confirm?
you> yes
assistant> Done — it's on your calendar.

you> reply to priya about the q3 deck saying I'll send it by friday
assistant> Here's the draft to priya@example.com, subject "Re: Q3 review deck":
           "Hi Priya, I'll get the Q3 deck over to you by Friday. Thanks!"
           Send it?
you> change it to say Thursday instead
assistant> Updated: "...by Thursday..." — send it?
you> send it
assistant> Sent.
```

## Logging

All modules log through `src/logger.py`:
- Console: human-readable, level from `LOG_LEVEL` (default `INFO`)
- File: `logs/assistant.log`, rotating (5MB × 3 backups), always captures
  DEBUG level regardless of console verbosity — useful for auditing exactly
  what the agent did and when, especially around confirmations.

## Building a different frontend later (e.g. React)

The FastAPI backend doesn't know or care that Streamlit is calling it —
any client that speaks HTTP works. To build a React app instead:
1. Run the backend: `uvicorn api.main:app --reload --port 8000`
2. Call `POST /session` once, keep the returned `session_id`
3. Call `POST /chat` with `{session_id, message}` for each turn, check the
   response's `pending_confirmation` field to decide whether to show a
   confirm/cancel prompt
4. Call `POST /confirm` with `{session_id, decision: "yes"|"no"}` when the
   user responds to a pending confirmation
5. Use `POST /transcribe` (multipart file upload) and `POST /speak`
   (returns WAV bytes) for voice I/O, same as `streamlit_app.py` does

No changes needed to `src/` or `api/` — `streamlit_app.py` is a reference
implementation of an API consumer, not something the backend depends on.

## Known limitations / things to extend

- **Push-to-talk only** — no voice activity detection or barge-in. Adding
  VAD (e.g. Deepgram's streaming endpoint) is the natural next step for a
  hands-free experience.
- **Attendee resolution is naive** — the mock backend doesn't do contact
  lookup/disambiguation ("which Priya?"); the system prompt asks the LLM to
  handle ambiguity conversationally, but a real contacts store would make
  this more reliable.
- **Confirmation matching is keyword-based** (`src/confirmation.py`) rather
  than model-based, by design — it's the one place correctness really
  matters, so it's kept simple and auditable rather than trusting the LLM's
  judgment on "did the user just agree to this."
- **Reminders are polled every 30s**, not exact-time — fine for a personal
  assistant, not for anything latency-sensitive.
- **Single-user, single-process** — no multi-tenancy, no persistent DB
  (JSON files only). Fine for personal use; would need a real datastore to
  scale beyond one person.
