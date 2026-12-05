# Cadral Database Schema

## 1. Scope

This schema supports local SQLite development and hosted PostgreSQL/Supabase deployment. SQL names and field types use portable conventions. PostgreSQL-specific types may be used in migrations, but SQLite is the local fallback.

All timestamps use UTC ISO 8601 strings or database-native UTC timestamps.

The required entities are:

- `users`
- `customers`
- `orders`
- `order_items`
- `products`
- `conversations`
- `messages`
- `agent_traces`
- `tool_calls`
- `escalations`
- `feedback`
- `eval_runs`
- `metrics`

## 2. Conventions

- Primary keys use UUID text in the application.
- Foreign keys use the matching `<entity>_id` convention.
- Enum-like values are constrained in migrations and may be stored as text.
- Soft deletion is avoided for audit-sensitive records.
- Sensitive fields are minimised and never included in logs or trace payloads.
- Monetary values use integer minor units to avoid floating-point errors.
- Currency is stored as ISO 4217 code, with `GBP` as the demo default.
- Status values and timestamps are explicit.
- All mutation endpoints validate permissions and use transactions where multiple records change.

## 3. Entity Relationship Overview

```mermaid
erDiagram
    USERS ||--o{ FEEDBACK : reviews
    USERS ||--o{ ESCALATIONS : assigned

    CUSTOMERS ||--o{ ORDERS : places
    CUSTOMERS ||--o{ CONVERSATIONS : participates
    CUSTOMERS ||--o{ ESCALATIONS : raises

    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : listed_in

    CONVERSATIONS ||--|{ MESSAGES : contains
    CONVERSATIONS ||--o{ AGENT_TRACES : has
    CONVERSATIONS ||--o{ ESCALATIONS : can_have

    MESSAGES ||--o{ AGENT_TRACES : receives
    MESSAGES ||--o{ FEEDBACK : receives

    AGENT_TRACES ||--o{ TOOL_CALLS : invokes

    EVAL_RUNS ||--o{ METRICS : produces
```

## 4. Tables

### 4.1 `users`

Dashboard operator accounts.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal user ID |
| `email` | VARCHAR(255) | NOT NULL, UNIQUE | Login identifier |
| `password_hash` | TEXT | NULLABLE | Hash for local auth only |
| `role` | VARCHAR(20) | NOT NULL, CHECK (`agent`, `admin`) | Role |
| `display_name` | VARCHAR(100) | NOT NULL | Operator name |
| `is_active` | BOOLEAN | NOT NULL, default true | Account status |
| `last_login_at` | TIMESTAMP | NULLABLE | Most recent login |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |
| `updated_at` | TIMESTAMP | NOT NULL | UTC update time |

Relations:

- one user creates many feedback records;
- one user may be assigned many escalations.

Indexes:

- unique `email`;
- `role`;
- `is_active`.

### 4.2 `customers`

Customer records linked to orders and conversations.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal customer ID |
| `external_reference` | VARCHAR(100) | NOT NULL, UNIQUE | Stable demo/channel reference |
| `email` | VARCHAR(255) | NULLABLE | Customer email |
| `phone` | VARCHAR(30) | NULLABLE | Customer phone |
| `display_name` | VARCHAR(100) | NOT NULL | Minimal display name |
| `country_code` | CHAR(2) | NOT NULL, default `GB` | ISO country code |
| `risk_tier` | VARCHAR(20) | NOT NULL, default `normal` | Access/risk segment |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |
| `updated_at` | TIMESTAMP | NOT NULL | UTC update time |

Relations:

- one customer has many orders;
- one customer has many conversations;
- one customer may have many escalations.

Indexes:

- unique `external_reference`;
- `email`;
- `risk_tier`.

Personal data must be omitted or redacted from traces and fine-tuning exports.

### 4.3 `orders`

Real or seeded order records.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal order ID |
| `order_number` | VARCHAR(30) | NOT NULL, UNIQUE | Public customer-facing ID |
| `customer_id` | UUID / TEXT | NOT NULL, FK | Owning customer |
| `status` | VARCHAR(30) | NOT NULL | `pending`, `paid`, `processing`, `shipped`, `delivered`, `cancelled`, `returned`, `refunded` |
| `subtotal_minor` | INTEGER / BIGINT | NOT NULL, default 0 | Subtotal in pence |
| `shipping_minor` | INTEGER / BIGINT | NOT NULL, default 0 | Shipping in pence |
| `refund_minor` | INTEGER / BIGINT | NOT NULL, default 0 | Total amount refunded |
| `currency` | CHAR(3) | NOT NULL, default `GBP` | ISO currency |
| `payment_status` | VARCHAR(20) | NOT NULL | `pending`, `paid`, `failed`, `refunded`, `partially_refunded` |
| `tracking_number` | VARCHAR(100) | NULLABLE | Carrier tracking reference |
| `carrier` | VARCHAR(50) | NULLABLE | Carrier name |
| `estimated_delivery_at` | TIMESTAMP | NULLABLE | Estimated delivery |
| `delivered_at` | TIMESTAMP | NULLABLE | Actual delivery time |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |
| `updated_at` | TIMESTAMP | NOT NULL | UTC update time |

Relations:

- many orders belong to one customer;
- one order has many order items.

Indexes:

- unique `order_number`;
- `customer_id`;
- `status`;
- `created_at`.

Status constraints must be checked with server-side transitions.

### 4.4 `order_items`

Line items for a real order.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal line ID |
| `order_id` | UUID / TEXT | NOT NULL, FK | Parent order |
| `product_id` | UUID / TEXT | NOT NULL, FK | Referenced product |
| `quantity` | INTEGER | NOT NULL, CHECK > 0 | Units |
| `unit_price_minor` | INTEGER / BIGINT | NOT NULL, CHECK >= 0 | Product price at purchase in pence |
| `line_total_minor` | INTEGER / BIGINT | NOT NULL, CHECK >= 0 | Quantity multiplied by unit price |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |

Relations:

- many order items belong to one order;
- one product may appear in many order items.

Indexes:

- `order_id`;
- `product_id`;
- unique `(order_id, product_id)` only if one row is kept per product; otherwise allow repeated rows by SKU variant.

### 4.5 `products`

Seeded and sourced product catalogue.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal product ID |
| `sku` | VARCHAR(50) | NOT NULL, UNIQUE | Catalogue SKU |
| `name` | VARCHAR(150) | NOT NULL | Product name |
| `category` | VARCHAR(100) | NOT NULL | Category |
| `description` | TEXT | NULLABLE | Short product description |
| `price_minor` | INTEGER / BIGINT | NOT NULL, CHECK >= 0 | Current price in pence |
| `currency` | CHAR(3) | NOT NULL, default `GBP` | ISO currency |
| `stock_quantity` | INTEGER | NOT NULL, default 0 | Available stock |
| `is_active` | BOOLEAN | NOT NULL, default true | Catalogue availability |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |
| `updated_at` | TIMESTAMP | NOT NULL | UTC update time |

Indexes:

- unique `sku`;
- `category`;
- `is_active`.

### 4.6 `conversations`

A conversation across web chat or email.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal conversation ID |
| `customer_id` | UUID / TEXT | NULLABLE, FK | Known customer; null for anonymous demo chat |
| `channel` | VARCHAR(20) | NOT NULL | `web`, `webchat` (legacy), `email` |
| `external_thread_id` | VARCHAR(255) | NULLABLE | Channel-specific thread/user key |
| `status` | VARCHAR(20) | NOT NULL | `open`, `pending_review`, `escalated`, `resolved`, `closed`, `failed` |
| `assigned_user_id` | UUID / TEXT | NULLABLE, FK | Assigned agent/admin |
| `summary` | TEXT | NULLABLE | Bounded rolling summary |
| `last_message_at` | TIMESTAMP | NULLABLE | Latest message time |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |
| `updated_at` | TIMESTAMP | NOT NULL | UTC update time |

Relations:

- many conversations belong to a customer;
- one conversation contains many messages;
- one conversation may contain many agent traces and escalations.

Indexes:

- `customer_id`;
- `channel`;
- `status`;
- `assigned_user_id`;
- `last_message_at`.

### 4.7 `messages`

Conversation records. Edits preserve the original text in the feedback audit.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Internal message ID |
| `conversation_id` | UUID / TEXT | NOT NULL, FK | Parent conversation |
| `role` | VARCHAR(20) | NOT NULL | `customer`, `assistant`, `agent`, `system` |
| `content` | TEXT | NOT NULL | Message text |
| `channel` | VARCHAR(20) | NOT NULL | Source/delivery channel |
| `external_message_id` | VARCHAR(255) | NULLABLE | Channel message identifier |
| `delivery_context_json` | TEXT | NULLABLE | Email sender/thread metadata retained for human-approved delivery |
| `idempotency_key` | VARCHAR(255) | NULLABLE, UNIQUE | Duplicate ingestion prevention |
| `delivery_status` | VARCHAR(20) | NOT NULL, default `pending` | `pending`, `queued`, `sending`, `sent`, `failed`, `rejected` |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |

Indexes:

- `conversation_id`;
- unique `idempotency_key`;
- `role`;
- `delivery_status`;
- `created_at`.

`delivery_context_json` is populated for email replies awaiting human review so
an approved reply can be queued with the correct recipient and threading
headers. It is cleared after review and is not logged or returned in trace
responses. The Phase 7C
`phase7c_email_review_context` migration adds this nullable column to existing
databases.

### 4.8 `agent_traces`

Route and specialist run details.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Trace/run ID |
| `conversation_id` | UUID / TEXT | NOT NULL, FK | Parent conversation |
| `message_id` | UUID / TEXT | NOT NULL, FK | Triggering message |
| `router_agent` | VARCHAR(100) | NOT NULL | Router implementation/version |
| `route` | VARCHAR(30) | NOT NULL | `support`, `orders`, `escalation`, `unknown` |
| `specialist` | VARCHAR(30) | NULLABLE | Final handling specialist |
| `route_confidence` | REAL | NULLABLE | 0.0-1.0 route confidence |
| `model_name` | VARCHAR(100) | NULLABLE | Provider model |
| `provider` | VARCHAR(30) | NULLABLE | `groq`, `gemini`, `local`, `rules` |
| `status` | VARCHAR(20) | NOT NULL | `pending`, `success`, `fallback`, `failed`, `human_review` |
| `citations_json` | TEXT | NULLABLE | Persisted response citations for idempotent replay |
| `started_at` | TIMESTAMP | NOT NULL | Run start |
| `finished_at` | TIMESTAMP | NULLABLE | Run finish |
| `latency_ms` | INTEGER | NULLABLE | End-to-end or generation latency |
| `estimated_cost_minor` | INTEGER | NOT NULL, default 0 | Estimated cost rounded to USD cents using configured provider prices |
| `estimated_cost_available` | BOOLEAN | NOT NULL, default false | Whether provider pricing was available to estimate this trace's cost |
| `input_tokens` | INTEGER | NULLABLE | Input token count |
| `output_tokens` | INTEGER | NULLABLE | Output token count |
| `reason_summary` | TEXT | NULLABLE | Safe route/tool rationale |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |

Indexes:

- `conversation_id`;
- `message_id`;
- `route`;
- `status`;
- `provider`;
- `created_at`.

The trace must contain no provider secret or unnecessary personal field.

### 4.9 `tool_calls`

Audit record for order and operational tools.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Tool call ID |
| `agent_trace_id` | UUID / TEXT | NOT NULL, FK | Owning agent trace |
| `tool_name` | VARCHAR(100) | NOT NULL | Allowlisted tool name |
| `agent_name` | VARCHAR(50) | NOT NULL, default `orders` | Agent invoking the tool |
| `request_hash` | CHAR(64) | NOT NULL | Hash of canonical request |
| `idempotency_key` | VARCHAR(255) | NOT NULL, UNIQUE | Tool replay key |
| `arguments_json` | TEXT | NOT NULL | Function arguments |
| `status` | VARCHAR(20) | NOT NULL | `pending`, `success`, `failed`, `denied`, `retrying`, `dead_letter` |
| `result_summary` | TEXT | NULLABLE | Safe, redacted result |
| `result_json` | TEXT | NULLABLE | Persisted tool result or error |
| `reason` | TEXT | NULLABLE | Selection, validation, or failure reason |
| `error_code` | VARCHAR(100) | NULLABLE | Stable error code |
| `attempt_count` | INTEGER | NOT NULL, default 0 | Retry attempts |
| `input_tokens` | INTEGER | NULLABLE | Tool-selection prompt tokens |
| `output_tokens` | INTEGER | NULLABLE | Tool-selection completion tokens |
| `latency_ms` | INTEGER | NULLABLE | Model selection plus tool execution time |
| `approved_by_user_id` | UUID / TEXT | NULLABLE, FK | Human approver for sensitive action |
| `started_at` | TIMESTAMP | NOT NULL | First attempt |
| `finished_at` | TIMESTAMP | NULLABLE | Final attempt |

Indexes:

- `agent_trace_id`;
- unique `idempotency_key`;
- `tool_name`;
- `status`;
- `approved_by_user_id`.

Arguments and results are retained in the audit row so a repeated message can
return the prior outcome without re-running a mutation.

### 4.10 `escalations`

Durable human handoff records.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Escalation ID |
| `conversation_id` | UUID / TEXT | NOT NULL, FK | Source conversation |
| `customer_id` | UUID / TEXT | NULLABLE, FK | Known customer |
| `reason` | VARCHAR(100) | NOT NULL | Anger, fraud, vulnerability, policy, system error, or other |
| `summary` | TEXT | NOT NULL | Concise human handoff summary |
| `priority` | VARCHAR(20) | NOT NULL, default `normal` | `low`, `normal`, `high`, `critical` |
| `status` | VARCHAR(20) | NOT NULL | `open`, `assigned`, `in_progress`, `resolved`, `closed` |
| `assigned_user_id` | UUID / TEXT | NULLABLE, FK | Assigned operator |
| `slack_notified_at` | TIMESTAMP | NULLABLE | Last successful Slack notification |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |
| `resolved_at` | TIMESTAMP | NULLABLE | Resolution time |
| `updated_at` | TIMESTAMP | NOT NULL | UTC update time |

Indexes:

- `conversation_id`;
- `customer_id`;
- `status`;
- `priority`;
- `assigned_user_id`.

### 4.11 `feedback`

Human review and correction records.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Feedback ID |
| `message_id` | UUID / TEXT | NOT NULL, FK | AI draft/response reviewed |
| `reviewer_id` | UUID / TEXT | NOT NULL, FK | Reviewing agent/admin |
| `agent_trace_id` | UUID / TEXT | NULLABLE, FK | Trace for the reviewed response |
| `action` | VARCHAR(20) | NOT NULL | `approved`, `edited`, `rejected` |
| `original_text` | TEXT | NOT NULL | Original AI output |
| `final_text` | TEXT | NULLABLE | Approved/edited result; null for rejected replies |
| `reason` | TEXT | NULLABLE | Human reason |
| `is_usable_for_training` | BOOLEAN | NOT NULL, default false | Candidate eligibility |
| `version` | VARCHAR(30) | NULLABLE | Prompt/dataset version |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |

Indexes:

- `message_id`;
- `reviewer_id`;
- `agent_trace_id`;
- `action`;
- `is_usable_for_training`;
- `created_at`.

Personal fields must be redacted before candidate datasets are generated.
The existing `message_id` and `agent_trace_id` provide the reviewed reply,
customer source message, and specialist route needed by Phase 8. Runtime
examples are derived from successful specialist traces; training exports also
require `is_usable_for_training=true`. No new feedback or learning table is
required.

### 4.12 `eval_runs`

One run of an evaluation suite.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Eval run ID |
| `suite_name` | VARCHAR(100) | NOT NULL | Suite identifier |
| `suite_version` | VARCHAR(50) | NOT NULL | Fixture/version identifier |
| `model_name` | VARCHAR(100) | NULLABLE | Model under test |
| `prompt_version` | VARCHAR(50) | NULLABLE | Prompt version |
| `retriever_version` | VARCHAR(50) | NULLABLE | Retrieval/rerank version |
| `status` | VARCHAR(20) | NOT NULL | `running`, `passed`, `failed`, `cancelled` |
| `test_count` | INTEGER | NOT NULL | Number of eval cases |
| `pass_count` | INTEGER | NOT NULL, default 0 | Passing cases |
| `score_percent` | REAL | NOT NULL, default 0 | Overall pass score |
| `report_path` | TEXT | NULLABLE | Stored report location |
| `started_at` | TIMESTAMP | NOT NULL | Run start |
| `finished_at` | TIMESTAMP | NULLABLE | Run finish |

Indexes:

- `suite_name`;
- `suite_version`;
- `status`;
- `started_at`.

### 4.13 `metrics`

Per-request or periodic analytics observations.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Metric record ID |
| `scope` | VARCHAR(30) | NOT NULL | `request`, `conversation`, `daily` |
| `conversation_id` | UUID / TEXT | NULLABLE, FK | Related conversation |
| `agent_trace_id` | UUID / TEXT | NULLABLE, FK | Related agent run |
| `metric_name` | VARCHAR(100) | NOT NULL | Stable metric identifier |
| `metric_value` | REAL | NOT NULL | Numeric observation |
| `unit` | VARCHAR(30) | NOT NULL | `milliseconds`, `tokens`, `USD_minor`, `GBP_minor`, `percent`, `count` |
| `provider` | VARCHAR(30) | NULLABLE | Provider name |
| `model_name` | VARCHAR(100) | NULLABLE | Model name |
| `period_start_at` | TIMESTAMP | NULLABLE | Daily/period start |
| `period_end_at` | TIMESTAMP | NULLABLE | Daily/period end |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |

Indexes:

- `scope`;
- `metric_name`;
- `conversation_id`;
- `agent_trace_id`;
- `provider`;
- `created_at`.

Examples:

- `latency_end_to_end`;
- `latency_router`;
- `latency_retrieval`;
- `latency_rerank`;
- `latency_generation`;
- `input_tokens`;
- `output_tokens`;
- `estimated_cost_minor`;
- `accuracy_percent`;
- `auto_resolution_percent` (share of conversations with a sent/queued AI reply
  and no escalation, human review, rejection, or failed trace/tool/delivery, or
  a conversation marked failed; an operational proxy, not a customer-confirmed
  outcome);
- `refund_count`;
- `refund_amount_minor`.

### `refunds` (Phase 4)

Each successful refund is recorded separately and linked to its order and
audited tool call. `orders.refund_minor` remains the cumulative amount used
when checking the remaining refundable balance.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID / TEXT | PK | Refund record ID |
| `order_id` | UUID / TEXT | NOT NULL, FK | Refunded order |
| `tool_call_id` | UUID / TEXT | NOT NULL, UNIQUE, FK | Tool call that recorded the refund |
| `amount_minor` | INTEGER | NOT NULL, CHECK > 0 | Refund amount in pence |
| `currency` | CHAR(3) | NOT NULL, default `GBP` | Refund currency |
| `reason` | TEXT | NOT NULL | Customer-reported reason |
| `idempotency_key` | VARCHAR(255) | NOT NULL, UNIQUE | Prevents duplicate refund recording |
| `created_at` | TIMESTAMP | NOT NULL | UTC creation time |

## 5. Additional Operational Tables

The architecture also benefits from these supporting tables, but they are not required in the requested core entity list:

### `jobs`

| Column | Type | Purpose |
|---|---|---|
| `id` | UUID/TEXT PK | Job ID |
| `job_type` | VARCHAR(50) | Daily report, retry, ingestion |
| `payload_json` | TEXT/JSON | Replay-safe job payload |
| `status` | VARCHAR(20) | pending, running, success, failed, dead_letter |
| `attempt_count` | INTEGER | Retry count |
| `next_attempt_at` | TIMESTAMP | Bounded retry schedule |
| `last_error` | TEXT | Operator-safe error |
| `created_at` | TIMESTAMP | UTC creation |
| `updated_at` | TIMESTAMP | UTC update |

### `outbox`

| Column | Type | Purpose |
|---|---|---|
| `id` | UUID/TEXT PK | Outbox ID |
| `kind` | VARCHAR(50) | `email_reply`, `email`, `slack_alert`, `llm_retry` |
| `destination` | VARCHAR(255) | Delivery address or provider label |
| `payload_json` | TEXT/JSON | Persisted request/delivery payload; no credentials |
| `status` | VARCHAR(20) | `pending`, `sent`, or `failed` |
| `attempt_count` | INTEGER | Delivery attempts already made |
| `max_attempts` | INTEGER | Per-item retry ceiling |
| `idempotency_key` | VARCHAR(255) | Unique replay/deduplication key |
| `next_attempt_at` | TIMESTAMP | Exponential-backoff retry schedule |
| `lease_until` | TIMESTAMP | Prevents concurrent delivery claims |
| `last_error` | TEXT | Safe provider/error code only |
| `result_json` | TEXT/JSON | Successful LLM retry result for review |
| `created_at` | TIMESTAMP | UTC creation |
| `updated_at` | TIMESTAMP | UTC update |

Outbox schema upgrades run at API, email-poller, and worker startup. Pending
email replies are written before inbound messages are marked read. Slack webhook
URLs and provider credentials are read from environment settings and are never
stored in outbox payloads or error logs.
Daily management reports reuse `kind=email` with a deterministic idempotency
key for the report date; HTML and plain-text bodies are persisted for retry.

## 6. Seed Data Plan

### 50 UK Customers

Seed 50 realistic customers with:

- unique `external_reference` values such as `CUS-UK-0001`;
- UK-style names and plausible GB postcodes held in demo fields;
- `GB` country code;
- realistic support risk tiers;
- mix of verified and newly registered accounts.

Do not use real payment data or real personal identities. Use reserved example domains such as `example.co.uk`.

### 40 Products

Seed 40 UK e-commerce products across:

- electronics;
- home and kitchen;
- clothing and footwear;
- beauty;
- books;
- toys;
- sports;
- pet supplies.

For each product:

- unique SKU;
- realistic GBP price from 500p to 25,000p;
- category and short description;
- positive stock quantities;
- a mixture of active and inactive products;
- at least 20 products referenced in the seeded RAG CSV.

Product names must not imply real brands or copyrighted catalogue copy.

### 100 Orders

Seed exactly 100 orders:

- distribute across the 50 customers, approximately two orders each;
- use sequential public IDs such as `CAD-UK-100001`;
- assign GB currency;
- assign realistic `created_at` values over 90 days;
- use 1-4 order items per order;
- use existing products and quantities;
- calculate subtotal and line totals from seed product prices.

Realistic status distribution:

| Status | Approximate count |
|---|---:|
| Pending | 5 |
| Paid | 10 |
| Processing | 15 |
| Shipped | 25 |
| Delivered | 30 |
| Cancelled | 5 |
| Returned | 5 |
| Refunded | 5 |

Payment status should match order status:

- pending -> pending;
- paid/processing/shipped/delivered -> paid;
- cancelled -> failed or refunded based on whether payment was captured;
- returned/refunded -> refunded or partially_refunded;
- no real payment token or card data.

Include:

- realistic UK carriers;
- plausible tracking numbers;
- estimated delivery dates;
- delivered timestamps for delivered and historically completed orders;
- refunded totals in pence for refunded/partially refunded orders;
- no future timestamps for already completed states.

### Conversations and Messages

Seed a small but useful demo conversation set:

- 100-150 messages across at least 20 conversations;
- approximately 60% support, 25% orders, and 15% escalation;
- mix of open, resolved, pending_review, escalated, and closed statuses;
- at least 10 assistant responses with approved/edited/rejected feedback;
- at least 5 escalations;
- at least 10 order lookup traces;
- at least 3 safe refund tool call records;
- at least 5 unknown-answer examples.

Use channel distribution:

- 50% web chat;
- 50% email.

### Eval Runs and Metrics

Seed or generate only reproducible demo records:

- at least one baseline `eval_runs` record;
- at least one run with at least 50 cases;
- metrics for routing, citations, tool safety, unknown-answer refusals, latency, and cost;
- no fabricated `passed` or score values: use 0 or a clearly marked baseline until actual results exist.

## 7. Seed Execution Rules

- Use idempotent seed scripts.
- Seed in dependency order: users, customers, products, orders, order items, conversations, messages, traces, tool calls, escalations, feedback, eval runs, and metrics.
- Clear only the seed namespace or use explicit seed IDs in development.
- Never seed secrets or real customer records.
- Verify foreign keys after seeding.
- Verify 50 customers, 40 products, and 100 orders before considering seed complete.
- Use transactions for related seed entities.
- Print a seed summary with counts and any validation failures.
