# Cadral AI Operations Agent

Cadral is a demonstration customer-operations system for a UK e-commerce
business. A FastAPI service receives web-chat and email messages, routes them
to specialist agents, records the conversation and trace, and exposes a
role-protected operator dashboard.

## Demo video

[▶ Watch the 3–4 minute demo video](https://drive.google.com/file/d/19ya6anA04iS_OmruE1OZnreQyD0QZBHL/view?usp=sharing)

## Features

- **Three-agent workflow:** an API-backed router selects Support, Orders, or
  Escalation. The agents share persisted conversation context and permitted
  customer history.
- **Grounded support:** ingests PDF, HTML, Markdown, FAQ, and product CSV
  sources; combines BM25 and ChromaDB retrieval; reranks results; validates
  citations; and refuses unsupported questions.
- **Guarded order operations:** database-backed order lookup, refund requests
  subject to ownership and policy checks, and restricted order updates.
  Refunds update the demo database only; no payment gateway is connected.
- **Channels and delivery:** web chat streams a saved response; a Gmail IMAP
  poller handles inbound email. Email replies and Slack alerts use a persistent
  outbox with retry handling.
- **Human review and learning:** operators can approve, edit, or reject replies.
  Customer text is stored as written; emails, phone numbers, order IDs,
  postcodes, street addresses, and known customer values are masked when
  feedback is reused in prompts or exported for training. Suggested prompt
  rules and training exports remain review-controlled.
- **Operator dashboard:** admin/agent access, conversation workspace, traces,
  reply review, and admin analytics.
- **Operations:** a daily management-report scheduler, outbox worker, synthetic
  evaluation suite, and token/latency telemetry.

Groq is the configured primary model provider and Gemini is the fallback after
Groq retries are exhausted. The same request context may be sent to Gemini on
fallback. `ROUTER_MODE=api` is the active mode; the offline fine-tuned adapter
is not integrated into the application.

## Architecture

```mermaid
flowchart LR
    WEB[Next.js customer chat] --> API[FastAPI chat API]
    INBOX[Email inbox] --> POLLER[Gmail IMAP poller]
    POLLER --> ORCH[Agent orchestrator]
    API --> ORCH

    ORCH --> MEMORY[Conversation and customer memory]
    MEMORY <--> DB[(SQLite or PostgreSQL)]
    ORCH --> ROUTER[API router]
    ROUTER --> SUPPORT[Support agent]
    ROUTER --> ORDERS[Orders agent]
    ROUTER --> ESCALATION[Escalation agent]

    SUPPORT --> RAG[BM25 and ChromaDB hybrid retrieval<br/>fusion, reranking, citations]
    RAG -->|retrieved evidence| SUPPORT
    SUPPORT --> LLM[Groq primary<br/>Gemini fallback]
    ROUTER --> LLM
    ORDERS --> LLM
    LLM --> ROUTER
    LLM --> SUPPORT
    LLM --> ORDERS
    ORDERS --> TOOLS[Validated order tools]
    TOOLS <--> DB
    ESCALATION --> DB
    ORCH --> DB

    ORCH --> OUTBOX[Database-backed outbox]
    SCHEDULER[Daily report scheduler] --> DB
    SCHEDULER --> OUTBOX
    OUTBOX --> WORKER[Outbox worker]
    WORKER --> SMTP[SMTP email]
    WORKER --> SLACK[Slack webhook]

    DASH[Next.js admin and agent dashboard]
    DASH <--> API
    API --> WEB
    API -->|reads and writes application records| DB
    OUTBOX -->|persisted in| DB
```

The database stores conversations, messages, traces, review feedback, order
records, escalations, and outbox work. The outbox is a database table, not a
separate queue service. The dashboard talks to FastAPI; it does not connect
directly to the database. Browser API calls use same-origin `/api/...` paths.
Next.js rewrites proxy them to the backend service; the streaming chat endpoint
uses a response-streaming route handler to avoid buffering.

## Fresh clone setup

### Prerequisites

- Python 3.12
- Node.js and npm for the frontend
- Docker Desktop with Docker Compose, if using containers

### Local development (PowerShell)

1. Clone the repository and create a virtual environment:

   ```powershell
   git clone https://github.com/ToobaAttaria/cadral-ops-agent.git
   Set-Location cadral-ops-agent
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r backend\requirements.txt
   python -m pip install pytest
   ```

2. Create private local environment files. Set values in the local files only;
   the names below are configuration names, not example credentials:

   ```powershell
   Copy-Item .env.example .env
   Copy-Item frontend\.env.example frontend\.env.local
   ```

   Configure the names you need:

   - Database and operator access: `DATABASE_URL`, `JWT_SECRET`,
     `JWT_ACCESS_TOKEN_MINUTES`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `AGENT_EMAIL`,
     `AGENT_PASSWORD`, `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_SAMESITE`,
     `CORS_ALLOWED_ORIGINS`.
   - Model provider and routing: `LLM_PROVIDER`, `LLM_API_KEY`,
     `GROQ_API_KEY`, `GEMINI_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`,
     `LLM_FALLBACK_PROVIDER`, `LLM_MIN_REQUEST_INTERVAL_SECONDS`, `ROUTER_MODE`.
   - Retrieval: `CHROMA_PATH`, `EMBEDDING_MODEL`, `RAG_MIN_SCORE`.
   - Optional email, reports, and alerts: `EMAIL_ADDRESS`,
     `EMAIL_APP_PASSWORD`, `EMAIL_POLL_INTERVAL_SECONDS`, `REPORT_RECIPIENT`,
     `REPORT_HOUR_UTC`, `SLACK_WEBHOOK_URL`.
   - Outbox and cost reporting: `OUTBOX_MAX_ATTEMPTS`,
     `OUTBOX_BASE_DELAY_SECONDS`, `OUTBOX_MAX_DELAY_SECONDS`,
     `OUTBOX_WORKER_INTERVAL_SECONDS`, `GROQ_INPUT_PRICE_PER_MILLION_USD`,
     `GROQ_OUTPUT_PRICE_PER_MILLION_USD`,
     `GEMINI_INPUT_PRICE_PER_MILLION_USD`,
     `GEMINI_OUTPUT_PRICE_PER_MILLION_USD`.
   - Frontend and Compose ports: `NEXT_PUBLIC_APP_URL`, `BACKEND_INTERNAL_URL`,
     `BACKEND_HOST_PORT`, `FRONTEND_HOST_PORT`.

   The sample `DATABASE_URL` targets the Compose `/data` volume. For local
   development, change `DATABASE_URL` to a writable local SQLite database
   path. Set provider credentials only in `.env`; keep all credentials out of
   source control. Configure email and Slack only if you intend to use those
   integrations.

   Local Next.js development proxies API requests to `http://localhost:8000`.
   Docker Compose builds the frontend proxy target as the internal `backend`
   service, so the browser never needs a public backend URL.

3. Build the local RAG index from the checked-in sources:

   ```powershell
   python -m backend.rag.ingest
   ```

   Ingestion reads from `data/pdf/`, `data/web/`, `data/docs/`, and
   `data/csv/`, and writes the index at `CHROMA_PATH`. The embedding model may
   need to be downloaded on first use.

4. Start the API and frontend in separate PowerShell terminals:

   ```powershell
   python -m uvicorn backend.main:app --reload --port 8000
   ```

   ```powershell
   Set-Location frontend
   npm ci
   npm run dev
   ```

   The API initializes the database and configured operator accounts at
   startup. The local frontend serves the customer chat and operator
   dashboard.

## Docker Compose

After creating and configuring `.env` as above, the documented Compose command
is:

```powershell
docker compose up --build
```

Compose defines the API, frontend, outbox worker, daily report scheduler, and
email poller. **Review the email and report configuration before starting the
stack:** the poller and scheduler can deliver real messages when configured.
Compose uses a persistent named volume for its SQLite database. See
[docs/deploy.md](./docs/deploy.md) for deployment details.

## Tests and evaluation

Run the unit tests from the repository root with the project virtual
environment active:

```powershell
python -m pytest -q
```

The one-command offline evaluation runs the deterministic synthetic fixture
suite without model-provider calls:

```powershell
python -m evals.run_evals --offline
```

The runner writes `evals/results/latest.json` and `evals/results/latest.md`,
replacing those files. Back them up first if you need to preserve the current
reports. `--live` makes real model-provider requests; it is not the offline
command above.

The latest authorized live evaluation scored **88.3% (53/60)** against an
80% threshold, with a **68.8% citation rate**. Seven cases failed, mostly
because provider retries and fallback failed; see the
[latest report](./evals/results/latest.md) and [STATUS.md](./docs/STATUS.md)
for case-level results and causes. Provider cost was unavailable because live
provider prices were not configured.

The RAG cutoff (`RAG_MIN_SCORE`, currently defaulting to -7.0) was changed from
1.5 after inspecting evaluation failures and retrieval scores. The current
score is therefore a post-tuning result, not an untouched holdout measurement.

## Results and project notes

- [Technical write-up](./docs/WRITEUP.md) — architecture, trade-offs,
  evaluation, fine-tuning, and limitations.
- [Latest evaluation report](./evals/results/latest.md) — score and
  per-case results.
- [Fine-tuning results](./finetune/results.md) — stored offline benchmark
  results. The adapter is not active in the application.
- [Assessment status](./docs/STATUS.md) — requirement-by-requirement evidence.

Live demo: [Cadral customer operations demo](https://drench-sizzling-skid.ngrok-free.dev).
The demo runs from the author's laptop through ngrok and is available only
while that computer and the app are running. Demo login details are sent
privately to reviewers; they are not included in this repository.

See the [technical write-up](./docs/WRITEUP.md) for the assessment
requirements table, author-tested manual scenarios, and known limitations.
