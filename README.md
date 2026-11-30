# Voice Care Triage — Round 2 Prototype

A self-contained, voice-first healthcare emergency triage and doctor appointment
assistant built in Python (FastAPI) with a simple, high-contrast browser UI
(HTML/JS). No paid API keys or secret tokens are required — it runs entirely
locally with heuristic triage and simulated dispatch.

## Project structure

```
voice-care-triage/
├── .env.example          # Non-secret config placeholders (APP_ENV, host, port)
├── .gitignore            # Ignores .env, venv/, __pycache__, *.pyc, etc.
├── Dockerfile            # Container image definition
├── docker-compose.yml    # Docker Compose for `docker compose up`
├── README.md             # This file
├── requirements.txt      # fastapi, uvicorn, pydantic, pytest
├── data/
│   └── providers.json    # Indian clinics, doctors, emergency/ambulance centers
├── app/
│   ├── __init__.py
│   ├── state.py          # Session state machine + turn/retry counters
│   ├── triage.py         # Trigger/language/emergency detection + 2-strike fallback
│   ├── services.py       # Location confirm, clinic/emergency match, summary
│   └── main.py           # FastAPI app + static UI serving
├── static/
│   ├── index.html        # High-contrast browser UI
│   └── app.js            # UI logic: Web Speech API, synthesis, status card
└── tests/
    └── test_triage.py    # Unit tests
```

## Setup

1. **Clone / open** this folder.
2. **Create a virtual environment** (recommended):

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies**:

   ```powershell
   pip install -r requirements.txt
   ```

4. **Copy config** (optional; no real keys needed):

   ```powershell
   copy .env.example .env
   ```

## How to start the server

### Option A: Local (no Docker)

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Option B: Docker Compose (recommended for submission)

```powershell
docker compose up
```

Then open your browser to:

```
http://127.0.0.1:8000/
```

## Sample phrases to try

Emergency (Hindi/Hinglish):
- `Meri maa ko saans lene mein takleef hai, jaldi madad bhejiye`
  (My mother is having trouble breathing, please send help quickly)
- `Chest pain, seene mein dard, emergency`

Routine / appointment (English / Hinglish):
- `I need to book an appointment with a doctor`
- `Mujhe doctor ka appointment chahiye`

Location:
- `New Delhi, Karol Bagh`
- `Gurugram, Sector 44`

Edge cases:
- Turn on the **"Simulate low confidence / noise"** toggle to test clarification
  and the two-strike fallback.

## API endpoints

- `GET /health` — health check
- `POST /api/call/start` — start a new call session (`{"language": "english"}`)
- `POST /api/call/turn` — send a user turn
  (`{"session_id": "...", "text": "...", "low_confidence": false}`)
- `POST /api/call/summary` — get the post-call summary
- `GET /` — browser UI

## Architecture summary

1. **`app/state.py`** — A per-session state machine:
   `GREETING -> SYMPTOM_TRIAGE -> LOCATION_CONFIRM -> ACTION_EXECUTION ->
   POST_CALL_SUMMARY`, with per-session turn and retry/unclear counters.
2. **`app/triage.py`** — Detects trigger words (`doctor`, `appointment`),
   language/code-switching (Hindi Devanagari / Hinglish / English), and red-flag
   emergencies (breathing trouble, chest pain, severe bleeding, unresponsiveness).
   Low-confidence or ambiguous inputs trigger a focused confirmation question;
   after two unclear turns on a critical step it falls back cleanly (advises
   contacting a hospital/ambulance directly).
3. **`app/services.py`** — Confirms location in plain words, matches the nearest
   clinic/doctor slot or simulates emergency ambulance/hospital dispatch, and
   builds a structured post-call summary payload for mobile and email.
4. **`app/main.py`** — FastAPI app with the REST endpoints and static file
   serving for `static/index.html`. Sessions live in memory (no external DB).
5. **`static/index.html` + `static/app.js`** — Clean, calm, high-contrast UI with
   a voice call trigger, Web Speech API mic input plus text/simulated voice
   input, a "Simulate low confidence / noise" toggle, speech synthesis readout,
   a live status card (language, symptoms, confirmed location, booking/dispatch
   status), and a post-call mobile & email summary view.
6. **`tests/test_triage.py`** — Pytest unit tests covering emergency breathing
   distress, routine booking, location confirmation, low-confidence clarification,
   and two-strike fallback.

## Run tests

```powershell
pytest
```

## Security note

No API keys, tokens, or secrets are hardcoded anywhere. `.env` is gitignored;
only `.env.example` (non-secret config) is tracked.
