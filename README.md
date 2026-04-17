# Missed Call AI

AI-powered missed call recovery and booking automation system. Turns missed calls into booked customers automatically using Twilio, OpenAI, and SMS.

## How It Works

1. Customer calls your client's tracking number
2. Call forwards to the client's real phone
3. If the call is missed → instant SMS sent to the caller
4. Caller replies → AI conversation qualifies the lead
5. AI sends booking link when the lead is ready
6. Automated follow-ups at 10 min, 24 hr, 48 hr if no response

## Tech Stack

- **FastAPI** — API server & webhooks
- **SQLAlchemy + Alembic** — ORM & migrations
- **Celery + Redis** — scheduled follow-up jobs
- **Twilio** — phone calls & SMS
- **OpenAI GPT-4o-mini** — AI conversation engine
- **SQLite** (dev) / **PostgreSQL** (prod)

## Setup

### 1. Prerequisites

- Python 3.11+
- Redis (for Celery)
- A Twilio account with a phone number
- An OpenAI API key
- ngrok (for local development)

### 2. Install

```bash
cd missed-call-ai
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure Environment

```bash
cp .env.example .env
```

Edit `.env` with your real keys:

- `TWILIO_ACCOUNT_SID` — from Twilio Console
- `TWILIO_AUTH_TOKEN` — from Twilio Console
- `OPENAI_API_KEY` — from OpenAI Platform
- `REDIS_URL` — default `redis://localhost:6379/0`
- `BASE_URL` — your ngrok URL (see step 5)

### 4. Start Redis

```bash
# macOS (Homebrew)
brew install redis
brew services start redis

# Or run directly
redis-server
```

### 5. Start ngrok

ngrok exposes your local server to the internet so Twilio can reach your webhooks.

```bash
ngrok http 8000
```

Copy the `https://xxxx.ngrok-free.app` URL and set it as `BASE_URL` in `.env`.

### 6. Run the API Server

```bash
uvicorn app.main:app --reload --port 8000
```

The API docs are available at: `http://localhost:8000/docs`

### 7. Run the Celery Worker

In a separate terminal:

```bash
source venv/bin/activate
celery -A app.worker.celery_app worker --loglevel=info
```

## Twilio Configuration

For each client's Twilio phone number, set these webhook URLs in the Twilio Console:

### Voice Configuration
- **A call comes in:** Webhook → `POST` → `https://your-ngrok-url/api/webhooks/voice-inbound`

### Messaging Configuration
- **A message comes in:** Webhook → `POST` → `https://your-ngrok-url/api/webhooks/sms-inbound`

## Client Onboarding

### Step 1: Create the client via API

```bash
curl -X POST http://localhost:8000/api/clients/ \
  -H "Content-Type: application/json" \
  -d '{
    "business_name": "Bright Smile Dental",
    "twilio_number": "+1234567890",
    "forward_to_number": "+1987654321",
    "booking_link": "https://calendly.com/bright-smile/appointment",
    "ai_prompt": "We are a family dental clinic. Services: cleanings, fillings, cosmetic dentistry, emergency visits. Mention we offer free first consultations for new patients.",
    "followup_cadence": [10, 1440, 2880]
  }'
```

### Step 2: Configure Twilio webhooks

Point the client's Twilio number to your voice-inbound and sms-inbound webhook URLs.

### Step 3: Test the flow

1. Call the Twilio number from a test phone
2. Don't answer the forwarded call
3. You should receive the initial SMS within seconds
4. Reply to the SMS and verify the AI responds
5. Check the conversation: `GET /api/clients/1/leads`

## API Endpoints

### Clients
- `POST /api/clients/` — Create a client
- `GET /api/clients/` — List all clients
- `GET /api/clients/{id}` — Get client details
- `PUT /api/clients/{id}` — Update client config
- `GET /api/clients/{id}/leads` — List leads for a client

### Leads
- `GET /api/clients/leads/{id}/messages` — Conversation history

### Webhooks (Twilio)
- `POST /api/webhooks/voice-inbound` — Handles incoming calls
- `POST /api/webhooks/call-status` — Handles call status updates
- `POST /api/webhooks/sms-inbound` — Handles incoming SMS

### Health
- `GET /health` — Service health check

## Project Structure

```
missed-call-ai/
├── app/
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # Environment settings
│   ├── database.py          # SQLAlchemy setup
│   ├── models.py            # ORM models
│   ├── schemas.py           # Pydantic schemas
│   ├── worker.py            # Celery tasks
│   ├── routers/
│   │   ├── webhooks.py      # Twilio webhook endpoints
│   │   └── clients.py       # Client admin CRUD
│   └── services/
│       ├── twilio_svc.py    # SMS sending & signature validation
│       ├── openai_svc.py    # AI conversation engine
│       └── followup_svc.py  # Follow-up scheduling
├── .env.example
├── requirements.txt
└── README.md
```
