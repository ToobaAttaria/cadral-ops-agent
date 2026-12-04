# Autonomous AI Operations Agent — Technical Write-up

## Architecture

The FastAPI application persists customer messages and shared conversation
memory, then routes requests to Support, Orders, or Escalation. Support uses
BM25 and Chroma vector retrieval, reciprocal-rank fusion, a local cross-encoder
reranker, and citation validation. Orders uses server-side tools and ownership
and refund-policy checks. Risk signals create a human handoff. The Next.js
dashboard supports operator roles, review actions, traces, and analytics.

SQLite is used for local operation; PostgreSQL/Supabase is configured for a
hosted deployment. Email, Slack, and failed-work delivery use the outbox. The
live evaluation runner is separate from the app deployment and creates its own
temporary SQLite database with synthetic customers and orders.

## Provider reliability and prompt disclosure

LLM requests are throttled to one request start per provider per second in each
Python process by default. Transient errors receive up to three retries after
the initial attempt, with bounded exponential delays. If Groq still fails, the
client sends the same request to Gemini, with its own retry limit. If Gemini is
unavailable or also fails, the call fails visibly and the normal durable retry
path is used when enabled.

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
- With three retries plus the initial attempt at each provider, a logical
  request can use up to four Groq calls and, if Groq is exhausted, four Gemini
  calls. A router request can be repeated once for JSON repair. The
  conservative maximum for 60 cases is therefore
  `60 × (2 router requests + 1 specialist request) × 8 provider calls = 1,440`
  inference API requests. This assumes every case reaches a specialist and
  every request exhausts both providers; ordinary runs should be far lower.

The default one-second live-eval delay is between cases. The provider throttle
also applies to individual attempts. The `--limit` option reduces cases and
`--resume` skips cases already completed in an eligible incomplete report.

## Fine-tuning results and trade-offs

The stored benchmark in [results.md](../finetune/results.md) reports:

| Model | Recorded accuracy | Recorded average latency |
|---|---:|---:|
| `openai/gpt-oss-20b` (hosted API) | 87.9% | 1511.7 ms |
| Qwen2.5-1.5B base | 72.1% | 148.7 ms |
| Qwen2.5-1.5B + LoRA | 98.6% | 196.2 ms |

These are stored benchmark results, not reproduced in this phase; the reports
record `$0` cost and do not establish paid-equivalent model cost. The application
does not yet load the adapter: fine-tuned routing remains reserved until the
user-run training produces an adapter and its inference target is confirmed.
A small classifier is intended only for bounded routing; company facts remain
the responsibility of RAG, and order actions remain behind validated tools.

## Evaluation score and scaling limits

The latest authorized live run (`e18d5de5-95a3-43a4-9254-e15ce01d1106`) scored
**73.3%** over 60 synthetic cases, below the unchanged **80%** threshold.
Route accuracy was 85.0%, tool accuracy 100.0%, citation rate 62.5%, “I don't
know” correctness 78.3%, and escalation recall 56.2%. Fourteen Groq retry
exhaustions triggered Gemini fallback; this counts fallback invocations, not
individual Gemini HTTP attempts. The latest report includes per-case
diagnostics, including below-threshold rerank scores. See
[STATUS.md](./STATUS.md) for all 16 failing cases and causes. The earlier
reports were preserved as timestamped backups before the run.

Current limits include process-local rather than distributed throttling, a
single configured fallback provider, local CPU embedding/reranking resource
requirements, and provider free-tier quotas. Production scaling would require
a shared rate limiter, provider quota/latency monitoring, validated fallback
capacity, and deployment-level database and outbox testing. The temporary
database and synthetic fixtures make the live eval safer than production chat,
but it still incurs external model requests and overwrites the default latest
report files.
