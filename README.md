# Register Print Studio

[Live demo](https://register-print-studio.onrender.com/)

Register is a quote intake assistant for a fictional independent print shop. A customer can discuss a print job with Gemini, edit the resulting draft, and send it to staff. The studio confirms final pricing and delivery by email.

## What works

| Module | Implementation |
| --- | --- |
| Chat | FastAPI calls Gemini with the [shop guide](studio/shop-guide.md). The model returns a plain-language reply and a structured patch. The server checks the patch schema and verifies that its cited text appears in the latest message. The customer can edit every field. |
| Lead capture | The quote form collects six print details, name, email, and optional notes. The chat request includes only print specs and chat turns. The UI directs customers to keep contact details in the form. |
| Storage | SQLAlchemy uses SQLite locally and Neon PostgreSQL when hosted. Quotes and activity persist across server restarts. |
| Automation | Python flags artwork pending, design help, missing size or sides, and a deadline within two calendar days in the shop’s Asia/Kolkata time zone. A transaction saves the quote and initial activity together. A repeated request ID returns the saved reference when the details match. |
| Staff | At `/staff`, sign in, filter quotes, open details, and set New, Reviewing or Closed. Status transitions write an activity entry. Sessions expire after eight hours. |
| Hosting | [render.yaml](render.yaml) provisions a free Render web service that connects to free Neon PostgreSQL. |

When the Gemini key is absent or an API call fails, the assistant displays **Guided mode** and offers built-in shop guidance. The form remains available for manual requests.

## Run locally

Requires Python 3.12 or newer. From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Put the generated value in `SESSION_SECRET` in `.env`. Set your staff username and strong password. Add a Gemini API key for live chat.

```bash
python -m studio.db
uvicorn studio.main:app --reload
```

Open [the customer page](http://127.0.0.1:8000) or [the staff inbox](http://127.0.0.1:8000/staff). Run `python -m studio.db` again safely to initialize any missing tables. This is the initial schema initializer. A future change to existing columns would require an explicit migration.

| Setting | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Key from [Google AI Studio](https://aistudio.google.com/apikey). An empty value enables Guided mode. |
| `GEMINI_MODEL` | Defaults to `gemini-3.1-flash-lite`, a stable model with structured outputs. [Google model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | Configure both to enable staff sign-in. |
| `SESSION_SECRET` | Use at least 32 characters. Rotating it or the staff credentials invalidates existing sessions. |
| `DATABASE_URL` | Defaults to `sqlite:///./register.db`. Use the Neon PostgreSQL connection URL when hosted. |

The Gemini client uses the [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/). Keep `.env` and database files local. The example contains placeholders.

## Architecture

[View the architecture diagram](docs/architecture.svg).

## Read the code

- [`studio/assistant.py`](studio/assistant.py) sends print context to Gemini, validates its response, and handles fallback.
- [`studio/db.py`](studio/db.py) computes flags and writes the quote and activity transaction.
- [`studio/main.py`](studio/main.py) handles staff sign-in, signed cookie expiry, and authorization on staff endpoints.
- [`studio/schemas.py`](studio/schemas.py) validates incoming data.
