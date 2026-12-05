# Cadral REST API

## 1. Conventions

All endpoints are under `/api/v1` unless noted. JSON uses UTF-8 and ISO 8601 UTC timestamps such as `2026-12-03T12:30:00Z`.

Authentication uses a short-lived JWT in an HttpOnly cookie for the browser or a
Bearer token for API clients. Every protected endpoint validates the user's
active database record and role on the server. Configure `JWT_SECRET` with at
least 32 random bytes; access tokens expire after `JWT_ACCESS_TOKEN_MINUTES`
(30 minutes by default).

Roles:

- `agent`: conversation review and permitted operations.
- `admin`: all agent operations plus users and system administration.

Standard errors:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable message",
    "details": {},
    "request_id": "req_01..."
  }
}
```

Common status codes:

- `200 OK`
- `201 Created`
- `202 Accepted`
- `400 Bad Request`
- `401 Unauthorized`
- `403 Forbidden`
- `404 Not Found`
- `409 Conflict`
- `422 Unprocessable Entity`
- `429 Too Many Requests`
- `503 Service Unavailable`

Mutating requests may include `Idempotency-Key`. Incoming channel messages, refund calls, and message delivery use idempotency keys. Retries are limited and safe failures are persisted.

## 2. Health

### `GET /health`

Public health endpoint.

Response `200`:

```json
{
  "status": "healthy",
  "database": "connected",
  "retriever": "ready",
  "provider": "ready",
  "timestamp": "2026-12-03T12:30:00Z"
}
```

During partial failure, return `503` instead of claiming full health:

```json
{
  "status": "degraded",
  "database": "connected",
  "retriever": "ready",
  "provider": "unavailable",
  "timestamp": "2026-12-03T12:30:00Z"
}
```

Auth: none.

## 3. Authentication

### `POST /api/v1/auth/login`

Request:

```json
{
  "email": "agent@example.co.uk",
  "password": "..."
}
```

Response `200`:

```json
{
  "access_token": "jwt_or_session_token",
  "token_type": "bearer",
  "expires_at": "2026-12-03T13:30:00Z",
  "user": {
    "id": "usr_01...",
    "email": "agent@example.co.uk",
    "display_name": "Demo Agent",
    "role": "agent"
  }
}
```

Auth: none. Roles: none.

The login response also sets the `cadral_access_token` HttpOnly cookie. The
frontend uses this cookie with credentialed requests and does not persist the
returned access token in browser storage. Set `AUTH_COOKIE_SECURE=true` for
HTTPS deployments; cross-site frontend/API deployments must use
`AUTH_COOKIE_SAMESITE=none` together with the secure cookie setting.

Invalid credentials return `401`; missing JWT configuration returns `503`.

### `POST /api/v1/auth/logout`

Request: empty or `{}`.

Response `204`: no body.

Auth: clears the current session cookie.

### `GET /api/v1/auth/me`

Response `200`:

```json
{
  "id": "usr_01...",
  "email": "agent@example.co.uk",
  "display_name": "Demo Agent",
  "role": "agent",
  "is_active": true
}
```

Auth: Bearer token or `cadral_access_token` cookie. Roles: agent, admin.

Invalid, expired, inactive-user, or role-stale tokens return `401`. A valid user
without the required role receives `403`. Role dependencies are available for
future admin-only and admin/agent endpoints. `POST /chat` remains public for
customer messages.

## 4. Chat

### `POST /chat` (public customer web chat)

Synchronously creates or resumes a conversation, persists the customer message,
routes it to a specialist, and returns the reply and trace. Dashboard JWT
authentication does not apply to this customer-facing route.

Request:

```json
{
  "channel": "web",
  "customer_email_or_id": "customer@example.co.uk",
  "text": "Where is order CAD-UK-100001?",
  "conversation_id": "optional-existing-conversation-id",
  "idempotency_key": "optional-client-key"
}
```

`channel` is `web` or `email`; the default remains `webchat` for existing
clients, and `webchat` is accepted as a legacy alias.
Customer identity, conversation ID, and idempotency key are optional. The
`Idempotency-Key` header may be used instead of the body field; conflicting
values return `422`.

Response `200`:

```json
{
  "conversation_id": "conversation-id",
  "message_id": "assistant-message-id",
  "route": "support",
  "reply": {
    "text": "You have 30 days to return an item [1].",
    "citations": [
      {
        "id": "chunk-id",
        "source": "data/docs/returns.md",
        "page": null,
        "snippet": "..."
      }
    ],
    "confidence": 0.9,
    "status": "success"
  },
  "trace": {
    "steps": [],
    "tool_calls": [],
    "tokens": {"prompt": 20, "completion": 10, "total": 30},
    "latency_ms": 850,
    "escalation_id": null,
    "router_error": null
  }
}
```

The response is completed synchronously. Invalid input returns `422`, an
unknown conversation returns `404`, identity/channel conflicts return `409`,
and database persistence failures return `503`.
Replies created for web chat remain `queued` until the browser confirms receipt
with the acknowledgement endpoint below. If a reply requires human review, the
response contains a generic pending-review notice rather than the private draft.

Auth: none. This is the public customer chat route; deployments should apply
appropriate abuse controls.

### `POST /api/v1/chat/stream`

Accepts the same request body and `Idempotency-Key` header as `POST /chat`,
then returns a Server-Sent Events response. It is public for the unauthenticated
web chat page. The normal chat pipeline validates citations and persists the
assistant message before the stream is opened; validated reply text is then
sent as incremental `token` frames so clients can render it progressively.
This intentionally does not expose unvalidated provider output.

SSE events:

```text
event: token
data: {"token":"The "}

event: done
data: {"conversation_id":"conv_01...","message_id":"msg_02...","status":"success","citations":[...]}
```

The stream closes after `done`. Input, conversation, or provider failures return
the same HTTP error statuses as `POST /chat` before streaming starts. Clients
can reconcile a dropped stream through `GET /api/v1/conversations/{id}`.
Replies requiring human review emit no `token` event and expose no draft text or
citations; their completion status is `pending_review`.

### `GET /api/v1/chat/{conversation_id}/replies`

Public web-chat delivery endpoint. The unguessable conversation ID is a
capability; this endpoint returns only queued assistant replies for that web
conversation, not its message history.

Response `200`:

```json
{
  "items": [
    {
      "id": "assistant-message-id",
      "text": "The approved final reply.",
      "status": "queued",
      "citations": []
    }
  ]
}
```

Pending-review drafts are not queued or returned. Unknown and non-web
conversations return `404`.

### `POST /api/v1/chat/{conversation_id}/replies/{message_id}/ack`

Public, idempotent acknowledgement that the web client received a queued reply.
The message must belong to the specified web conversation. A successful first
acknowledgement changes `delivery_status` to `sent`; repeats return `sent` with
`"idempotent": true`. A message not queued for web delivery returns `409`, and a
message from another conversation returns `404`.

## 5. Conversations

### `GET /api/v1/conversations`

Query parameters:

```text
status=open,pending_review,escalated,resolved,closed,failed
channel=web|email
assigned_to=usr_01...
search=CAD-UK
page=1
limit=50
```

Response `200`:

```json
{
  "items": [
    {
      "id": "conv_01...",
      "customer": {
        "id": "cus_01...",
        "display_name": "Alex Example"
      },
      "channel": "email",
      "status": "pending_review",
      "assigned_user_id": "usr_01...",
      "last_message_preview": "Where is my order?",
      "last_message_at": "2026-12-03T12:30:00Z",
      "created_at": "2026-12-03T12:25:00Z",
      "updated_at": "2026-12-03T12:30:00Z"
    }
  ],
  "page": 1,
  "limit": 50,
  "total": 1
}
```

Auth: bearer/session. Roles: agent, admin.

### `GET /api/v1/conversations/{conversation_id}`

Response `200`:

```json
{
  "id": "conv_01...",
  "customer": {
    "id": "cus_01...",
    "external_reference": "CUS-UK-0001",
    "display_name": "Alex Example",
    "risk_tier": "normal"
  },
  "channel": "email",
  "status": "pending_review",
  "summary": "Customer asked for the status of one shipped order.",
  "assigned_user_id": null,
  "created_at": "2026-12-03T12:25:00Z",
  "updated_at": "2026-12-03T12:30:00Z",
  "messages": [
    {
      "id": "msg_01...",
      "sender": "customer",
      "role": "customer",
      "content": "Where is order CAD-UK-100001?",
      "channel": "email",
      "status": "sent",
      "delivery_status": "sent",
      "review_action": null,
      "created_at": "2026-12-03T12:25:10Z"
    },
    {
      "id": "msg_02...",
      "sender": "assistant",
      "role": "assistant",
      "content": "Your order is in transit.",
      "channel": "email",
      "status": "sent",
      "delivery_status": "sent",
      "review_action": null,
      "created_at": "2026-12-03T12:25:12Z"
    }
  ]
}
```

Auth: bearer/session. Roles: agent, admin.

### `GET /api/v1/conversations/stream?conversation_id={id}`

Authenticated server-sent events for one selected conversation. The endpoint
emits a `conversation` event containing the current conversation snapshot when
its content changes, and sends keep-alive comments while idle. The event stream
updates the dashboard as persisted messages/statuses change; LLM generation
itself is still completed before the assistant message is stored.

Response content type: `text/event-stream`. Roles: agent, admin.

### `GET /api/v1/conversations/{conversation_id}/traces`

Query parameters: `page=1`, `limit=20` (maximum `100`).

Returns paginated assistant replies with the router decision/reason, specialist
steps, safe tool argument/result summaries, retrieved citations, latency, token
totals, and estimated cost in USD cents. `estimated_cost_available` is false
when provider pricing is unknown; consumers should not interpret the stored
zero as a free request in that case. Raw tool arguments/results and retrieved
snippets are not returned.

Auth: bearer/session. Roles: agent, admin.

## 6. Reply Review

### `POST /api/v1/messages/{message_id}/approve`

Request body is optional:

```json
{
  "reason": "Accurate and grounded"
}
```

Response `200`:

```json
{
  "feedback_id": "feedback-id",
  "action": "approved",
  "message_status": "queued",
  "delivery_status": "queued",
  "conversation_status": "open",
  "idempotent": false,
  "reviewer_id": "usr_01...",
  "reviewer_name": "Alex Agent",
  "original_text": "The original draft.",
  "final_text": "The original draft.",
  "reason": "Accurate and grounded"
}
```

Web replies are queued until the customer's browser acknowledges receipt through
the public web-reply endpoint; email replies are queued through the existing
outbox and delivered asynchronously. Repeating the same action returns the
existing feedback record without another queue operation.

### `POST /api/v1/messages/{message_id}/edit`

Request:

```json
{
  "text": "The order is with Royal Mail and is due tomorrow.",
  "reason": "Corrected the delivery estimate"
}
```

### `POST /api/v1/messages/{message_id}/reject`

Request:

```json
{
  "reason": "Unsupported claim about delivery"
}
```

For a pending reply, Edit follows the same web/email delivery behavior as
approval. Reject stores the reason and original text, leaves `final_text` null,
marks the reply rejected, and does not queue or send it. Pending replies are the
only ones that can be approved.

For an already-sent assistant reply, Approve, Edit, and Reject save feedback
only. The customer-visible message and sent status stay unchanged, and no new
delivery is queued. A sent-reply edit requires a reason; the corrected text is
stored in `feedback.final_text`. Conversation details expose the saved action as
`review_action` so the dashboard does not offer a second review after refresh.
Stale/conflicting actions return `409`. Email review of a pending reply requires
persisted sender/thread context or returns `409` without changing the reply.

All three endpoints return the feedback ID, action, message/delivery status,
conversation status, and an `idempotent` flag.

Auth: bearer/session. Roles: agent, admin.

The existing feedback table records the original text, final text (null for a
rejection), reviewer, timestamp, trace ID, action, and reason.

## 7. Feedback

### `GET /api/v1/feedback`

Query parameters:

```text
action=approved,edited,rejected
usable=true
reviewer_id=usr_01...
page=1
limit=50
```

Response `200`:

```json
{
  "items": [
    {
      "id": "fbk_02...",
      "message_id": "msg_02...",
      "reviewer_id": "usr_01...",
      "action": "edited",
      "reason": "Corrected the delivery estimate",
      "is_usable_for_training": true,
      "created_at": "2026-12-03T12:35:00Z"
    }
  ],
  "page": 1,
  "limit": 50,
  "total": 1
}
```

Auth: bearer/session. Roles: agent, admin.

### `PATCH /api/v1/feedback/{feedback_id}`

An administrator or the agent who reviewed the reply updates whether the
example is eligible for training exports.

Request:

```json
{
  "is_usable_for_training": true
}
```

Response `200`:

```json
{
  "id": "fbk_02...",
  "is_usable_for_training": true
}
```

Auth: bearer/session. Roles: agent for their own feedback, admin for any feedback.

### `GET /api/v1/feedback/stats`

Returns feedback action counts, explicitly training-eligible records, the
privacy-filtered example pool used for specialist prompts, and the most recent
prompt-rule learning run.

Response `200`:

```json
{
  "counts": {
    "approved": 12,
    "edited": 4,
    "rejected": 2,
    "total": 18
  },
  "training_eligible_count": 7,
  "learning_examples_in_use": 16,
  "max_examples_per_prompt": 3,
  "last_learn_run": "2026-12-03T12:30:00+00:00"
}
```

The prompt-example pool includes route-matched reviewed approvals and edits even
when the original agent trace ended in a fallback or failure, plus rejected
replies only when a reason was recorded. Examples are de-identified, selected
by BM25 similarity, and capped at three and 850 estimated tokens per specialist
prompt. Training exports remain separately restricted to successful traces and
`is_usable_for_training=true`.

Auth: bearer/session. Roles: admin.

Run the deterministic, review-only learning and export commands with the project
venv:

```powershell
.\.venv\Scripts\python.exe -m backend.feedback.learn
.\.venv\Scripts\python.exe -m backend.feedback.export_dataset
```

`learn` writes `data/feedback/suggested_rules.md`; these suggestions are never
loaded into prompts automatically. An administrator reviews them and copies
approved, de-identified bullet rules into
`data/feedback/approved_rules.md`. Only that separate file is loaded by the
specialists. The exporter writes `router_retrain.jsonl` in the established
`{"text": "...", "label": "support"}` classifier format and
`edits_sft.jsonl` as user/assistant `messages` records. Generated datasets are
ignored by Git; they contain reviewed, de-identified customer-derived text.

## 8. Analytics

### `GET /api/v1/analytics/summary`

Query parameters:

```text
from=YYYY-MM-DD
to=YYYY-MM-DD
```

Response `200`:

```json
{
  "from_date": "2026-12-01",
  "to_date": "2026-12-07",
  "conversation_count": 184,
  "auto_resolution_percent": 72.4,
  "auto_resolution_status": "available",
  "average_response_time_ms": 1450.0,
  "p95_response_time_ms": 4200.0,
  "cost_per_conversation_usd": 0.0008,
  "total_token_cost_usd": 0.1472,
  "token_cost_status": "available",
  "unpriced_providers": [],
  "conversation_volume_by_channel": [
    {"channel": "web", "count": 120},
    {"channel": "email", "count": 64}
  ],
  "top_issues": [
    {"issue": "support", "count": 120},
    {"issue": "orders", "count": 42}
  ],
  "escalation_count": 12,
  "refund_count": 3,
  "refund_total_gbp": 45.0,
  "ai_accuracy_percent": 88.2,
  "ai_accuracy_status": "available",
  "feedback_count": 17,
  "updated_at": "2026-12-07T12:40:00Z"
}
```

Both dates are inclusive and use UTC day boundaries. The maximum range is 366
days. Auto-resolution is the percentage of all conversations created in the
range that have a sent or queued assistant reply and no escalation, human
review, rejection, failed agent trace, tool call, reply delivery, or a
conversation marked failed. Human review includes approvals and edits; rejection is called out
because it explicitly disqualifies a conversation. A range with conversations and no
qualifying replies reports `0.0%`; an empty range reports `null` and status
`"no_conversations"`. This is an operational proxy, not customer-confirmed
resolution.
Accuracy is the share of approved replies out of approved, edited, and rejected
feedback. It is returned as `null` with `"ai_accuracy_status":
"not enough feedback yet"` until at least five feedback records are available.
Token cost uses configured provider prices; unpriced providers produce a `null`
cost and an explanatory `token_cost_status`. Response time is measured from the
first trace start to the last trace finish per customer message; p95 uses the
nearest-rank percentile. Cost per conversation divides the period token cost
by conversations created in the period.
`top_issues` reports the most common router categories, not extracted or
customer-confirmed issue topics.

Auth: bearer/session. Roles: admin.

### `GET /api/v1/analytics/timeseries`

Query parameters:

```text
from=YYYY-MM-DD
to=YYYY-MM-DD
bucket=day
```

Response `200`:

```json
{
  "from_date": "2026-12-01",
  "to_date": "2026-12-02",
  "bucket": "day",
  "items": [
    {
      "date": "2026-12-01",
      "accuracy_percent": 88.2,
      "accuracy_status": "available",
      "feedback_count": 17,
      "auto_resolution_percent": 72.4,
      "auto_resolution_status": "available",
      "conversation_count": 25,
      "conversation_volume_by_channel": [
        {"channel": "web", "count": 18},
        {"channel": "email", "count": 7}
      ],
      "total_token_cost_usd": 0.021,
      "cost_per_conversation_usd": 0.00084,
      "token_cost_status": "available",
      "average_response_time_ms": 1430.0,
      "p95_response_time_ms": 4100.0
    }
  ]
}
```

Each UTC date in the requested range appears, including dates with no data.
Accuracy is `null` with `"not enough feedback yet"` below five feedback records
for that date. Auto-resolution follows the definition above and is `null` with
`"no_conversations"` on empty days; costs are `null` when token usage is missing
or unpriced, and response times are `null` when no completed traces are
available.

Auth: bearer/session. Roles: admin.

### `GET /api/v1/analytics/issues`

Response `200`:

```json
{
  "period": "7d",
  "items": [
    {
      "issue": "Delivery status",
      "count": 42,
      "resolution_percent": 81.0
    }
  ]
}
```

Auth: bearer/session. Roles: agent, admin.

## 9. Escalations

### `GET /api/v1/escalations`

Auth: bearer/session. Roles: agent, admin.

Response `200`:

```json
{
  "items": [
    {
      "id": "esc_01...",
      "conversation_id": "conv_01...",
      "reason": "angry",
      "priority": "high",
      "status": "open",
      "summary": "Customer disputes a delivery delay.",
      "assigned_user_id": null,
      "created_at": "2026-12-03T12:30:00Z"
    }
  ],
  "page": 1,
  "limit": 50,
  "total": 1
}
```

### `PATCH /api/v1/escalations/{escalation_id}`

Request:

```json
{
  "status": "assigned",
  "assigned_user_id": "usr_01..."
}
```

Response `200`:

```json
{
  "id": "esc_01...",
  "status": "assigned",
  "assigned_user_id": "usr_01...",
  "updated_at": "2026-12-03T12:41:00Z"
}
```

Auth: bearer/session. Roles: agent, admin.

## 10. Email Intake

Unread Gmail messages are processed by the one-shot poller:

```powershell
.\.venv\Scripts\python.exe -m backend.channels.email_poll
```

Use `--loop` to poll continuously; `--interval-seconds` changes the loop delay.
The poller uses each inbound `Message-ID` as its idempotency key, marks messages
read after an outgoing reply is durably queued or human-review storage is
persisted. SMTP errors leave queued replies for retry; errors before a durable
reply is stored leave the inbound email unread. Replies requiring human approval
remain pending and are not queued for sending.

Run the durable delivery worker once, or continuously:

```powershell
.\.venv\Scripts\python.exe -m backend.workers.outbox
.\.venv\Scripts\python.exe -m backend.workers.outbox --loop
```

The worker retries email replies, Slack alerts, and failed LLM calls with
bounded exponential backoff. Successful LLM retry results are stored for review
and do not silently replace the original customer response.

## 11. Admin Users

### `GET /api/v1/admin/users`

Query: `page=1&limit=50&role=agent|admin&is_active=true|false`.

Response `200`:

```json
{
  "items": [
    {
      "id": "usr_01...",
      "email": "agent@example.co.uk",
      "display_name": "Demo Agent",
      "role": "agent",
      "is_active": true
    }
  ],
  "page": 1,
  "limit": 50,
  "total": 1
}
```

Auth: bearer/session. Roles: admin.

### `POST /api/v1/admin/users`

Request:

```json
{
  "email": "newagent@example.co.uk",
  "display_name": "New Agent",
  "role": "agent",
  "password": "..."
}
```

Response `201`:

```json
{
  "id": "usr_02...",
  "email": "newagent@example.co.uk",
  "display_name": "New Agent",
  "role": "agent",
  "is_active": true
}
```

Auth: bearer/session. Roles: admin.

### `PATCH /api/v1/admin/users/{user_id}`

Request:

```json
{
  "role": "admin",
  "is_active": true
}
```

Response `200`:

```json
{
  "id": "usr_02...",
  "role": "admin",
  "is_active": true,
  "updated_at": "2026-12-03T12:42:00Z"
}
```

Auth: bearer/session. Roles: admin.

## 12. Admin Ingestion

### `POST /api/v1/admin/ingestion/run`

Request:

```json
{
  "source": "all",
  "force_rebuild": false
}
```

Supported `source` values: `all`, `pdf`, `web`, `products`.

Response `202`:

```json
{
  "job_id": "job_01...",
  "status": "running",
  "source": "all"
}
```

Auth: bearer/session. Roles: admin.

### `GET /api/v1/admin/ingestion/jobs/{job_id}`

Response `200`:

```json
{
  "id": "job_01...",
  "job_type": "ingestion",
  "status": "success",
  "attempt_count": 1,
  "result": {
    "documents": 24,
    "chunks": 842,
    "vector_records": 842
  }
}
```

Auth: bearer/session. Roles: admin.

## 13. Eval and System APIs

Evaluation is currently run by the local CLI; no admin eval API is implemented.
The JSONL suite contains synthetic cases only:

```powershell
.\.venv\Scripts\python.exe -m evals.run_evals --offline
```

Use `--live` for the configured LLM provider and `--limit N` to run only the
first N cases in either mode. The live runner uses the production router,
support/RAG, orders/tools, and escalation agents against a temporary seeded
SQLite database; it does not call a payment gateway or deliver alerts. The live
client retries transient rate-limit and server failures, pauses between
requests, and writes progress after each case; rerun with `--resume` after
interruption. `--threshold` (or `EVAL_MINIMUM_OVERALL`) controls the minimum
overall score; a below-threshold run exits non-zero. Both modes write
`evals/results/latest.json` and `evals/results/latest.md`. Offline scores
measure the fixture harness, not live model quality.

Each live model request records latency, input/output tokens, and estimated
cost in the case report. Application agent traces persist latency, input/output
tokens, and configured estimated cost in USD cents. Live tool calls use only
the temporary evaluation database. Each case report also includes
`fallback_reason` (`null` when no exception fallback occurred); otherwise it
contains a safe exception type/message and, for router errors, a safe cause
summary. Raw specialist exception messages are not emitted. Application
settings are resolved before the runner switches to its temporary database
directory, so routing/provider configuration is not replaced by defaults.

## 14. Daily Report and Notifications

The daily report is currently run by the CLI rather than this planned admin
endpoint. It reports the previous complete UTC day by default:

```powershell
.\.venv\Scripts\python.exe -m backend.reports.daily --dry-run
.\.venv\Scripts\python.exe -m backend.reports.daily --date 2026-12-02
```

Configure `REPORT_RECIPIENT` and `REPORT_HOUR_UTC`. For deployment, schedule
`python -m backend.reports.daily` at that UTC hour and run the outbox worker
continuously so transient email failures are retried.

### `POST /api/v1/admin/reports/daily/run`

Request:

```json
{
  "date": "2026-12-03"
}
```

Response `202`:

```json
{
  "job_id": "job_02...",
  "status": "pending",
  "delivery": "email"
}
```

Auth: bearer/session. Roles: admin.

Slack and email notifications are normally triggered internally. They are not public write endpoints unless a signed internal/admin test endpoint is separately enabled.
