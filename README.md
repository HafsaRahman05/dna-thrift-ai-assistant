# DNA Thrift Shoes — WhatsApp AI Automation

A conversational AI agent that lives inside WhatsApp for **DNA Thrift**, a
premium thrift shoe brand. A customer sends a text description or a photo of
a shoe; the system identifies it, reads its size, looks it up against real
inventory, and replies with the correct name, condition-adjusted price, and
availability — deterministically, reliably, and without ever getting stuck
in a loop.

Built for: **Khizex AI Engineering Internship — 1 Week Build Challenge**.

---

## 1. Project Overview

The bot receives WhatsApp messages (text or photos) via the WhatsApp Cloud
API webhook, figures out what shoe the customer wants using either a
rule-based/LLM-assisted NLP parser (text) or a vision + OCR pipeline
(photos), looks it up against a real SQLite inventory database with
condition-based pricing, and drives the whole exchange through an explicit,
loop-proof conversation state machine.

Every module boundary — the inbound webhook, the vision/OCR output, the
inventory query, the inventory result — is a validated Pydantic model. No
raw dicts cross a boundary. Malformed input anywhere is rejected with a
clear log entry, never silently passed deeper into the system.

## 2. Features

- Accepts both **text** ("looking for a used Air Jordan 1, size 10") and
  **photo** shoe queries over WhatsApp.
- Photo pipeline extracts brand, model, and a visible-condition estimate,
  and attempts OCR on the size tag.
- Never guesses silently — if the size tag isn't legible, or the shoe
  can't be confidently identified, the bot asks the customer to confirm.
- Inventory lookup returns exact name, **condition-adjusted price**, and
  live stock status.
- Graceful **no-match / partial-match** handling ("we don't have that
  exact size, but we have it in size 9 and 11").
- Explicit, documented **conversation state machine** — not
  freeform LLM improvisation — governs what happens next.
- **Loop-prevention**: after 2 (configurable) repeated ambiguous replies,
  the bot stops asking the same question and offers a human handoff or a
  category browse.
- **Pydantic validation at every boundary** — webhook payloads, vision/OCR
  output, and inventory results are all typed and validated; nothing
  malformed reaches business logic.
- Runs completely **offline/free** out of the box (heuristic vision/OCR +
  simulated WhatsApp sends), and upgrades to real OpenAI vision + Tesseract
  OCR + real WhatsApp sends with a few `.env` values.

## 3. Tech Stack

| Layer                  | Choice                                              |
|--------------------------|-------------------------------------------------------|
| Language                | Python 3.11+ (typed, Pydantic v2 everywhere)          |
| Web framework            | FastAPI + Uvicorn                                     |
| Messaging                | WhatsApp Business Cloud API (via webhook)             |
| Vision / multimodal      | OpenAI GPT-4V-class API, with a dependency-free heuristic offline fallback |
| OCR                       | pytesseract + Tesseract-OCR binary, with a heuristic fallback |
| Database                  | SQLite (via SQLAlchemy ORM) — swappable to Postgres/MySQL via `DATABASE_URL` |
| Conversation orchestration | Custom deterministic state machine (`app/conversation/state_machine.py`) |
| Testing                    | pytest, FastAPI `TestClient`                          |

See `VISION_APPROACH.md` for the full justification of the vision/OCR choices
and their accuracy limitations.

## 4. Folder Structure

```
dna-thrift-whatsapp-ai/
├── app/
│   ├── main.py                  # FastAPI app factory / entrypoint
│   ├── config.py                # Settings (env-var driven, Pydantic)
│   ├── models/                  # ALL Pydantic schemas
│   │   ├── webhook.py           #   WhatsApp webhook payload models
│   │   ├── shoe.py              #   ShoeQuery, VisionExtraction, OCRResult
│   │   ├── inventory.py         #   InventoryItem, InventoryMatchResult
│   │   └── conversation.py      #   ConversationSession, BotReply
│   ├── webhook/                 # WhatsApp webhook receiving/sending
│   │   ├── router.py            #   FastAPI routes (GET verify, POST receive)
│   │   └── whatsapp_client.py   #   Graph API client (send + media download)
│   ├── vision/                  # Image analysis, OCR, attribute extraction
│   │   ├── image_analyzer.py    #   brand/model/condition extraction
│   │   └── ocr.py                #   size-tag OCR + shared size-text parser
│   ├── nlp/                     # Text query parsing/intent extraction
│   │   └── text_parser.py
│   ├── inventory/               # DB, lookup, and pricing logic
│   │   ├── db.py
│   │   ├── models_db.py         #   SQLAlchemy ORM model
│   │   ├── repository.py        #   matching/pricing logic
│   │   └── seed_data.py         #   sample inventory
│   ├── conversation/            # State machine and flow control
│   │   ├── state_machine.py     #   ConversationEngine (the deterministic core)
│   │   ├── session_store.py     #   in-memory session storage
│   │   └── pipeline.py          #   wires NLP/vision → state machine
│   └── utils/
│       └── logger.py
├── tests/                       # pytest suite (59 tests)
├── scripts/
│   ├── init_db.py               # create + seed the database
│   └── generate_sample_images.py# generate synthetic test photos
├── data/
│   ├── sample_images/           # synthetic sample shoe photos
│   └── db/                      # SQLite file lives here (gitignored)
├── postman/
│   └── DNA_Thrift_WhatsApp.postman_collection.json
├── run_local_demo.py            # local webhook simulation walkthrough (deliverable #2)
├── requirements.txt
├── .env.example
├── DATABASE_SCHEMA.md
├── API_DOCUMENTATION.md
├── SAMPLE_MODELS.md
├── VISION_APPROACH.md
├── SUBMISSION_CHECKLIST.md
└── README.md
```

## 5. Assumptions Made

- "Real inventory" is simulated with a seeded SQLite database of 15 sample
  SKUs (`app/inventory/seed_data.py`) rather than a live connection to a real
  DNA Thrift POS/inventory system, since none was provided.
- The WhatsApp Business Cloud API is the target integration (per spec 2's
  first-listed option); the code also works as a local webhook simulation
  (via `run_local_demo.py` and direct `POST /webhook` calls) when no real
  WhatsApp credentials are configured — replies are logged as
  `[SIMULATED SEND]` instead of actually sent.
- One conversation = one WhatsApp ID (`wa_id`); conversation state resets
  after a configurable TTL (default 60 min) of inactivity.
- Prices are in USD and condition-tier multipliers (`app/models/inventory.py`)
  are a reasonable illustrative pricing policy, not DNA Thrift's actual
  pricing formula (which wasn't specified).
- "Jordan" is treated as a customer-facing alias for Nike's Jordan line (the
  seed catalogue stores these under `brand="Nike"`, matching how thrift
  inventory systems commonly categorize them).

## 6. Limitations

- Conversation sessions are stored **in-memory**, not persisted — restarting
  the app clears all active conversations. A production deployment should
  back `SessionStore` with Redis or a database table.
- The heuristic vision/OCR fallbacks (default, no API key required) are
  intentionally conservative and will not identify a shoe from a photo alone
  without a caption — see `VISION_APPROACH.md` for the full accuracy
  discussion and why this is a deliberate, honest design choice rather than
  a shortcut.
- The rule-based NLP parser recognizes a fixed catalogue of brand/model
  keywords (`app/nlp/text_parser.py`); it does not generalize to arbitrary
  new sneaker names without adding them to the list (or enabling
  `USE_LLM_FOR_TEXT_PARSING=true` with an OpenAI key for more flexible
  extraction).
- Single-currency (USD), single-language (English) only.
- No payment/checkout integration — `AWAITING_PURCHASE_INTENT` → "yes" simply
  flags the order for manual follow-up, per a realistic 1-week-build scope.

---

## 7. Setup Instructions (Windows)

These steps assume a fresh Windows machine with nothing pre-installed.
Every step is spelled out — nothing is assumed.

### Step 0 — Install Python 3.11+

1. Go to https://www.python.org/downloads/windows/ and download the latest
   Python 3.11 or 3.12 installer (64-bit).
2. Run the installer. **Check the box "Add python.exe to PATH"** at the
   bottom of the first screen before clicking Install.
3. Open a new **Command Prompt** (search "cmd" in the Start Menu) and verify:
   ```
   python --version
   ```
   You should see `Python 3.11.x` or `3.12.x`. If you see an error, restart
   your computer (PATH changes sometimes need a restart) and try again.

### Step 1 — Get the project onto your machine

Unzip the delivered `dna-thrift-whatsapp-ai.zip` anywhere, e.g.
`C:\Users\<you>\Projects\dna-thrift-whatsapp-ai`, and open Command Prompt in
that folder:
```
cd C:\Users\<you>\Projects\dna-thrift-whatsapp-ai
```
(If you cloned from GitHub instead: `git clone <repo-url>` then `cd` into it.)

### Step 2 — Create and activate a virtual environment

```
python -m venv .venv
.venv\Scripts\activate
```
Your prompt should now start with `(.venv)`. Every command below assumes
this virtual environment stays activated (re-run the `activate` line any
time you open a new terminal).

### Step 3 — Install dependencies

```
pip install -r requirements.txt
```
This installs FastAPI, Uvicorn, Pydantic, SQLAlchemy, Pillow, pytesseract,
the OpenAI SDK, pytest, and httpx. This step needs internet access and takes
a couple of minutes.

### Step 4 — Configure the `.env` file

```
copy .env.example .env
```
Open the new `.env` file in Notepad and review it. **You do not need to
change anything to run the local demo or the test suite** — the defaults use
free, offline heuristic providers and a local SQLite database. See section
9 ("Environment Variables") below if you want to connect real WhatsApp/OpenAI/Tesseract.

### Step 5 — Create and seed the database

```
python scripts\init_db.py
```
Expected output:
```
Database ready at sqlite:///./data/db/dna_thrift.db with 15 inventory items.
```
This creates `data\db\dna_thrift.db` with the `inventory_items` table and 15
sample shoe listings.

### Step 6 — (Optional) generate sample test photos

```
python scripts\generate_sample_images.py
```
Writes 3 synthetic JPEGs into `data\sample_images\` used by the demo script
and by manual testing.

### Step 7 — Run the local webhook simulation demo

This is the fastest way to see the entire system work end-to-end with zero
external services:
```
python run_local_demo.py
```
You'll see a full transcript covering all 4 required demo scenarios (spec
4.2): a resolving text query, a resolving photo query, an ambiguous query
triggering clarification, and the loop-prevention fallback triggering.

### Step 8 — Run the test suite

```
pytest -v
```
Expected: `59 passed`. See section 10 for what's covered.

### Step 9 — Run the real FastAPI server

```
uvicorn app.main:app --reload --port 8000
```
Then in a browser, visit:
- http://127.0.0.1:8000/health → `{"status": "ok"}`
- http://127.0.0.1:8000/docs → interactive Swagger UI

### Step 10 — Test the webhook without a real WhatsApp account

With the server running from Step 9, open a **second** Command Prompt (also
`cd` into the project and `.venv\Scripts\activate` first, or just use
Postman/curl) and either:

**Option A — Postman**: import
`postman\DNA_Thrift_WhatsApp.postman_collection.json` (File → Import) and run
any request in the collection.

**Option B — curl** (Windows 10+ has curl built in):
```
curl -X POST http://127.0.0.1:8000/webhook -H "Content-Type: application/json" -d "{\"object\":\"whatsapp_business_account\",\"entry\":[{\"id\":\"1\",\"changes\":[{\"field\":\"messages\",\"value\":{\"messaging_product\":\"whatsapp\",\"metadata\":{\"phone_number_id\":\"123\"},\"messages\":[{\"from\":\"15550001111\",\"id\":\"wamid.1\",\"timestamp\":\"1\",\"type\":\"text\",\"text\":{\"body\":\"Nike Air Force 1 size 9\"}}]}}]}]}"
```
Check the Uvicorn server's terminal output — you'll see a
`[SIMULATED SEND] to=... body=...` log line with the bot's reply (no real
WhatsApp account needed to verify the logic works).

### Step 11 — (Optional) Connect a real WhatsApp Business account

1. Create a Meta developer account and a WhatsApp Business app:
   https://developers.facebook.com/docs/whatsapp/cloud-api/get-started
2. From the app dashboard, note your **temporary access token** and **phone
   number ID**.
3. In `.env`, set:
   ```
   WHATSAPP_ACCESS_TOKEN=<your token>
   WHATSAPP_PHONE_NUMBER_ID=<your phone number id>
   WHATSAPP_VERIFY_TOKEN=<any string you choose>
   ```
4. Expose your local server to the internet (Meta needs a public HTTPS URL)
   using a tunnel tool, e.g. [ngrok](https://ngrok.com/download):
   ```
   ngrok http 8000
   ```
5. In the Meta app dashboard's WhatsApp → Configuration page, set the
   **Callback URL** to `https://<your-ngrok-subdomain>.ngrok-free.app/webhook`
   and the **Verify Token** to match `WHATSAPP_VERIFY_TOKEN` from your `.env`.
   Click "Verify and Save" — this triggers the `GET /webhook` handshake.
6. Send a WhatsApp message from your personal phone to the test number Meta
   gave you. It should reach your local server and get a real reply back.

### Step 12 — (Optional) Enable real vision/OCR

**Real vision (OpenAI):**
```
VISION_PROVIDER=openai
OPENAI_API_KEY=sk-...
```
Get a key at https://platform.openai.com/api-keys (requires a funded OpenAI
account — this is a paid API).

**Real OCR (Tesseract):**
1. Download the Windows installer from
   https://github.com/UB-Mannheim/tesseract/wiki (e.g.
   `tesseract-ocr-w64-setup-5.x.x.exe`).
2. Run it, keeping the default install path
   (`C:\Program Files\Tesseract-OCR`).
3. In `.env`:
   ```
   OCR_PROVIDER=tesseract
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   ```
4. Restart the server. Photo messages will now attempt real OCR on the size
   tag.

---

## 8. Setup Instructions (macOS / Linux) — condensed

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python scripts/init_db.py
python scripts/generate_sample_images.py
python run_local_demo.py
pytest -v
uvicorn app.main:app --reload --port 8000
```
For real OCR: `brew install tesseract` (macOS) or `sudo apt install
tesseract-ocr` (Debian/Ubuntu), then set `OCR_PROVIDER=tesseract` in `.env`
(no `TESSERACT_CMD` needed if it's on your PATH).

---

## 9. Environment Variables

All variables live in `.env` (copy from `.env.example`). Every one has a safe
default — nothing is required to run the demo/tests.

| Variable                      | Default                              | Description |
|--------------------------------|----------------------------------------|--------------|
| `APP_ENV`                       | `development`                          | `development` / `production` / `test` |
| `LOG_LEVEL`                      | `INFO`                                  | Python logging level |
| `WHATSAPP_VERIFY_TOKEN`         | `dev-verify-token`                     | Must match what you set in the Meta dashboard |
| `WHATSAPP_ACCESS_TOKEN`         | *(empty)*                               | Leave empty to run in simulated-send mode |
| `WHATSAPP_PHONE_NUMBER_ID`      | *(empty)*                               | From your Meta WhatsApp app dashboard |
| `WHATSAPP_API_VERSION`          | `v20.0`                                 | Graph API version |
| `WHATSAPP_GRAPH_BASE_URL`       | `https://graph.facebook.com`            | Graph API base URL |
| `VISION_PROVIDER`               | `heuristic`                             | `heuristic` (free/offline) or `openai` |
| `OPENAI_API_KEY`                | *(empty)*                               | Required if `VISION_PROVIDER=openai` |
| `OPENAI_VISION_MODEL`           | `gpt-4o-mini`                           | Any GPT-4V-class model |
| `OCR_PROVIDER`                  | `tesseract`                             | Falls back to heuristic automatically if pytesseract isn't installed |
| `TESSERACT_CMD`                 | *(empty)*                               | Explicit path to `tesseract.exe` on Windows if not on PATH |
| `USE_LLM_FOR_TEXT_PARSING`      | `false`                                 | Optional LLM-assisted text NLU (flow control stays deterministic either way) |
| `DATABASE_URL`                  | `sqlite:///./data/db/dna_thrift.db`     | Any SQLAlchemy-compatible URL |
| `MAX_CLARIFICATION_ATTEMPTS`    | `2`                                     | Loop-prevention threshold |
| `SESSION_TTL_MINUTES`           | `60`                                    | Conversation session expiry |

## 10. How to Test Every Feature

| Feature (spec section)                          | How to verify |
|----------------------------------------------------|------------------|
| Text query resolves (3.1, 3.2)                       | `run_local_demo.py` Scenario 1, or `tests/test_conversation.py::TestConversationEngineHappyPath` |
| Photo query resolves (3.1, 3.2)                       | `run_local_demo.py` Scenario 2 |
| Size-tag OCR + fallback (3.1)                          | `tests/test_nlp.py::TestSizeParsing`, `app/vision/ocr.py` |
| Condition-based pricing (3.2)                           | `tests/test_models.py::TestInventoryItem::test_condition_adjusted_price` |
| No-match / partial-match handling (3.2)                  | `tests/test_inventory.py` |
| Ambiguous input → clarifying question (3.3)                | `run_local_demo.py` Scenario 3, `tests/test_conversation.py::TestConversationEngineClarification` |
| Loop-prevention fallback (3.3)                              | `run_local_demo.py` Scenario 4, `tests/test_conversation.py::TestConversationEngineLoopPrevention` |
| Webhook payload validation / malformed payload rejection (3.4) | `tests/test_models.py::TestWebhookPayloadValidation`, `tests/test_webhook.py::test_malformed_payload_dropped_gracefully` |
| Webhook verification handshake (3.3)                          | `tests/test_webhook.py::TestWebhookVerification` |
| End-to-end via real HTTP                                       | Start the server (`uvicorn app.main:app`), use Postman collection or curl (README section 7, Step 10) |

Run everything at once:
```
pytest -v --cov=app
```

## 11. Example Requests & Responses

See `API_DOCUMENTATION.md` for full request/response examples, and
`SAMPLE_MODELS.md` for real captured JSON output of every core Pydantic
model (webhook payload, `ShoeQuery`, `InventoryMatchResult`,
`VisionExtraction`, `ConversationSession`).

## 12. Manual QA Checklist Before Submission

Run through `SUBMISSION_CHECKLIST.md` — every assignment requirement is
listed there with the exact command/file that proves it's implemented.
