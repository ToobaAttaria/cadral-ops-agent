# Cadral AI Operations Agent - Architecture

## 1. System Overview

Cadral is a small, modular operations platform. The API receives normalised messages from web chat or email adapters, persists conversations, routes to a specialist, retrieves evidence or calls tools, produces a governed response, and records every step for the dashboard and evaluation system.

Phase 6A implements synchronous `POST /chat` handling for web chat and a Gmail
IMAP poller. Phase 6B persists email replies, Slack alerts, and failed LLM calls
in a database-backed outbox with bounded exponential retries. Phase 6C builds
daily management reports and queues HTML/plain-text email through the same
outbox. Phase 7A adds seeded admin/agent accounts, JWT authentication, and a
role-aware Next.js login/dashboard shell. Phase 7B adds protected conversation
list/detail APIs, a public SSE web-chat route, and a polling conversation
workspace. Phase 7C adds protected agent traces and human reply review. Phase
7D adds administrator-only date-range analytics APIs and dashboard charts.
Phase 8 reuses feedback, message, and trace records for bounded specialist
examples, reviewable prompt-rule suggestions, and de-identified training
exports; no schema migration is required. Phase 9 adds a synthetic evaluation
suite, offline fixture and live-provider runners, resumable reports, and
per-agent-request latency, token, and estimated-cost persistence.

The system uses the following control principles:

- deterministic routing and tool safety checks;
- source-grounded answers with citations;
- persistent jobs and replay for external failures;
- human approval for sensitive actions and dashboard corrections;
- no silently inferred or invented order information;
- cost and latency telemetry on every model call;
- synthetic eval gates and privacy-safe score reports;
- versioned prompts, retrieval data, feedback, and fine-tuning datasets.

## 2. Application Flow

```text
Customer message
  -> Channel adapter (web chat / email)
  -> API ingestion and conversation persistence
  -> Shared memory and customer-history lookup
  -> Router agent
      -> Support specialist
      -> Orders specialist
      -> Escalation specialist
  -> Support: hybrid retrieval -> rerank -> grounded generation
  -> Orders: validated tool call -> database lookup/update -> response
  -> Escalation: summary -> human handoff -> Slack alert
  -> Response and citations/actions persisted
  -> Dashboard conversation and agent trace
  -> Streamed or delivered response
  -> Human approve/edit/reject
  -> Feedback store
  -> De-identified, route-matched prompt examples
  -> Suggested rules (admin review) -> approved rules file
  -> Explicitly eligible retraining dataset exports
  -> Evaluation -> gated activation
```

Detailed step order:

1. A channel adapter validates and normalises the incoming message.
2. The API creates or resumes a conversation and writes the user message before calling external services.
3. The router loads shared conversation memory and relevant customer history.
4. The router selects support, orders, or escalation and records its reasoning category and confidence.
5. The support specialist runs BM25 and vector retrieval, merges and reranks results, and generates only with retrieved evidence.
6. The orders specialist validates identifiers and permissions, invokes real order tools, and never states a result unless a tool or database call returns it.
7. The escalation specialist prepares a summary and creates a durable escalation task before sending a Slack alert.
8. Cadral stores the final response, citations, trace, cost, latency, tool results, and outcome.
9. The dashboard streams or refreshes the conversation and exposes approval/edit/reject actions.
10. Human feedback is persisted and passed through evaluation before changing prompts or retraining data.
11. The specialist retrieves up to three similar approved/edited examples or
    rejection notes; only the separate administrator-approved rules file is
    loaded as prompt guidance.
12. Learning and export CLIs never activate rules or train models; dataset
    exports require explicit feedback eligibility and are de-identified.

## 3. Architecture Diagram

```mermaid
flowchart LR
    C1[Web Chat] --> IA
    C2[Email IMAP] --> IA

    IA --> API[FastAPI API]
    API --> DB[(Supabase or SQLite)]
    API --> MEM[Conversation and Customer Memory]

    API --> ROUTER[Router Agent]
    ROUTER --> SUPPORT[Support Specialist]
    ROUTER --> ORDERS[Orders Specialist]
    ROUTER --> ESCALATE[Escalation Specialist]

    SUPPORT --> BM25[BM25 Keyword Search]
    SUPPORT --> VECTOR[ChromaDB Vector Search]
    BM25 --> FUSE[Merge and Deduplicate]
    VECTOR --> FUSE
    FUSE --> RERANK[Cross-Encoder Reranker]
    RERANK --> LLM[Groq or Gemini]

    ORDERS --> TOOLS[Validated Order Tools]
    TOOLS --> DB
    ESCALATE --> DB
    ESCALATE --> SLACK[Slack Webhook]

    LLM --> API
    ORDERS --> API
    ESCALATE --> API

    API --> OUT[Channel Delivery]
    OUT --> C1
    OUT --> C2

    API --> DASH[Next.js Dashboard]
    DASH --> AUTH[Admin / Agent Login]
    DASH --> DB
    DASH --> FEEDBACK[Feedback Store]
    FEEDBACK --> LOOP[Prompt Examples / Training Dataset]
    LOOP --> EVAL[Automated Evals]
    EVAL --> LOOP

    API --> JOBS[Scheduled Jobs]
    JOBS --> EMAIL[Management Email]
    JOBS --> SLACK
    API --> MONITOR[Cost and Latency Logs]
```

## 4. Component Responsibilities

### API and Ingestion

- FastAPI HTTP and webhook endpoints.
- Idempotency keys prevent duplicate channel messages or tool actions.
- Pydantic request/response validation and typed internal records.
- Short-lived JWTs authenticate operators; role dependencies distinguish admin
  from admin/agent access. Customer `POST /chat` and `POST /api/v1/chat/stream`
  remain public. Conversation list/detail endpoints require an admin or agent.
- Dashboard browser sessions use HttpOnly cookies. Browser API calls use
  same-origin `/api/...` paths, which Next.js rewrites to the internal backend
  service; the chat stream has a pass-through route handler to preserve SSE
  chunking. `BACKEND_INTERNAL_URL` is used by the Next.js server, not exposed to
  browser code. Direct cross-origin API clients remain controlled by CORS.
- FastAPI Swagger, ReDoc, and OpenAPI HTTP endpoints are disabled; the Python
  `app.openapi()` method remains available for internal schema generation.
- Conversation list filtering, latest-message previews, details, and message
  status/timestamps use the existing schema; no migration is required.
- Conversation traces are paginated per assistant reply and expose safe
  tool summaries, citations, router/specialist steps, latency, token usage, and
  estimated cost. Admin and agent-only review endpoints persist feedback and
  deliver approved/edited pending replies through their channel. Approve, edit,
  and reject actions on an already-sent reply are feedback-only: the customer-
  visible message and sent status are preserved, and no additional delivery is
  queued.
  Conversation details expose the saved review action to prevent repeat controls.
- Administrator-only analytics summary and daily timeseries endpoints use
  inclusive UTC date ranges and existing conversation, trace, feedback,
  escalation, and refund data. Shared report helpers keep accuracy,
  response-time, and token-cost calculations consistent with daily reports.
- Auto-resolution is the share of all conversations with a sent/queued AI
  reply and no escalation, human review, rejection, or failed trace/tool/
  delivery, or conversation marked failed. It is an operational proxy, not
  customer-confirmed resolution.
- Email replies awaiting review persist their recipient and threading metadata
  before inbound mail is marked read. Approval enqueues delivery through the
  existing outbox. Web replies remain queued until the client acknowledges
  receipt; review-pending drafts are withheld from public responses and streams.
  Phase 7C adds nullable email metadata through a backward-compatible migration.
- SSE emits only after the normal response passes existing validation and is
  persisted, then sends the saved text as incremental token events. The public
  reply queue and acknowledgement use the conversation ID as a capability and
  only expose queued web replies.

### Router

- Classifies support, orders, and escalation intents.
- Uses a fine-tuned 1B-3B model only for a constrained classification/tone task when validated.
- Falls back to a Groq or Gemini model or a deterministic rule set on provider failure.
- Emits an explicit route, confidence, and reason.
- [LLMClient](../backend/llm/client.py) spaces request starts by provider
  (one second by default), retries transient failures with bounded exponential
  backoff, and tries Gemini after Groq retries are exhausted. The same prompt,
  conversation context, and tool schemas are sent to Gemini; this is an
  intentional cross-provider data transfer and must be disclosed to users.

### Support Specialist

- Runs hybrid retrieval and reranking.
- Generates only from accepted retrieved chunks.
- Adds source, document, and section/page citations.
- Refuses with "I don't know" when evidence is missing or contradictory.

### Orders Specialist

- Calls allowlisted tools such as order lookup and approved refund request.
- Uses database transactions and an action audit record.
- Applies refund limits and role/approval checks.
- Returns only tool-confirmed status and identifiers.

### Escalation Specialist

- Detects anger, fraud/risk, account safety, or unsupported sensitive requests.
- Creates a durable escalation with a concise customer summary.
- Queues a Slack alert with customer, channel, summary, and conversation ID.
- Missing or failing webhook delivery stays in the outbox and never blocks chat.

### Data and Memory

- Supabase is preferred for a live hosted deployment.
- SQLite is the local/Docker-free-tier fallback and demo database.
- Conversation state includes message records and a bounded rolling summary;
  edited replies retain their original text in the feedback audit.
- Customer history is separate from conversation memory and must be access-controlled.

### Dashboard

- Next.js authenticated UI for admin and agent roles.
- Public `/chat` submits `channel="web"` requests, renders SSE token events
  plus persisted citations, polls for approved replies, and acknowledges
  receipt without requiring operator login. The customer email is remembered
  in that browser's local storage.
- Protected Conversations workspace filters/paginates the inbox, refreshes the
  list every five seconds, and receives selected-conversation snapshots over
  authenticated SSE.
- Each assistant reply displays its trace; pending replies offer approve, edit,
  and reject controls with persisted success/error status.
- Already-sent replies offer Approve, Edit, and Reject as feedback-only actions; the
  original customer-visible message is not changed or resent.
- Conversation snapshots stream when persisted messages or statuses change;
  LLM generation is not token-streamed from the provider.
- Agent trace, retrieved chunks, tool calls, model, cost, and latency.
- Approve/edit/reject feedback controls.
- Administrator analytics includes 7/30-day presets, KPI cards, and charts for
  router-category counts, accuracy, channel volume, cost per conversation,
  response time, auto-resolution availability, escalations, and refunds.
- The Analytics feedback-learning card shows review counts, the eligible
  de-identified example pool, per-prompt cap, and last learn run.

### Automation

- `python -m backend.reports.daily` builds the previous UTC day's management
  report; `--date` selects a date, `--dry-run` prints without sending, and
  `--loop` schedules daily sends at `REPORT_HOUR_UTC`.
- Email replies, Slack alerts, and failed LLM requests use persisted outbox records.
- Daily report email uses `kind=email`, the `REPORT_RECIPIENT` destination, and
  a date-keyed idempotency value.
- `python -m backend.workers.outbox` retries due work with bounded exponential
  backoff, max attempts, idempotency keys, and lease-based claims.
- Successful LLM retries are stored in the outbox result for review; they do not
  silently replace a customer reply.
- Job runs and delivery failures remain visible in the dashboard/logs.
- `python -m backend.feedback.learn` writes review-only suggestions; administrators
  manually copy approved bullets into `data/feedback/approved_rules.md`.
- `python -m backend.feedback.export_dataset` exports eligible de-identified
  router and edited-reply records. Generated datasets and suggestions are
  ignored by Git; the approved runtime rule file is tracked.

## 5. Failure and Reliability Rules

No incoming message, feedback item, escalation, or tool action is lost because of a transient API failure.

- Write the canonical event to the database before invoking external providers.
- Use idempotency keys for ingestion and tool execution.
- Store provider calls and responses in an auditable request log.
- Retry only transient failures: rate limits, timeouts, temporary network errors, and 5xx responses.
- Do not retry authentication errors, invalid input, or policy violations.
- Use a maximum retry count and bounded backoff.
- Move exhausted jobs to a dead-letter/replay queue with an operator-visible reason.
- For model outages, return a bounded fallback or durable "needs human review" state; never fabricate an answer.
- For tool outages, state that the status could not be confirmed and create or preserve a human follow-up.
- Database writes use transactions where correctness depends on multiple tables.

## 6. Folder and File Structure

```text
cadral-ops-agent/
  README.md
  docker-compose.yml
  .env.example
  .gitignore
  pyproject.toml
  package.json

  docs/
    task.md
    prd.md
    architecture.md
    rules.md

  backend/
    app/
      __init__.py
      main.py
      config.py
      api/
        __init__.py
        chat.py
        conversations.py
        dashboard.py
        feedback.py
        auth.py
    auth.py
    outbox.py
    reports/
      daily.py
    workers/
      outbox.py
    channels/
      email_poll.py
      email_delivery.py
      agents/
        __init__.py
        base.py
        router.py
        support.py
        orders.py
        escalation.py
      rag/
        __init__.py
        ingestion.py
        chunking.py
        embeddings.py
        hybrid_retrieval.py
        reranker.py
        citations.py
      tools/
        __init__.py
        order_lookup.py
        refund.py
        record_update.py
      memory/
        __init__.py
        conversation.py
        customer.py
      models/
        __init__.py
        database.py
        schemas.py
      services/
        __init__.py
        llm.py
        fine_tuned_classifier.py
        analytics.py
        reporting.py
        notifications.py
      jobs/
        __init__.py
        scheduler.py
        daily_report.py
        retry_worker.py
      observability/
        __init__.py
        logging.py
        metrics.py
        tracing.py
      security/
        __init__.py
        auth.py
        permissions.py
      db/
        migrations/
          phase6_outbox_delivery.py
          phase7c_email_review_context.py
        seed/
        schema.sql
    tests/
      test_phase6b_outbox.py
      test_router.py
      test_rag.py
      test_tools.py
      test_api.py
      test_failures.py
    Dockerfile

  frontend/
    app/
      login/
      dashboard/
        conversations/
        analytics/
    components/
      dashboard-shell.tsx
    lib/
      api.ts
    package.json
    next.config.js
    tsconfig.json
    src/
      app/
        layout.tsx
        page.tsx
        login/
          page.tsx
        conversations/
          page.tsx
          [id]/
            page.tsx
        analytics/
          page.tsx
      components/
        ConversationStream.tsx
        AgentTrace.tsx
        ReplyActions.tsx
        AnalyticsCards.tsx
        EscalationBanner.tsx
      lib/
        api.ts
        auth.ts
        types.ts
      styles/
        globals.css
    Dockerfile

  data/
    raw/
      pdf/
      web/
      products.csv
    processed/
    index/
      chroma/
    feedback/
    fixtures/

  evals/
    test_set/
      routing.jsonl
      rag.jsonl
      tools.jsonl
      escalation.jsonl
      unknown.jsonl
    run_evals.py
    metrics.py
    report.py
    README.md
    requirements.txt

  finetune/
    README.md
    prepare_dataset.py
    train.py
    evaluate.py
    compare_base.py
    configs/
      lora.yaml
      training.yaml
    datasets/
      train.jsonl
      validation.jsonl
      test.jsonl
    results/

  docker/
    backend.Dockerfile
    frontend.Dockerfile
    worker.Dockerfile
```

## 7. Final Tech Stack

| Area | Technology |
|---|---|
| Backend API | Python, FastAPI, Pydantic |
| Primary large-model providers | Groq and Google Gemini, free tiers only |
| Open-source fine-tuned model | 1B-3B parameter open-source model for classification/tone |
| Vector database | ChromaDB |
| Keyword search | BM25 |
| Reranking | Free local cross-encoder reranker |
| Embeddings | Free local or provider embedding option within quota |
| Database | Supabase PostgreSQL or SQLite |
| Frontend | Next.js, React, TypeScript |
| Authentication | Supabase Auth or framework-compatible role/session auth |
| Chat channel | Next.js web chat |
| Web channel | Next.js web chat |
| Email | Gmail IMAP and SMTP |
| Escalations and errors | Slack incoming webhook |
| Background schedule | FastAPI background worker or hosting cron |
| Backend deployment | Render free tier or Docker-compatible hosting |
| Frontend deployment | Vercel free tier |
| Containers | Docker and Docker Compose |
| Testing/evals | pytest and Python scripts |
| Logging/metrics | Structured JSON logs and database-backed metrics |

The live implementation must select providers and quotas deliberately. API keys, database URLs, webhook URLs, and SMTP credentials stay in environment variables. No paid-only feature may be required for the demo.

## 8. Data Model

Minimum persistent entities:

- `users`: id, role, email, status
- `customers`: id, external_identity, redacted profile fields
- `conversations`: id, customer_id, channel, status, timestamps
- `messages`: id, conversation_id, role, content, channel, timestamp
- `agent_runs`: id, conversation_id, message_id, router decision, specialist, model, status
- `trace_steps`: id, agent_run_id, step, input_summary, output_summary, duration, cost
- `retrieval_chunks`: id, agent_run_id, document_id, chunk_id, rank, rerank_score
- `tool_calls`: id, agent_run_id, tool_name, request_hash, result_status, audit fields
- `feedback`: id, message_id, action, original, edited, reason, reviewer_id, timestamp
- `escalations`: id, conversation_id, reason, summary, status, assigned_to
- `jobs`: id, job_type, payload, status, attempt_count, next_attempt_at
- `outbox`: id, kind, destination, payload, status, attempt_count, max_attempts,
  idempotency_key, next_attempt_at, lease_until, last_error, result_json
- `provider_requests`: id, provider, model, tokens, estimated_cost, latency, status
- `eval_runs`: id, suite_version, model_version, score, report_path, timestamp

Sensitive fields are encrypted or omitted as required and are never written into logs or generic chat traces.

## 9. Security and Access

- Password or provider auth, secure cookies or short-lived sessions, and role checks.
- Admin and agent roles only for dashboard access.
- The orders tools require server-side permission and policy checks in addition to UI controls.
- Refund endpoints use limits, confirmation state, audit trails, and idempotency.
- CORS, webhook signatures, rate limits, and input-size limits.
- Secrets are read only from environment variables.
- Personal data is redacted from training and diagnostic data.
- Logs exclude raw credentials, full payment data, and unnecessary customer details.
