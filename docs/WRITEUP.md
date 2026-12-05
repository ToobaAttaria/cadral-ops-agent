# Autonomous AI Operations Agent — Technical Write-up

## Summary

Built a Router with Support, Orders, and Escalation agents; hybrid RAG over 28
sources; a feedback loop; outbox-based Slack/email automation; an operator
dashboard; and synthetic evaluations.

The saved live eval scored 88.3% (53/60). Offline Qwen2.5-1.5B LoRA accuracy
was 72.1% to 98.6% on 140 test examples; the Groq API baseline scored 87.9%.
Limitations include free-tier provider limits and slow replies, an adapter not
used by the live app, and laptop/ngrok hosting.

## Architecture

See the architecture diagram in the README.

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

## Trade-offs

- **Providers:** Groq is primary; Gemini is the fallback after Groq retries.
- **Delivery:** a database-backed outbox and worker avoid a separate queue service.
- **Database:** SQLite is used locally; PostgreSQL is optional for hosted use.
- **Live updates:** the dashboard uses saved-snapshot SSE, not provider token streaming.
- **Retrieval:** BM25 and ChromaDB results are fused and reranked; the cutoff was
  tuned after inspecting evaluation failures.
- **Demo hosting:** a same-origin Next.js proxy supports one ngrok tunnel rather
  than a split public frontend/backend deployment.
- **Fine-tuning:** the fine-tuned router is kept offline; live routing uses APIs.

## Assessment requirements

| Requirement | How it is implemented (file or component) | Evidence | Known limitation |
|---|---|---|---|
| **1. Multi-agent:** route support, order operations, and risky conversations to specialist agents with shared memory and safe human handoff. | [Router, orchestrator, memory, and specialists](../backend/agents/) | [STATUS.md](./STATUS.md) records the agent, memory, safety, and ownership tests; the [latest eval](../evals/results/latest.md) reports 98.3% route accuracy, 100% tool accuracy, and 100% escalation recall. | The latest run's `o044` failed after provider errors diverted the expected Orders route. Refunds update the demo database, not a payment gateway, and delivered-order refunds do not verify item return. |
| **2. Advanced RAG:** search a multi-format company knowledge base with hybrid retrieval, reranking, citations, and refusal when evidence is insufficient. | [Ingestion and retrieval](../backend/rag/) use BM25, ChromaDB, reciprocal-rank fusion, a cross-encoder reranker, and citation validation. | [STATUS.md](./STATUS.md) counts 28 source files across Markdown, PDF, HTML, and CSV and records hybrid-search/reranking tests. The [latest eval](../evals/results/latest.md) reports a 68.8% citation rate. | Citations were missing in five cases after provider retries and fallback failed; another case fell below the RAG cutoff. The evaluation does not establish a citation in every answer. |
| **3. Fine-tuning:** compare a fine-tuned small model against base/API alternatives and report cost and latency assumptions. | Offline training and benchmark artifacts are in [finetune/](../finetune/) and [results.md](../finetune/results.md); the live router remains API-backed. | [STATUS.md](./STATUS.md) records stored 140-example comparisons: base 72.1%, LoRA 98.6%, and API 87.9%, with benchmark latencies. | The adapter is **not integrated into the live app**. The stored benchmark was not reproduced in this audit, and actual paid-equivalent training/serving costs are unavailable. |
| **4. Self-improving loop:** preserve human review and use reviewed feedback to guide similar future answers. | [Review API](../backend/api/reviews.py) stores decisions; [feedback components](../backend/feedback/) mask personal values when examples are reused or exported and prepare admin-reviewed rules. | [STATUS.md](./STATUS.md) records review and privacy-masking tests. Review tests verify sent-reply approval/edit/rejection persist without changing or re-sending the original message. | Retrieval examples are limited to Support and Orders; rules require administrator approval. |
| **5. Automation:** support email, persistent delivery/retries, escalation alerts, and scheduled management reports. | [Email poller](../backend/channels/email_poll.py), [outbox](../backend/outbox.py), [worker](../backend/workers/outbox.py), and [daily report](../backend/reports/daily.py). | [STATUS.md](./STATUS.md) records the test email/reply, report delivery, one successful Slack alert, and mock email-filter tests. | The poller can re-read its own reply when sender and recipient are the same mailbox. The invalid-LLM-key path was not tested; no absolute no-loss guarantee is claimed. |
| **6. Dashboard:** provide role-aware operations, live conversation visibility, reply review, analytics, and useful traces. | [Dashboard pages](../frontend/app/dashboard/), [review endpoints](../backend/api/reviews.py), and conversation trace APIs. | [STATUS.md](./STATUS.md) records authentication/review tests and a live conversation visible over SSE; the latest eval and analytics evidence are linked there. | Updates are persisted snapshots after pipeline completion, not token-by-token generation. “Top issues” are router-category counts, and auto-resolution is an operational proxy, not customer-confirmed resolution. |
| **7. Evals and monitoring:** run a synthetic evaluation suite and record outcomes, latency, tokens, and cost. | [Eval runner](../evals/run_evals.py), [cases](../evals/cases.jsonl), and per-request agent traces. | The [latest report](../evals/results/latest.md) covers 60 synthetic cases and reports 88.3% overall, 68.8% citations, and average/p95 latency. [STATUS.md](./STATUS.md) records telemetry tests. | The latest eval has seven failures; provider cost is unavailable because prices are not configured. The latency reduction was not established by a comparable before/after sample. |
| **8. Deployment:** run the API, frontend, worker, scheduler, and poller in Docker Compose and provide a single-origin demo path. | [Compose services](../docker-compose.yml), [frontend proxy](../frontend/next.config.mjs), and [deployment guide](./deploy.md). | [STATUS.md](./STATUS.md) records all five local Compose services running, a healthy backend, successful proxied health check, and disabled API docs. Proxy tests cover streaming and queued replies. | This is a laptop-hosted ngrok demo, not always-on hosting; it is reachable only while the laptop, containers, and tunnel remain running. Public-tunnel checks are separate from automated tests. |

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

Demo video: [Watch on Google Drive](https://drive.google.com/file/d/19ya6anA04iS_OmruE1OZnreQyD0QZBHL/view?usp=sharing)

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

## Fine-tuning results

The dataset contains 700 examples: 560 for training and 140 for testing. The
base model is Qwen2.5-1.5B-Instruct; it was fine-tuned with LoRA and Unsloth on
Kaggle. The reproduction notebooks are
[train_kaggle.ipynb](../finetune/train_kaggle.ipynb) and
[train_colab.ipynb](../finetune/train_colab.ipynb). The stored benchmark in
[results.md](../finetune/results.md) compares the base and LoRA models on the
same held-out routing test set. This is an offline benchmark, not a live test
of the Cadral application or a hosted adapter endpoint.

| Model | Accuracy | Average latency | Recorded cost per 1,000 requests |
|---|---:|---:|---:|
| Qwen2.5-1.5B base, 4-bit | 72.1% | 148.7 ms | $0.000000 |
| Qwen2.5-1.5B + LoRA, 4-bit | 98.6% | 196.2 ms | $0.000000 |
| Groq API (`openai/gpt-oss-20b`) | 87.9% | 1511.7 ms | $0.000000 |

The Groq API took about 7.7 times longer per request than the fine-tuned model
on this benchmark.

*Latency compares a GPU-served local model with a hosted API call, so it is
indicative, not like-for-like. Cost is $0 under a free-compute assumption.*

These are stored results, not reproduced on this laptop. The zero-cost figures
are assumptions, not measured costs; they exclude any metered training or
hosting. **Missing numbers:** actual training spend, paid-equivalent inference
cost per 1,000 requests, and live latency on the eventual serving hardware.
The base and fine-tuned latency values are notebook measurements, not laptop
or production latency.

The adapter is not active in Cadral. `ROUTER_MODE=api` remains the setting, and
the current router explicitly reserves `ROUTER_MODE=finetuned`. The adapter is
stored in a private Hugging Face repository (Tooobaa/cadral-router-lora) and is
available on request. It is evaluated offline and is not loaded by the live
application.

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

## Evaluation results

The latest saved run covered 60 synthetic cases and scored **88.3% (53/60)**.
Route accuracy was **98.3%**, tool accuracy **100%**, citations **68.8%**,
“I don't know” correctness **100%**, and escalation recall **100%**. The
citation misses were mostly associated with provider failures.

## What breaks at scale and how I would fix it

| What breaks | Why | Fix |
|---|---|---|
| Free-tier LLM limits and slow replies | Provider quotas; replies average about 20 s with p95 about 84 s. | Use a paid tier, add providers, and use a shared rate limiter. |
| LLM throttle is process-local | [backend/llm/client.py](../backend/llm/client.py) stores throttle state in process memory. | Use a shared limiter such as Redis. |
| Outbox is a database table polled by a worker | [backend/outbox.py](../backend/outbox.py) persists queued work in the application database. | Use a queue service such as Redis or SQS. |
| Single-mailbox IMAP polling has no own-reply guard | [backend/channels/email_poll.py](../backend/channels/email_poll.py) polls one inbox; same-mailbox replies can be re-read. | Add an own-reply guard or use Gmail push/webhooks. |
| BM25 and ChromaDB indexes are local to each instance | [backend/rag/retriever.py](../backend/rag/retriever.py) loads a local BM25 corpus and persistent Chroma index. | Use managed search and vector storage. |
| Analytics are computed on request | [backend/api/analytics.py](../backend/api/analytics.py) queries application records for summary and time-series responses. | Add daily rollup tables. |
| Dashboard SSE sends snapshots, not tokens | Replies are saved before the persisted snapshot is emitted. | Add provider streaming with token events. |
| The router uses Groq/Gemini APIs; the adapter is offline | [backend/agents/router.py](../backend/agents/router.py) rejects `ROUTER_MODE=finetuned`. | Serve the adapter (for example with vLLM), with API fallback. |
| Demo hosting depends on a laptop and ngrok | It is available only while the laptop, app, and tunnel are running. | Use cloud container hosting with a load balancer. |
| Only the backend has a Docker healthcheck | [docker-compose.yml](../docker-compose.yml) defines a healthcheck only for the backend. | Add healthchecks and alerting for every service. |

## Known limitations

Seven cases failed in the saved run: five citation cases because Groq retries
and Gemini fallback both failed with provider HTTP errors; one invalid router
JSON case whose relevant passage scored below the configured RAG cutoff; and
one Orders case diverted by the provider failure. No citation prompt defect
was evidenced, so no prompt change or second eval was made. Average cost is
unavailable because live provider prices are not configured. See
[STATUS.md](./STATUS.md) for case-level evidence.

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
authorized test. The dashboard allows feedback-only Approve, Edit and Reject
actions on already-sent replies: edits retain the corrected text and required
reason, rejections retain their reason, and none of these actions changes or
re-sends the customer-visible reply. These records are linked to the specialist
trace; review tests cover the feedback-only behavior.

The demo is served from the author's laptop through ngrok. It works only while
the laptop, containers, internet connection, and tunnel are running; it is not
an always-on hosted deployment.

As observed by the author in the Analytics page on 2026-12-06, 26 replies were
reviewed (17 approved, 8 edited, 1 rejected) and the retrieval pool held 18
examples. Escalation reviews are excluded from the pool by design; the pool
feeds only Support and Orders prompts (up to 3 examples per prompt). The
rule-learning job only proposes rules; an administrator must approve them.

Customer text is stored as written; emails, phone numbers, order IDs, postcodes,
street addresses, and known customer values are masked when feedback is reused
in prompts or exported for training.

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
days across all routes, masks personal values in reviewer notes, and writes
suggestions only when the same normalized note appears at least twice.
`--days N` changes the lookback (1–365). It writes
`data/feedback/suggested_rules.md`, updates the last-run marker, and does not
change the retrieval pool or activate a prompt rule. An administrator must
review suggestions and explicitly copy approved bullets into
`data/feedback/approved_rules.md`.
