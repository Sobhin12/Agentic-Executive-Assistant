# Voice Executive Assistant

An agentic voice assistant that schedules meetings, drafts and sends emails,
sets reminders, and checks for calendar conflicts — with a confirmation gate
in front of every action that changes real-world state.

Built with:
- **LLM**: Groq (free tier, OpenAI-compatible API) — default model `llama-3.3-70b-versatile`
- **STT/TTS**: Deepgram (Nova-2 for transcription, Aura for speech)
- **Calendar/Email**: local JSON mock backends by default, or real Google
  Calendar/Gmail if you set up OAuth credentials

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
├── main.py                  # entry point (text mode or voice mode)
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

### 3a. Run natively (recommended for voice mode — needs mic/speaker access)
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python main.py
```
Set `VOICE_MODE=push_to_talk` in `.env` for real mic/speaker I/O, or leave
it as `text` to type requests and read responses (useful for fast iteration).

### 3b. Run with Docker
Since everything here is API calls (Groq, Deepgram, Google) with no local
model weights, the container itself is tiny and there's nothing to bake in
besides code and Python deps — this is a clean fit for containerizing.

```bash
docker compose up --build
```

By default the container runs in **text mode** (`VOICE_MODE=text` in
`.env`) because Docker doesn't have mic/speaker access unless you pass audio
devices through explicitly. `data/` and `logs/` are mounted as volumes so
your mock calendar/emails and logs persist across container restarts.

**To use voice mode inside Docker (Linux host only)**, pass through the
host's audio devices:
```bash
docker run --rm -it \
  --env-file .env \
  -e VOICE_MODE=push_to_talk \
  --device /dev/snd \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/logs:/app/logs \
  exec_assistant
```
On macOS/Windows, Docker doesn't support audio device passthrough the same
way — run natively there instead if you want the mic/speaker loop.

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
