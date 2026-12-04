# Cadral AI Operations Agent

Cadral is a multi-agent AI operations system for a UK e-commerce company. It routes customer messages to specialist agents, answers factual questions with cited RAG evidence, performs guarded order tools, escalates risky conversations, captures human feedback, and reports operational performance to management.

## Overview

- Receives messages from web chat and email.
- Routes support, order, and escalation requests.
- Uses hybrid BM25 and ChromaDB retrieval with reranking.
- Executes real database-backed order tools with refund limits and audit records.
- Streams assistant responses and agent traces to a Next.js dashboard.
- Persists human approve/edit/reject feedback.
- Runs scheduled management reports and Slack alerts.
- Uses a fine-tuned 1B-3B classifier for bounded routing/tone tasks.
- Runs at least 50 automated eval cases from one command.
- Is Dockerised and deployable on free-tier hosting.

## Architecture

```mermaid
flowchart LR
    C[Web Chat / Gmail Email] --> API[FastAPI API]
    API --> ROUTER[Router Agent]
    ROUTER --> SUPPORT[Support Agent]
    ROUTER --> ORDERS[Orders Agent]
    ROUTER --> ESCALATION[Escalation Agent]

    SUPPORT --> BM25[BM25]
    SUPPORT --> VECTOR[ChromaDB]
    BM25 --> RERANK[Hybrid Merge + Reranker]
    VECTOR --> RERANK
    RERANK --> LLM[Groq / Gemini]

    ORDERS --> TOOLS[Validated Order Tools]
    TOOLS --> DB[(Supabase or SQLite)]
    ESCALATION --> DB
    ESCALATION --> SLACK[Slack Webhook]

    API --> DB
    API --> DASH[Next.js Dashboard]
    DASH --> FEEDBACK[Feedback Store]
    FEEDBACK --> LOOP[Prompt Examples / Training Dataset]
    LOOP --> EVAL[Automated Evals]
    EVAL --> LOOP

    API --> JOBS[Scheduler / Retry Worker]
    JOBS --> EMAIL[Management Email]
    JOBS --> SLACK
```

Detailed design documents:

- [Task specification](docs/task.md)
- [Product requirements](docs/prd.md)
- [Architecture](docs/architecture.md)
- [Database schema](docs/database.md)
- [Agent system](docs/agents.md)
- [REST API](docs/api.md)
- [Build phases](docs/phases.md)
- [Dashboard design](docs/design.md)
- [Coding rules](docs/rules.md)

## Features

### Multi-Agent Operations

- Router with support, orders, escalation, and human-review paths.
- Shared conversation history and permitted customer history.
- Agent trace with route, specialist, tools, model, latency, and cost.

### Grounded RAG

- PDF, web page, and product CSV ingestion.
- At least 20 documents.
- BM25 keyword search plus ChromaDB vector search.
- Cross-encoder reranking.
- Source/page/URL citations.
- Exact `"I don't know"` response when evidence is insufficient.

### Real Order Tools

- `get_order_status`
- `issue_refund`
- `update_order`

Refund and status operations use validation, ownership checks, idempotency, audit records, and configured limits.

### Human Feedback Loop

- Approve, edit, or reject dashboard replies.
- Preserve original and final text.
- Generate reviewed few-shot examples and retraining candidates.
- Evaluate improvements before activation.

### Automation and Monitoring

- Web chat and Gmail email ingestion.
- Slack alerts for escalations and failures.
- Daily management email.
- Durable retry/outbox records.
- Token cost and latency tracking.

### Dashboard

- Agent/admin login and a protected role-aware navigation shell.
- Analytics navigation is shown only to admins.
- Conversation and analytics workspaces are planned follow-up screens.

## Tech Stack

| Area | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic |
| AI providers | Groq and Gemini free tiers |
| Fine-tuning | 1B-3B open-source model, LoRA/PEFT on Google Colab |
| Vector search | ChromaDB |
| Keyword search | BM25 |
| Reranking | Free cross-encoder reranker |
| Database | Supabase PostgreSQL or SQLite |
| Frontend | Next.js, React, TypeScript |
| Channels | Web chat and Gmail email |
| Alerts | Slack incoming webhook |
| Deployment | Docker, Render free tier, Vercel free tier |
| Evals | Python runner and pytest |
| Scheduling | Hosting cron or APScheduler |

## Repository Structure

```text
.
├── backend/
├── docs/
├── evals/
├── finetune/
├── frontend/
├── data/
├── docker-compose.yml
├── .env.example
└── README.md
```

## Prerequisites

- Python 3.11+
- Node.js 20.9+
- Docker and Docker Compose
- Optional accounts: Groq, Gemini, Slack, Gmail, Supabase
- Optional Google Colab account for fine-tuning

## Local Setup

1. Clone the repository:

```bash
git clone <repository-url>
cd cadral-ops-agent
```

2. Copy and fill environment variables:

```bash
cp .env.example .env
```

3. Install backend dependencies and configure operator accounts. Set a random
   `JWT_SECRET` with at least 32 bytes, plus both email/password pairs:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

The backend seeds configured admin and agent users at startup; passwords are
stored as bcrypt hashes. `POST /chat` remains public for customers.

4. Start the backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

5. Configure and start the frontend:

```powershell
Copy-Item frontend\.env.example frontend\.env.local
Set-Location frontend
npm install
npm run dev
```

The dashboard will normally run at `http://localhost:3000`; the API will run at `http://localhost:8000`.

## Environment Variables

| Variable | Required | Purpose |
|---|---:|---|
| `GROQ_API_KEY` | For Groq | Large-model generation and fallback |
| `GEMINI_API_KEY` | For Gemini | Gemini provider fallback |
| `DATABASE_URL` | Yes | SQLite or PostgreSQL connection |
| `SUPABASE_URL` | For Supabase | Hosted database/API URL |
| `SUPABASE_ANON_KEY` | For Supabase | Browser-safe public access key |
| `SUPABASE_SERVICE_ROLE_KEY` | For Supabase | Server-only key; never expose to frontend |
| `SLACK_WEBHOOK_URL` | For alerts | Escalation and system error alerts |
| `EMAIL_ADDRESS` | For Gmail intake/replies | Gmail account address |
| `EMAIL_APP_PASSWORD` | For Gmail intake/replies | Gmail app password; keep secret |
| `EMAIL_POLL_INTERVAL_SECONDS` | Optional | Background poll interval (default 60) |
| `JWT_SECRET` | Yes | Random signing key (at least 32 bytes) |
| `JWT_ACCESS_TOKEN_MINUTES` | Optional | Short-lived operator token duration (default 30) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Yes | Provision the administrator account |
| `AGENT_EMAIL` / `AGENT_PASSWORD` | Yes | Provision the agent account |
| `AUTH_COOKIE_SECURE` | Production | Require HTTPS for the HttpOnly auth cookie |
| `AUTH_COOKIE_SAMESITE` | Optional | Cookie SameSite policy; use `none` with secure cookies for cross-site deployment |
| `NEXT_PUBLIC_API_URL` | Yes | Browser-accessible backend URL |
| `NEXT_PUBLIC_APP_URL` | For deployment | Dashboard public URL |
| `ENVIRONMENT` | Yes | `development`, `test`, or `production` |
| `CORS_ALLOWED_ORIGINS` | Yes | Comma-separated frontend origins |
| `ORDER_REFUND_LIMIT_GBP` | Yes | Maximum automatic refund in GBP |
| `DAILY_REFUND_LIMIT_GBP` | Yes | Aggregate automatic refund limit |

Keep `.env` out of Git. `.env.example` contains names only.

## Run with Docker

Build and start the local demo:

```bash
docker compose up --build
```

Common services:

```text
backend:  http://localhost:8000
frontend: http://localhost:3000
database: local SQLite volume or configured Supabase
```

Stop and remove containers:

```bash
docker compose down
```

## Database Seed

The demo seed plan creates:

- 50 UK example customers;
- 40 products;
- 100 UK e-commerce orders;
- order items and realistic statuses;
- demo conversations, traces, feedback, and eval baselines.

Seeded identities and payment fields must use example data only.

## Run Evals

Run the 60-case synthetic suite offline (no API key or provider call):

```powershell
.\.venv\Scripts\python.exe -m evals.run_evals --offline
```

The runner writes `evals/results/latest.json` and `evals/results/latest.md`,
prints per-case outcomes, and exits non-zero when the overall score is below
the default 80% threshold. Use `--threshold 90` to override it or
`EVAL_MINIMUM_OVERALL` to set the default.

Use `--live` to evaluate the configured LLM provider. Live mode has bounded
retries, waits between requests, and persists progress after each case; resume
an interrupted run with `--live --resume`. Live runs use the real router,
support/RAG, orders/tools, and escalation pipeline against a temporary seeded
SQLite database; they do not call a payment gateway or deliver alerts. Use
`--limit 5` to run only the first five cases in either mode. Offline fixture
scores test the runner and are not live-model quality results.

The suite covers routing, support citations and unknowns, order tools and
ownership, refund limits, prompt injection, escalation risks, and out-of-scope
questions. It reports route/tool accuracy, citation rate, "I don't know"
correctness, escalation recall, overall pass rate, average/p95 latency, and
average cost per request and per conversation.
Requests from providers without configured prices are marked unavailable rather
than counted as free.

## Fine-Tuning Results

The final model comparison should use the same held-out test set and environment.

| Model | Route/Tone Accuracy | Median Latency | Estimated Cost/1K Requests | Use |
|---|---:|---:|---:|---|
| Base 1B-3B model | `[PLACEHOLDER]` | `[PLACEHOLDER]` | `[PLACEHOLDER]` | Not used for generation |
| Fine-tuned 1B-3B model | `[PLACEHOLDER]` | `[PLACEHOLDER]` | `[PLACEHOLDER]` | Route/tone classification |
| Rule fallback | `[PLACEHOLDER]` | `[PLACEHOLDER]` | £0 / local | Known high-risk patterns |
| Groq/Gemini fallback | `[PLACEHOLDER]` | `[PLACEHOLDER]` | `[PLACEHOLDER]` | Complex routing and generation |

Actual results must be copied from `finetune/results/` and not invented.

## Live Demo

- Live demo: `[PLACEHOLDER LIVE DEMO URL]`
- Demo video: `[PLACEHOLDER 3-4 MINUTE VIDEO URL]`

The demo should show:

1. customer support RAG with citations;
2. order status lookup;
3. one guarded refund or human approval;
4. escalation to a human;
5. web chat and email handling;
6. agent trace;
7. approve/edit/reject feedback;
8. analytics and daily report;
9. Docker/deployment setup.

## Trade-Offs

### Free-Tier Reliability

Groq/Gemini quotas and cold-start hosting are limited. The system persists work before provider calls and uses bounded retries, a healthy-provider fallback, and human-review states.

### SQLite vs Supabase

SQLite is simple and reliable for local/Docker demos. Supabase/PostgreSQL is preferred for hosted data, concurrent dashboard users, and durable retry/outbox operations.

### Fine-Tuned Model vs RAG vs Large API

- Use fine-tuning only for low-cost route/tone classification.
- Use RAG for factual, company-specific answers.
- Use a large API model for complex generation and fallback classification.
- Never use fine-tuned or large API output as order status or refund proof.

### Reranking

A cross-encoder reranker improves relevance but adds CPU and latency. Cache and quantize if necessary; BM25 remains an exact-match fallback.

### Human-in-the-Loop

Cadral is autonomous in low-risk support and lookup, but sensitive or ambiguous actions stop for human review. This is safer and supports a credible demo than unrestricted autonomous execution.

## What Breaks at Scale

### Provider Quotas

At high volume, free API limits, concurrent request limits, and cold starts will cause throttling.

**Fix:** provider routing, caching, per-tenant quotas, queueing, and paid/sliding-scale capacity.

### ChromaDB and Reranking

A local ChromaDB process and cross-encoder may consume memory and become a single point of failure.

**Fix:** hosted vector storage, persistent model workers, GPU reranking, and cached embeddings/results.

### Database Connections

SQLite can block under concurrent writes and is unsuitable for multiple hosted replicas.

**Fix:** Supabase/PostgreSQL, connection pooling, and read replicas. A database-backed
outbox worker is implemented for email replies, Slack alerts, and failed LLM calls.

### Polling and SSE Fan-Out

Concurrent live conversations can overwhelm one application instance.

**Fix:** Redis/pub-sub or managed streaming, resumable event IDs, and token/connection limits.

### Webhook Retry Flood

Retries can duplicate channel or tool operations.

**Fix:** provider signatures, idempotency keys, deduplicated outboxes, terminal
failure review, and bounded backoff.

### Feedback and Retraining

Uncontrolled feedback can poison prompts or training data.

**Fix:** redaction, deduplication, reviewer eligibility, eval gates, dataset versioning, and rollback.

### Analytics Volume

Request-level metrics can grow faster than operational dashboards.

**Fix:** aggregated daily/rolling tables, partitioning, retention policies, and a warehouse export.

## Deployment

### Backend

Deploy the FastAPI backend to Render or another Docker-compatible free-tier host. Configure health checks, environment variables, migrations, and persistent storage.

### Frontend

Deploy Next.js to Vercel and set `NEXT_PUBLIC_API_URL` to the public backend URL.

### Channels

Enable IMAP in Gmail and configure an app password using the `EMAIL_ADDRESS` and
`EMAIL_APP_PASSWORD` environment variables. Start one-shot
email polling with `.\.venv\Scripts\python.exe -m backend.channels.email_poll`
or add `--loop` for continuous polling. Web chat is available through `POST /chat`
with `channel: "web"`. Email replies, Slack alerts, and failed LLM calls are
persisted in the outbox; run
`.\.venv\Scripts\python.exe -m backend.workers.outbox` once or pass `--loop` to
retry due items continuously. A successful asynchronous LLM retry is stored for
review and does not automatically replace a customer-facing fallback.

### Daily Management Report

Set `REPORT_RECIPIENT` to the management email address and `REPORT_HOUR_UTC` to
the desired UTC hour (0-23). The one-shot command reports the previous complete
UTC day by default; `--date YYYY-MM-DD` selects a specific day, and `--dry-run`
prints the plain-text report without queuing email:

```powershell
.\.venv\Scripts\python.exe -m backend.reports.daily --dry-run
.\.venv\Scripts\python.exe -m backend.reports.daily --date 2026-12-02
```

For deployment, configure a hosting cron/scheduled job to run
`python -m backend.reports.daily` once per day at `REPORT_HOUR_UTC` (UTC), and
keep `python -m backend.workers.outbox --loop` running to retry undelivered
reports. Alternatively, run the report scheduler continuously with
`python -m backend.reports.daily --loop`. The date-keyed outbox prevents a
second send for the same report date.

### Database

For hosted demos, use Supabase or a managed PostgreSQL service. Use SQLite only for local, single-process, or reproducible demo builds.
