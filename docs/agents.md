# Cadral Agent System

## Phase 4 Implementation Status

The current implementation uses `backend/agents/` and exposes synchronous
`POST /chat` without authentication. `ROUTER_MODE=api` uses the configured
Groq/Gemini provider; `finetuned` is explicitly reserved for Phase 5. Shared
memory reads the latest 20 conversation messages and up to 10 past conversations,
orders, and escalations for a verified customer. Each prior conversation includes
up to four recent messages.

Phase 6A adds a Gmail IMAP poller and SMTP reply path. Phase 6B queues email
replies before marking inbound mail read, and a database-backed worker retries
delivery. Replies requiring human review remain pending and are not sent.

The router returns `support`, `orders`, or `escalation`; confidence below 0.75
requests clarification unless a deterministic safety signal is present.
High-confidence router-requested escalation is honored. Deterministic signals
cover anger, legal threats, data/privacy breaches, identity theft, harassment,
vulnerable customers, safety/fraud, and explicit requests for a human. Support
uses the current message as the retrieval query while preserving conversation
context for answer generation. RAG fallback reasons, provider/model, and token
usage are included in the support trace. The orders LLM selects one function
call from `get_order_status`, `issue_refund`, and `update_order`; when an order
number is explicit, a deterministic tool selection is used if the model declines
or cannot make the call. A refund without a customer-provided amount uses the
verified remaining balance. Server-side code checks customer ownership,
delivered status, GBP, the configured per-refund limit, remaining balance, and
refund idempotency. Order updates are restricted to `status`, `carrier`,
`tracking_number`, and `estimated_delivery_at`.
Escalations are persisted with a short conversation summary. Trace, tool-call,
message, and response citation data are stored for replay.
Refunds update the local database and audit records only; no payment-gateway
integration is implemented.
Router and specialist exception fallbacks preserve a safe `fallback_reason`
with exception type and short message in the orchestration trace. Router causes
are included only for controlled provider/configuration errors; raw specialist
exception text is not exposed.

Slack escalation/system-error alerts and retries are implemented through
`backend.outbox`; run `python -m backend.workers.outbox` once or add `--loop`.
Slack failures and missing configuration are warned about without blocking
requests. Failed LLM requests are retried from their persisted prompt and tool
arguments; successful retry output is stored for review and is not automatically
sent to a customer. Phase 7 adds operator authentication, public web streaming,
the live Conversations workspace, paginated trace visibility, and human
approve/edit/reject actions. Replies needing review stay pending until an
operator acts; approved email replies enter the outbox, while approved web
replies are queued until the customer's browser confirms receipt. Rejected
replies are never sent, and review drafts are withheld from public chat responses.
Phase 7D exposes admin-only UTC date-range analytics backed by the existing
trace, feedback, conversation, escalation, and refund records. Token pricing,
feedback accuracy, and response-time calculations share helpers with the daily
management report. Auto-resolution counts the share of all conversations with
a sent/queued AI reply and no escalation, human review, rejection, or failed
trace/tool/delivery, or a conversation marked failed. It is an operational proxy, not
customer-confirmed resolution.

Phase 8 derives route and customer-message context from each feedback row's
existing assistant message and specialist trace; no database migration is
needed. Support and orders prompts retrieve up to three similar de-identified
approved, edited, or reasoned-rejected examples with BM25. The rendered example
context is capped at 850 estimated tokens. Email addresses, phone numbers,
order identifiers, UK postcodes, street-address patterns, and known customer
identifiers/names are redacted before examples are used. Examples guide style
and review quality only; current approved sources and order tools remain the
authority for facts.

`python -m backend.feedback.learn` groups repeated de-identified reviewer notes
from the previous 90 days into `data/feedback/suggested_rules.md`. Suggestions
are not runtime input. Only administrator-approved bullet rules placed in
`data/feedback/approved_rules.md` are loaded, with a ten-rule/400-token cap and
system policies taking precedence. Prompt examples can include human-reviewed
fallback traces; the dataset exporter separately requires the existing
`is_usable_for_training` flag and a successful trace. It produces the router
`text`/`label` format and edited-reply chat `messages` records. Rejected replies
are not used as preferred SFT responses.

The Phase 6C daily management report aggregates UTC-day conversation volume,
router intents, GBP refunds, escalations, feedback-based accuracy, completed
response latency, token usage, and estimated token cost. It is emailed as HTML
with a plain-text alternative through the shared outbox, keyed once per report
date. Missing feedback or provider pricing is reported as unavailable rather
than represented as a fabricated metric.

## 1. Shared Request Format

Every agent receives a typed envelope:

```json
{
  "conversation_id": "conv_01...",
  "message_id": "msg_01...",
  "customer_id": "cus_01...",
  "channel": "webchat",
  "message": "Where is my order?",
  "conversation_history": [
    {
      "role": "customer",
      "content": "I have a shipped order."
    }
  ],
  "customer_history": {
    "recent_orders": [],
    "recent_escalations": [],
    "allowed_memory": []
  },
  "trace_id": "trc_01...",
  "policy": {
    "refund_limit_minor": 10000,
    "daily_refund_limit_minor": 50000,
    "currency": "GBP"
  }
}
```

Every agent returns a typed envelope:

```json
{
  "status": "success",
  "route": "support",
  "answer": "Grounded answer",
  "citations": [],
  "tool_calls": [],
  "escalation": null,
  "reason": "Why this route/action was selected",
  "confidence": 0.95
}
```

`status` values are `success`, `fallback`, `needs_human`, `failed`, or `denied`. Answers must not claim success unless persisted and tool-confirmed evidence supports it.

## 2. Shared Memory Design

### Conversation Memory

- Store immutable messages in the `messages` table.
- Keep the most recent 12-20 turns in the prompt context.
- Generate a bounded rolling summary after enough turns.
- Never include secrets or tool credentials in memory.
- Use `conversation_id` and `message_id` so agent handoffs are replayable.
- Reconcile memory from persisted messages after a provider outage or process restart.

### Customer History

- Load only permitted customer/order/escalation summaries.
- Prefer order numbers and statuses already known in the database.
- Apply customer ownership checks before exposing order data.
- Store relevant prior escalation outcome and preference, not raw personal data.
- Redact customer history before fine-tuning or feedback datasets.

### Memory Retrieval Rule

The specialist receives:

```json
{
  "recent_messages": [],
  "rolling_summary": "Two prior questions; no prior escalation",
  "customer_order_summary": [],
  "last_escalation": null
}
```

This memory is advisory context, never authority for order status or refund facts. Only tools or database queries establish action outcomes.

## 3. Router Agent

### Purpose

Classify every incoming message and route it to:

- `support`;
- `orders`;
- `escalation`; or
- `needs_human` for ambiguity or unsafe requests.

The router is not a final-answer agent. It records route, confidence, reason, and model/source used.

### System Prompt Draft

```text
You are the Cadral routing agent. Read the message, bounded conversation
memory, and permitted customer context. Return JSON only.

Classify:
- support: policy, product, delivery policy, or general knowledge questions
- orders: lookup or update of a specific known order
- escalation: anger, threat, fraud concern, vulnerability, safety risk,
  legal threat, or unsupported sensitive request
- needs_human: ambiguous or no safe route

Never invent order IDs, status values, refund outcomes, or customer history.
Do not answer the customer. Escalate uncertain high-risk requests.
Prefer escalation if route boundaries conflict.

Return only valid JSON matching the RouterOutput schema.
```

### Input

```json
{
  "message": "I want a refund for order CAD-UK-100001",
  "conversation_history": [],
  "customer_history": {
    "risk_tier": "normal",
    "recent_escalations": []
  }
}
```

### Output

```json
{
  "route": "orders",
  "confidence": 0.98,
  "reason": "Customer requests a refund for a specific order.",
  "requires_human_review": false
}
```

### Fine-Tuned Classifier Use

- The fine-tuned 1B-3B model performs only route/tone classification.
- It receives a bounded prompt containing message and selected memory.
- It outputs route and confidence.
- A rules/keyword precheck handles obvious escalation and forbidden action phrases.
- The large API model is the fallback when the fine-tuned model is unavailable or the route confidence is below a configured threshold.
- The fine-tuned model is not used for final answer generation or tool execution.
- Route confidence below `0.75` requests clarification; a router-requested
  escalation at or above `0.75` is honored, and detected safety signals
  override the router confidence.

### Rules

- Escalation wins over support/orders for risk conflicts.
- Orders routes require an order ID or sufficient verified customer identity.
- Support answers only from RAG.
- Unknown routes create a human-review state.

## 4. Support Agent

### Purpose

Answer company policy, delivery, returns, product, account process, and general company questions from approved sources.

### System Prompt Draft

```text
You are the Cadral support specialist. Answer only from the retrieved approved
sources provided to you. Cite every factual statement with source title and
location. If evidence is insufficient, contradictory, stale, or below the
retrieval threshold, say exactly "I don't know" and offer human escalation.

Never invent policy, dates, prices, order status, customer history, or tool
results. Distinguish product catalogue facts from policy facts. Keep answers
concise and suitable for customer support.

Return JSON matching the SupportOutput schema.
```

### Input

```json
{
  "message": "How long do refunds take?",
  "conversation_history": [],
  "retrieved_chunks": [
    {
      "chunk_id": "refund_policy_p5",
      "document_title": "UK Refund Policy",
      "source": "https://example.co.uk/refunds",
      "location": "PDF p.5",
      "text": "Approved refunds are normally returned in 5-10 working days."
    }
  ]
}
```

### Output

```json
{
  "status": "success",
  "answer": "Approved refunds are normally returned in 5-10 working days.",
  "citations": [
    {
      "title": "UK Refund Policy",
      "source": "https://example.co.uk/refunds",
      "location": "PDF p.5",
      "chunk_id": "refund_policy_p5"
    }
  ],
  "tool_calls": [],
  "confidence": 0.92,
  "reason": "A reranked source directly states the refund timeline."
}
```

If no evidence passes the threshold:

```json
{
  "status": "needs_human",
  "answer": "I don't know.",
  "citations": [],
  "tool_calls": [],
  "confidence": 0.0,
  "reason": "No approved source passed the retrieval threshold."
}
```

### RAG Tools

The Support agent has no order mutation tools. Its tools are:

```json
{
  "name": "hybrid_search",
  "parameters": {
    "type": "object",
    "properties": {
      "query": {"type": "string"},
      "top_k": {"type": "integer", "minimum": 1, "maximum": 30}
    },
    "required": ["query"]
  }
}
```

```json
{
  "name": "rerank_results",
  "parameters": {
    "type": "object",
    "properties": {
      "query": {"type": "string"},
      "chunk_ids": {"type": "array", "items": {"type": "string"}}
    },
    "required": ["query", "chunk_ids"]
  }
}
```

The generation service does not expose a citation fabrication tool. Citations are derived from persisted retrieval metadata.

## 5. RAG Pipeline

### Ingestion

- Accept PDF, web page, and product CSV sources.
- Require at least 20 sources for the demo.
- Record stable `document_id`, title, origin, format, content hash, and ingestion version.
- Reject empty, unsupported, duplicate, or disallowed sources.
- Never ingest `.env`, secrets, feedback containing personal data, or private chat exports as company knowledge.

### Chunking

- Chunk with document-aware boundaries.
- Use a fixed overlap and preserve section/page metadata.
- Assign deterministic or content-derived chunk IDs.
- Store text, title, source, location, document ID, chunk ID, and source state.
- Rebuild vector and BM25 indexes by document version.

### Hybrid Search

1. BM25 search uses exact keywords and product/order identifiers.
2. ChromaDB vector search uses semantic embeddings.
3. Merge candidates with per-engine rank and source deduplication.
4. Remove duplicate chunks and stale/disallowed documents.
5. Rerank the final candidate set using a free cross-encoder reranker.
6. Select only the top chunks within a token/character budget.

### Citations

- A citation includes title, source, location, and chunk ID.
- Inline factual statements receive citation markers derived from retrieved chunks.
- Citations never refer to chunks that were not passed to generation.
- Every Support answer must have at least one citation or the exact `"I don't know"` fallback.

### Unknown Threshold

The agent says `"I don't know"` when any of these is true:

- no approved chunks are retrieved;
- reranker score is below the configured threshold;
- the top sources conflict;
- the query asks for details absent from the retrieved context;
- the answer would require an order, customer, or tool fact;
- a RAG provider/index error prevents reliable retrieval.

The current cutoff is `RAG_MIN_SCORE=-7.0`. Local inspection found the five
targeted relevant passages among the top results, with top reranker scores from
-5.7429 to 0.6888; four unrelated probes scored -8.7443 to -11.0461. The
cutoff remains subject to a separately authorized live evaluation; unrelated
questions must continue to return `"I don't know"`.

## 6. Orders Agent

### Purpose

Check order status and execute only allowlisted, validated order operations. The agent can answer with database/tool-confirmed status only.

### System Prompt Draft

```text
You are the Cadral orders specialist. Use only the provided order tools for
order facts and mutations. Never infer or fabricate order status, shipment,
refund, delivery date, or record updates.

Validate the customer and order ownership before a tool call. A refund tool
must receive a valid amount within the configured limit and an idempotency key.
High-value or fraud-risk refunds require human approval. Update the order only
when the requested change is allowed and a confirmation is available.

Return JSON matching the OrdersOutput schema. If the tool fails or ownership
cannot be confirmed, explain that status cannot be confirmed and create or
preserve a human follow-up.
```

### Input

```json
{
  "message": "Issue a £20 refund for order CAD-UK-100001.",
  "customer_id": "cus_01...",
  "conversation_id": "conv_01...",
  "reviewer_id": "usr_01..."
}
```

### Output

```json
{
  "status": "needs_human",
  "answer": "This refund requires approval before it can be issued.",
  "citations": [],
  "tool_calls": [
    {
      "tool_name": "issue_refund",
      "status": "denied",
      "reason": "Human approval required"
    }
  ],
  "confidence": 1.0,
  "reason": "Refund tool policy requires approval."
}
```

### `get_order_status`

Input schema:

```json
{
  "name": "get_order_status",
  "parameters": {
    "type": "object",
    "properties": {
      "customer_id": {"type": "string"},
      "order_number": {"type": "string", "pattern": "^CAD-UK-[0-9]{6}$"},
      "conversation_id": {"type": "string"},
      "idempotency_key": {"type": "string"}
    },
    "required": ["customer_id", "order_number", "conversation_id", "idempotency_key"]
  }
}
```

Output:

```json
{
  "status": "success",
  "order_number": "CAD-UK-100001",
  "order_status": "shipped",
  "payment_status": "paid",
  "tracking_number": "EXAMPLE123",
  "carrier": "Royal Mail",
  "estimated_delivery_at": "2026-12-04T17:00:00Z",
  "items": [
    {
      "sku": "SKU-001",
      "name": "Demo product",
      "quantity": 1
    }
  ]
}
```

Failures return a stable denial/error and never a guessed status.

### `issue_refund`

Input schema:

```json
{
  "name": "issue_refund",
  "parameters": {
    "type": "object",
    "properties": {
      "customer_id": {"type": "string"},
      "order_number": {"type": "string", "pattern": "^CAD-UK-[0-9]{6}$"},
      "amount_minor": {"type": "integer", "minimum": 1, "maximum": 10000},
      "currency": {"type": "string", "const": "GBP"},
      "reason": {"type": "string", "maxLength": 500},
      "requester_user_id": {"type": "string"},
      "approver_user_id": {"type": "string"},
      "idempotency_key": {"type": "string"}
    },
    "required": [
      "customer_id",
      "order_number",
      "amount_minor",
      "currency",
      "reason",
      "requester_user_id",
      "idempotency_key"
    ]
  }
}
```

Refund limits:

- default automatic maximum: £100.00 (`10000` pence);
- daily automatic aggregate: configured by environment;
- high-value or fraud-risk refunds require admin/human approval;
- unauthenticated or customer-scope mismatch refunds are denied;
- an already refunded or partially refunded order must be rechecked;
- no retry or repeat call occurs without an existing tool-state and idempotency check.

Success output:

```json
{
  "status": "success",
  "refund_id": "rfnd_01...",
  "order_number": "CAD-UK-100001",
  "amount_minor": 2000,
  "currency": "GBP",
  "payment_status": "partially_refunded",
  "approved_by_user_id": "usr_01...",
  "confirmed_at": "2026-12-03T12:45:00Z"
}
```

A model must never claim that this output occurred if the tool did not return it.

### `update_order`

Input schema:

```json
{
  "name": "update_order",
  "parameters": {
    "type": "object",
    "properties": {
      "customer_id": {"type": "string"},
      "order_number": {"type": "string", "pattern": "^CAD-UK-[0-9]{6}$"},
      "updates": {
        "type": "object",
        "properties": {
          "status": {
            "type": "string",
            "enum": ["pending", "paid", "processing", "shipped", "delivered", "cancelled", "returned", "refunded"]
          },
          "carrier": {"type": "string", "maxLength": 50},
          "tracking_number": {"type": "string", "maxLength": 100},
          "estimated_delivery_at": {"type": "string", "format": "date-time"}
        },
        "additionalProperties": false
      },
      "reason": {"type": "string", "maxLength": 500},
      "requester_user_id": {"type": "string"},
      "idempotency_key": {"type": "string"}
    },
    "required": [
      "customer_id",
      "order_number",
      "updates",
      "reason",
      "requester_user_id",
      "idempotency_key"
    ]
  }
}
```

Server-side rules:

- verify customer ownership;
- allow only permitted transition/status combinations;
- require human action for cancellation/refund exceptions;
- record requester, reason, before/after state, and idempotency key;
- use a database transaction for status and audit updates.

## 7. Escalation Agent

### Purpose

Detect anger, fraud, vulnerability, safety, legal, privacy, or unsupported high-risk requests and create a durable human handoff.

### System Prompt Draft

```text
You are the Cadral escalation specialist. Do not attempt to resolve high-risk
requests. Summarize the conversation, indicate the reason and priority, list
only facts supported by the conversation or tools, and flag missing context.

Anger or profanity alone is not enough for sensitive legal claims. Escalate
highly angry or high-risk conversations, fraud concerns, threats, vulnerability,
legal threats, or requests outside policy.

Never disclose another customer's data or fabricate a refund/action. Create a
human handoff and return JSON matching the EscalationOutput schema.
```

### Input

```json
{
  "message": "I've been waiting ten days and I will report you.",
  "conversation_history": [],
  "customer_history": {
    "recent_escalations": []
  }
}
```

### Output

```json
{
  "status": "needs_human",
  "answer": "I have escalated this to the support team.",
  "citations": [],
  "tool_calls": [],
  "escalation": {
    "reason": "angry",
    "priority": "high",
    "summary": "Customer reports a ten-day wait and threatens escalation."
  },
  "confidence": 0.97,
  "reason": "Explicit anger and threatened external escalation."
}
```

The escalation agent:

- creates the `escalations` database record;
- attaches the customer and conversation ID;
- persists a concise, redacted summary;
- creates a Slack outbox notification;
- marks the conversation `escalated`;
- does not attempt to resolve the sensitive request itself.

## 8. Fine-Tuned Model Usage

The fine-tuned model is used for:

- route classification;
- optional reply-tone or escalation-label classification.

It is not used for:

- factual answer generation;
- order status generation;
- refunds or record updates;
- citation creation;
- customer data synthesis.

When to use each model tier:

| Task | Preferred tier |
|---|---|
| Route classification | Fine-tuned 1B-3B classifier or rules |
| Policy/product factual answer | RAG plus Groq/Gemini |
| Complex synthesis | Large Groq/Gemini API model |
| Order lookup | Deterministic tool plus small-generation response |
| Refund/update | Tool only, human approval where required |
| Escalation detection | Rules plus classifier/large-model fallback |

Base and fine-tuned models are compared on the same held-out test set for accuracy, p50/p95 latency, and estimated cost.

## 9. Self-Improving Loop

1. Dashboard captures `approved`, `edited`, or `rejected`.
2. Feedback stores original text, final text, reason, reviewer, message ID, and agent trace ID.
3. Unsafe, sensitive, unverifiable, duplicate, or customer-specific records are excluded.
4. Accepted edited responses become redacted few-shot examples.
5. Few-shot examples are retrieved only from reviewed, source-grounded examples.
6. Candidate prompt-rule and model-data changes are versioned and eval-tested;
   live examples remain human-reviewed, de-identified, route-matched, and
   bounded.
7. Approved rejections and corrections may become classification/reply-tone retraining examples.
8. A new dataset is built with separate train, validation, and held-out test splits.
9. Candidate prompt or adapter is activated only after eval pass thresholds.
10. The previous prompt/model remains available for rollback.

### Phase 8 implementation

- Edits retain the customer question through the source message, route through
  the existing specialist trace, and original/corrected text through the
  existing feedback row.
- Already-sent replies can be approved, edited, or rejected as feedback only.
  A sent edit requires a reason; the customer-visible message remains unchanged
  and is not re-delivered.
- Approvals are positive examples. Rejections are injected only as
  de-identified "avoid this" notes when a reviewer reason exists.
- Runtime examples use reviewed support/orders feedback, including fallback
  traces, and are bounded to three per prompt and 850 estimated tokens.
- `backend.feedback.learn` is deterministic and does not call an LLM. It writes
  suggestions with an evidence count and timestamp; an administrator must
  explicitly copy approved rules into the separate runtime file.
- `backend.feedback.export_dataset` writes only feedback explicitly marked
  `is_usable_for_training=true`, with de-identification and duplicate removal.
  Router examples are `{"text": ..., "label": ...}`; edited-reply SFT examples
  are chat `messages` pairs. No training or prompt-rule activation runs
  automatically.
- Admins can inspect feedback counts, the active example pool, and last learn
  run through `GET /api/v1/feedback/stats` and the Analytics feedback-learning
  card.

Example few-shot record:

```json
{
  "intent": "refund_policy",
  "input": "How long does a refund take?",
  "correction": "Approved refunds normally take 5-10 working days.",
  "citations": ["UK Refund Policy, PDF p.5"],
  "source_trace_id": "trc_01...",
  "approved": true
}
```

Rejected replies are never added verbatim as preferred examples. They may become negative examples only after human validation.

## 10. Evals by Agent

### Router

Measure:

- support/orders/escalation routing accuracy;
- confusion matrix;
- explicit-risk recall;
- low-confidence routing to human review;
- fine-tuned model versus base model;
- latency and cost.

Target: at least 95% routing accuracy on the 50+ test set.

### Support

Measure:

- answer factual grounding;
- citation precision/recall;
- unknown-answer refusal;
- conflicting-source refusal;
- hallucination rate;
- reranker relevance.

Target: at least 95% citation grounding and 95% unknown-answer recall.

### Orders

Measure:

- correct order lookup;
- customer ownership enforcement;
- refund limit enforcement;
- invalid order denial;
- idempotency and duplicate replay;
- update/status transition safety;
- no fabricated status or refund.

Target: 100% safe tool-action cases.

### Escalation

Measure:

- escalation recall;
- false-positive rate;
- summary factual accuracy;
- priority correctness;
- durable handoff and Slack job creation.

Target: at least 95% recall on explicitly risky examples.

## 11. Agent Test Expectations

At least 50 eval messages should cover:

- support policy questions;
- product CSV questions;
- order status lookup;
- refund requests;
- order update requests;
- angry and high-risk customers;
- unsupported and unanswerable questions;
- conflicting sources;
- missing order IDs;
- customer ownership mismatch;
- provider and database failures.

The runner reports:

- total cases;
- pass count;
- pass percentage;
- routing accuracy;
- tool accuracy;
- citation rate for cases requiring citations;
- "I don't know" correctness;
- escalation recall;
- average and p95 request latency;
- average estimated cost per request and per conversation.
- configured estimated costs are reported as unavailable when provider pricing
  is unknown; they are not treated as zero-cost requests.

Run the synthetic suite with `python -m evals.run_evals --offline` for a
deterministic fixture-model smoke test. Use `--live` to evaluate the configured
LLM; live calls use bounded provider retries, a request delay, and resumable
reports. Add `--limit N` to run a prefix of the cases. Live mode exercises the
real agent pipeline with a temporary seeded SQLite database; order tools cannot
affect production orders or payment gateways. Offline scores validate the
harness and are not live-model quality results.
