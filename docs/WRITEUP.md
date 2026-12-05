# Autonomous AI Operations Agent — Technical Write-up

## Architecture

The FastAPI application persists customer messages and shared conversation
memory, then routes requests to Support, Orders, or Escalation. Support uses
BM25 and Chroma vector retrieval, reciprocal-rank fusion, a local cross-encoder
reranker, and citation validation. Orders uses server-side tools and ownership
and refund-policy checks. Risk signals create a human handoff. The Next.js
dashboard supports operator roles, review actions, traces, and analytics.

The Conversations dashboard receives authenticated server-sent snapshots when
persisted messages or statuses change. The agent pipeline completes and stores
the assistant reply before the snapshot is emitted; provider token generation
is not streamed.

## Assessment requirements

| Requirement | How it is implemented (file or component) | Evidence | Known limitation |
|---|---|---|---|
| **1. Multi-agent:** route support, order operations, and risky conversations to specialist agents with shared memory and safe human handoff. | [Router, orchestrator, memory, and specialists](../backend/agents/) | [STATUS.md](./STATUS.md) records the agent, memory, safety, and ownership tests; the [latest eval](../evals/results/latest.md) reports 98.3% route accuracy, 100% tool accuracy, and 100% escalation recall. | The latest run's `o044` failed after provider errors diverted the expected Orders route. Refunds update the demo database, not a payment gateway, and delivered-order refunds do not verify item return. |
| **2. Advanced RAG:** search a multi-format company knowledge base with hybrid retrieval, reranking, citations, and refusal when evidence is insufficient. | [Ingestion and retrieval](../backend/rag/) use BM25, ChromaDB, reciprocal-rank fusion, a cross-encoder reranker, and citation validation. | [STATUS.md](./STATUS.md) counts 28 source files across Markdown, PDF, HTML, and CSV and records hybrid-search/reranking tests. The [latest eval](../evals/results/latest.md) reports a 68.8% citation rate. | Citations were missing in five cases after provider retries and fallback failed; another case fell below the RAG cutoff. The evaluation does not establish a citation in every answer. |
| **3. Fine-tuning:** compare a fine-tuned small model against base/API alternatives and report cost and latency assumptions. | Offline training and benchmark artifacts are in [finetune/](../finetune/) and [results.md](../finetune/results.md); the live router remains API-backed. | [STATUS.md](./STATUS.md) records stored 140-example comparisons: base 72.1%, LoRA 98.6%, and API 87.9%, with benchmark latencies. | The adapter is **not integrated into the live app**. The stored benchmark was not reproduced in this audit, and actual paid-equivalent training/serving costs are unavailable. |
| **4. Self-improving loop:** preserve human review and use privacy-reduced feedback to improve similar future answers. | [Review API](../backend/api/reviews.py) stores decisions; [feedback components](../backend/feedback/) de-identify and retrieve examples and prepare admin-reviewed rules/exports. | [STATUS.md](./STATUS.md) records review and de-identification tests. Review tests verify sent-reply approval/edit/rejection persist without changing or re-sending the original message. The observed 3 edits and 1 rejection were all from Escalation traces. | Live influence remains unverified. The sent-reply feedback change has not been validated in the running dashboard; only Support/Orders feedback enters the retrieval pool. |
| **5. Automation:** support email, persistent delivery/retries, escalation alerts, and scheduled management reports. | [Email poller](../backend/channels/email_poll.py), [outbox](../backend/outbox.py), [worker](../backend/workers/outbox.py), and [daily report](../backend/reports/daily.py). | [STATUS.md](./STATUS.md) records the test email/reply, report delivery, one successful Slack alert, and mock email-filter tests. | The poller can re-read its own reply when sender and recipient are the same mailbox. The invalid-LLM-key path was not tested; no absolute no-loss guarantee is claimed. |
| **6. Dashboard:** provide role-aware operations, live conversation visibility, reply review, analytics, and useful traces. | [Dashboard pages](../frontend/app/dashboard/), [review endpoints](../backend/api/reviews.py), and conversation trace APIs. | [STATUS.md](./STATUS.md) records authentication/review tests and a live conversation visible over SSE; the latest eval and analytics evidence are linked there. | Updates are persisted snapshots after pipeline completion, not token-by-token generation. “Top issues” are router-category counts, and auto-resolution is an operational proxy, not customer-confirmed resolution. |
| **7. Evals and monitoring:** run a synthetic evaluation suite and record outcomes, latency, tokens, and cost. | [Eval runner](../evals/run_evals.py), [cases](../evals/cases.jsonl), and per-request agent traces. | The [latest report](../evals/results/latest.md) covers 60 synthetic cases and reports 88.3% overall, 68.8% citations, and average/p95 latency. [STATUS.md](./STATUS.md) records telemetry tests. | The latest eval has seven failures; provider cost is unavailable because prices are not configured. The latency reduction was not established by a comparable before/after sample. |
| **8. Deployment:** run the API, frontend, worker, scheduler, and poller in Docker Compose and provide a single-origin demo path. | [Compose services](../docker-compose.yml), [frontend proxy](../frontend/next.config.js), and [deployment guide](./deploy.md). | [STATUS.md](./STATUS.md) records all five local Compose services running, a healthy backend, successful proxied health check, and disabled API docs. Proxy tests cover streaming and queued replies. | This is a laptop-hosted ngrok demo, not always-on hosting; it is reachable only while the laptop, containers, and tunnel remain running. Public-tunnel checks are separate from automated tests. |

## Manual testing

**Author-tested manually** through the running Docker app on its public ngrok
link on **2026-12-05**. These are hands-on checks, not automated test results:

- Order status, refund, refund limit, and follow-up request “refund it”.
- Company-policy question with a citation and an unrelated question answered
  with “I don't know”.
- Angry-customer escalation and Slack alert.
- Dashboard edit, approve, and reject actions, plus admin-versus-agent menus.
- Email channel using the test mailbox and the daily report email.
- Access from a phone.

The email self-reprocessing behavior in Known limitations was observed during
the separate authorized same-mailbox test; manual channel testing does not
remove that limitation.

## Demo links and access

Live demo: [Cadral customer operations demo](https://drench-sizzling-skid.ngrok-free.dev).

Demo video: _Add the video link when available._

Demo login details are sent privately to reviewers and are not published in
this repository.

## Auto-resolution metric

The Analytics auto-resolution percentage is the share of conversations in the
selected period that have a sent or queued AI reply and no recorded escalation,
human review, rejection, failed agent trace, tool call, reply delivery, or
conversation marked failed.
Human review includes approval and edit feedback. The denominator is all
conversations created in the selected period; a conversation without an AI
reply does not enter the numerator. This is an operational proxy based on
recorded system events, **not customer-confirmed resolution**. The system does
not currently ask customers to confirm that their issue is resolved.

## Refund limitation

The refund tool verifies customer ownership, requires the order status to be
`delivered`, and enforces currency, per-refund limit, remaining-balance, and
idempotency checks. It does **not** verify that the item was returned before
recording a refund. Delivered status is not proof of a returned item.

SQLite is used for local operation; PostgreSQL/Supabase is configured for a
hosted deployment. Email, Slack, and failed-work delivery use the outbox. The
live evaluation runner is separate from the app deployment and creates its own
temporary SQLite database with synthetic customers and orders.

## Provider reliability and prompt disclosure

LLM requests are throttled to one request start per provider per second in each
Python process by default. Each provider request has a 15-second default
timeout and up to two retries after the initial attempt, with 1- and 2-second
backoffs. If Groq still fails, the client sends the same request to Gemini,
with the same retry limit. A logical request can therefore make up to three
Groq attempts followed by three Gemini attempts. If Gemini is unavailable or
also fails, the call fails visibly and the normal durable retry path is used
when enabled.

**Prompts can be sent to a second provider.** A Groq-to-Gemini fallback resends
the customer message, applicable conversation/customer context, tool
definitions, and generation settings to Google Gemini. Use synthetic/test data
for this project and do not place secrets in prompts. The per-process throttle
does not coordinate across multiple app workers or hosts; a multi-instance
deployment needs a shared rate limiter.

## Evaluation behavior, data boundaries, and API-call estimate

`python -m evals.run_evals --live` runs 60 synthetic cases by default. It writes
the evaluation results to `evals/results/latest.json` and
`evals/results/latest.md`, checkpointing after each case. The runner explicitly
creates a temporary SQLite database, seeds it with synthetic records, and
cleans it up when finished. It does not use `DATABASE_URL` for those writes.
The evaluation path does not start the email poller or report scheduler.
`deliver_alerts=False` prevents Slack delivery, and the eval LLM client disables
failed-call queuing, so it does not send email or Slack alerts.

Live evaluation **does make real model-provider requests** using the configured
credentials. Groq is primary; after its transient retries are exhausted, the
same prompt/context may be sent to Gemini. The local retrieval index is read.
If embedding/reranker model files are not cached, their model libraries may
also download model files from Hugging Face; that is separate from model
inference API calls.

There is no fixed provider-call count because routes, RAG threshold outcomes,
invalid-JSON repair, transient retries, and fallback success vary. For 60 cases:

- The router makes one logical model request per case, with at most one extra
  logical request to repair invalid structured JSON.
- At most one specialist generation request follows per case. Escalation and
  clarification do not generate another model answer; RAG below threshold and
  order safety guards can also avoid a specialist call.
- With no retries or fallback, the expected shape is 60 router requests plus
  up to 36 specialist requests for this case mix, and any JSON-repair request.
  The prior stored run had one malformed-router response, giving up to 97
  requests under that no-transient-retry assumption. This is an estimate, not a
  guaranteed count.
- With two retries plus the initial attempt at each provider, a logical
  request can use up to three Groq calls and, if Groq is exhausted, three
  Gemini calls. A router request can be repeated once for JSON repair. The
  conservative maximum for 60 cases is therefore
  `60 × (2 router requests + 1 specialist request) × 6 provider calls = 1,080`
  inference API requests. This assumes every case reaches a specialist and
  every request exhausts both providers; ordinary runs should be far lower.

The default one-second live-eval delay is between cases. The provider throttle
also applies to individual attempts. The `--limit` option reduces cases and
`--resume` skips cases already completed in an eligible incomplete report.

## Fine-tuning results and trade-offs

The stored benchmark in [results.md](../finetune/results.md) compares the
untouched Qwen2.5-1.5B base model with its LoRA fine-tuned version on the same
140-example held-out routing test set. The notebook runs model inference
locally in its Colab/Kaggle runtime; this is an offline benchmark, not a live
test of the Cadral application or a hosted adapter endpoint.

| Model | Accuracy | Average latency | Recorded cost per 1,000 requests |
|---|---:|---:|---:|
| Qwen2.5-1.5B base, 4-bit | 72.1% | 148.7 ms | $0.000000 |
| Qwen2.5-1.5B + LoRA, 4-bit | 98.6% | 196.2 ms | $0.000000 |

These are stored offline results, not reproduced on this laptop. The recorded
zero cost is an assumption based on free notebook compute; it is not a measured
cost. It excludes any metered training or hosting, and no paid-equivalent
fine-tuned inference cost is available. **Missing numbers:** actual training
spend, paid-equivalent inference cost per 1,000 requests, and live latency on
the eventual serving hardware. The base and fine-tuned latency values are
notebook measurements, not laptop or production latency.

The adapter is not active in Cadral. `ROUTER_MODE=api` remains the setting, and
the current router explicitly reserves `ROUTER_MODE=finetuned`. The user reports
the trained adapter is in a private Hugging Face repository, but it has not
been accessed or loaded by the application.

It is not running live because the checked laptop has 15.8 GiB installed RAM
but only 1.3 GiB available, an Intel Core i5-7200U with two cores, and Intel
integrated graphics rather than a discrete NVIDIA GPU. A CPU-compatible
inference route is not implemented or benchmarked here. **Estimate only:** a
short routing response on this CPU could take several to tens of seconds.
Hugging Face ZeroGPU is a possible free prototype, but its free account has a
five-minute daily GPU quota and its Spaces support is Gradio-only; it is not a
reliable always-on FastAPI service. See the [ZeroGPU limits](https://huggingface.co/docs/hub/spaces-zerogpu).

Use the fine-tuned model only as a candidate for bounded intent classification
or routing, after the application integration and live evaluation are
approved. It should not answer factual questions, decide order actions, or
override deterministic safety checks. Use RAG for company policy and product
facts: retrieve approved documents, cite them, and say “I don't know” when
evidence is insufficient. Use the large API model for complex language
understanding and customer-facing generation; it remains the current routing
path as well. Groq stays the configured primary provider and Gemini remains the
fallback after Groq retries are exhausted.

## RAG cutoff tuning and evaluation interpretation

The RAG cutoff (`RAG_MIN_SCORE`, currently defaulting to -7.0) was changed from
1.5 after inspecting evaluation failures and retrieval scores. The current
score is therefore a post-tuning result, not an untouched holdout measurement.

## Known limitations

The latest authorized live run (`02a8f2da-53eb-470c-ab55-c0e7133f4e52`) scored
**88.3%** across 60 synthetic cases, above the unchanged **80%** threshold.
Route accuracy was 98.3%, tool accuracy 100.0%, citation rate 68.8%, “I don't
know” correctness 100.0%, and escalation recall 100.0%. Average/p95 request
latency was 6,754/17,444 ms. Seven cases failed: five citation cases because
Groq retries and Gemini fallback both failed with provider HTTP errors; one
invalid router JSON case whose relevant passage scored below the configured
RAG cutoff; and one Orders case diverted by the provider failure. No citation
prompt defect was evidenced, so no prompt change or second eval was made.
Average cost is unavailable because live provider prices are not configured.
See [STATUS.md](./STATUS.md) for case-level evidence.

The authorized Compose rebuild/restart left all five services running, with
the backend healthcheck healthy; the other services do not define Docker
healthchecks. A single test Slack alert and the manual daily report were
delivered. The controlled Gmail test produced a dashboard-visible reply, but
because the test mailbox was both sender and recipient, the poller re-ingested
the automated reply and created extra conversations. This self-sender loop
remains an email reliability defect. A test with invalid LLM credentials was
not run because of possible alert/outbox side effects.

Current limits include process-local rather than distributed throttling, a
single configured fallback provider, local CPU embedding/reranking resource
requirements, and provider free-tier quotas. Production scaling would require
a shared rate limiter, provider quota/latency monitoring, validated fallback
capacity, and deployment-level database and outbox testing. The temporary
database and synthetic fixtures make the live eval safer than production chat,
but it still incurs external model requests and overwrites the default latest
report files.

The dashboard reports saved conversation snapshots after pipeline completion,
not token-by-token provider streaming. Top issues are coarse router-category
counts, not extracted topics. Auto-resolution is an operational proxy, not
customer-confirmed resolution. The fine-tuned model is not integrated into the
live app.

The average reply time is about 20 seconds and p95 about 84 seconds. Database
traces for 21 completed replies measured 20.40 s average and 84.265 s p95
before the image rebuild; Analytics later showed 19.71 s average and 84.27 s
p95 on a non-comparable sample. **No latency reduction is claimed.** Two
greater-than-80-second support traces ended in a low-rerank fallback without
an LLM call. Recent email traces measured router steps at 0.751–1.367 s and
Support steps at 18.423–20.474 s. Persisted traces do not separately time
retrieval, reranking, retries, or fallback waits, so their exact contributions
are unknown.

The email poller can re-read its own automated reply if the sender and
recipient are the same mailbox; this created extra conversations in the
authorized test. Live feedback influence remains unverified. The dashboard now
allows feedback-only Edit/Reject actions on already-sent replies: edits retain
the corrected text and required reason, rejections retain their reason, and
neither action changes or re-sends the customer-visible reply. These records
are linked to the specialist trace. This behavior is covered by tests, but was
not validated in the running dashboard.

The demo is served from the author's laptop through ngrok. It works only while
the laptop, containers, internet connection, and tunnel are running; it is not
an always-on hosted deployment.

The current read-only feedback aggregate contains three edited and one rejected
review. All four are linked to `escalation` specialist traces with
`human_review` status, while prompt-example retrieval is intentionally scoped
to Support and Orders. Therefore the zero-example retrieval pool is expected
for this set of reviews, not evidence of a failed learn job. None is marked
training-eligible. Unit tests verify route-matched examples for supported
routes; they do not prove that this live set changes a future answer.

The rule-learning command is separate from the prompt-example pool. From the
repository root, run it against the configured application database:

```powershell
.\.venv\Scripts\python.exe -m backend.feedback.learn
```

In the running Compose backend, use:

```powershell
docker compose exec -T backend python -m backend.feedback.learn
```

The command examines up to 500 edited/rejected records from the previous 90
days across all routes, de-identifies reviewer notes, and writes suggestions
only when the same normalized note appears at least twice. `--days N` changes
the lookback (1–365). It writes `data/feedback/suggested_rules.md`, updates the
last-run marker, and does not change the retrieval pool or activate a prompt
rule. An administrator must review suggestions and explicitly copy approved
bullets into `data/feedback/approved_rules.md`.
