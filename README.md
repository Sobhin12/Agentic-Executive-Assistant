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

1. **Streamlit web UI** (`streamlit_app.py`) — recommended. Mic input via
   your browser (no server-side audio setup needed), voice replies play
   back automatically in the browser, calendar sidebar, and confirmations
   are actual **Yes / No buttons** instead of typed keywords.
2. **CLI** (`main.py`) — text mode or native push-to-talk voice mode
   (requires local mic/speaker access, best run outside Docker).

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

## Architecture

```
Mic (push-to-talk) ──▶ Deepgram STT ──▶ Agent loop ──▶ Deepgram TTS ──▶ Speaker
                                            │
                              ┌─────────────┴─────────────┐
                              │                            │
                     Groq LLM (tool-calling)      Confirmation Gate
                              │                            │
                    ┌─────────┴─────────┐         (mutating tools only)
                    │                   │
             Calendar tools       Email tools
             (mock JSON or        (mock JSON or
              Google Calendar)     Gmail API)
```

Key design decision: **read-only tools** (`check_conflicts`, `list_meetings`,
`search_email`, `draft_reply`) execute immediately. **Mutating tools**
(`schedule_meeting`, `reschedule_meeting`, `cancel_meeting`, `send_email`)
are intercepted by the agent loop and routed through `ConfirmationGate`
instead — the LLM proposes the action in words, the *next* user turn is
checked for a clear yes/no by the gate (not by re-prompting the LLM), and
only on a clear "yes" does the tool actually run. See `src/agent.py` and
`src/confirmation.py`.

## Project layout

```
.
├── streamlit_app.py          # web UI — mic input + voice playback in browser (recommended)
├── main.py                  # CLI entry point (text mode or native push-to-talk voice mode)
├── src/
│   ├── agent.py              # core agent loop + confirmation routing
│   ├── confirmation.py       # yes/no/unclear gate logic
│   ├── config.py             # env var loading
│   ├── logger.py             # console + rotating file logging
│   ├── llm_client.py         # Groq client (OpenAI-compatible)
│   ├── prompts.py            # system prompt
│   ├── stt.py                # Deepgram speech-to-text (push-to-talk)
│   ├── tts.py                # Deepgram text-to-speech
│   └── tools/
│       ├── registry.py       # tool schemas + mutating/read-only flags
│       ├── calendar_tools.py # mock + Google Calendar backends
│       ├── email_tools.py    # mock + Gmail backends
│       └── reminder_tools.py # reminder store + background checker
├── data/                     # JSON mock data (calendar, emails, reminders)
├── logs/                     # rotating log files
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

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

To use the CLI inside the container instead:
```bash
docker compose run assistant python main.py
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
