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

## Latest live evaluation and runtime limitations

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

The router and specialist calls run sequentially. Database traces for 21
completed replies measured 20.40 s average and 84.265 s p95 before the image
rebuild; Analytics later showed 19.71 s average and 84.27 s p95. These were not
the same controlled sample, so no latency improvement is claimed. Recent
email traces measured router steps at 0.751–1.367 s and Support steps at
18.423–20.474 s. The persisted trace combines retrieval/reranking and
generation, and does not separately time retries or provider fallback, so the
specific contribution of those substeps is unknown.

Live Analytics showed three edited reviews but zero examples in the retrieval
pool, zero training-eligible reviews, no rejected reviews, and no learning run.
Unit coverage does not establish that the live feedback pipeline is learning;
live reject-to-future-answer behavior remains unverified.
