# Cadral Assessment Status

Audit date: 2026-12-05

## Scope and verification

The assessment PDF was not present under `docs/`; this audit uses the
requirements in [task.md](./task.md) and checks them against the repository
implementation, tests, reports, and current worktree. No secret values were
read. No database migration, live provider request, email delivery, Slack
request, application server, or Docker Compose service was run.

Verification performed:

- `python -m pytest` from `.venv` (Python 3.12.10), with an isolated working
  directory and in-memory SQLite: **123 passed**, 3 deprecation warnings.
- `npm run lint` in `frontend/`: **passed**.
- The test run did not run the live evaluation command because it writes report
  files. The latest stored live evaluation report is therefore treated as
  evidence, not as a newly reproduced result.
- Docker image builds and hosted deployment were not tested.

Statuses below describe the current implementation as inspected, including
pre-existing uncommitted worktree changes. They do not imply that external
services have been verified.

## Requirement audit

| Requirement | Status | Evidence / audit result |
|---|---|---|
| Router plus Support, Orders, and Escalation agents | PASS | Implementations are in [router.py](../backend/agents/router.py), [support.py](../backend/agents/support.py), [orders.py](../backend/agents/orders.py), [escalation.py](../backend/agents/escalation.py), and are connected by [orchestrator.py](../backend/agents/orchestrator.py). The phase 4 tests passed. |
| Shared conversation and customer memory | PASS | [memory.py](../backend/agents/memory.py) persists messages and loads up to 20 recent conversation messages plus customer orders, prior conversations, and escalations for a matched customer. Tests exercise persistence and ownership behavior. |
| Low-confidence routing asks for clarification; only anger/risk escalates | FAIL | [orchestrator.py](../backend/agents/orchestrator.py) routes every confidence below 0.75 to escalation, and [test_phase4.py](../backend/tests/test_phase4.py) asserts a `low_confidence` escalation. This is the known behavior that needs correction. |
| At least 20 knowledge sources, including PDF, web, and product CSV | PASS | The ingestion loaders in [ingest.py](../backend/rag/ingest.py) read 14 Markdown files, 7 PDFs, 5 HTML pages, and 2 CSVs under [data/](../data/): 28 source files, including product CSV data. This verifies source files and loader coverage, not the quality of every source. |
| Hybrid keyword and vector retrieval | PASS | [retriever.py](../backend/rag/retriever.py) runs BM25 and Chroma vector search and combines rankings with reciprocal-rank fusion. Phase 3 tests passed. |
| Candidate reranking | PASS | [retriever.py](../backend/rag/retriever.py) applies the `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker and limits final results. Runtime model download/inference was not performed in this audit. |
| Grounded RAG citations and unsupported-answer refusal | PASS | [answer.py](../backend/rag/answer.py) validates numeric citations against retrieved chunks and returns `I don't know` for empty/low-confidence retrieval or invalid citations. This applies to RAG answers; tool-confirmed order responses are not RAG answers. |
| Live RAG retrieval against the packaged index and an LLM | UNTESTED | Tests passed, but no live provider call or fresh index build was made. The repository has local Chroma artifacts, which alone do not prove a deployment image has a usable index. |
| Fine-tuned 1B–3B model training and application integration | FAIL | The benchmark artifacts report a 1.5B Qwen model, but no model/adapter artifact is present in the repository and [router.py](../backend/agents/router.py) explicitly rejects `ROUTER_MODE=finetuned` as reserved. [context.md](./context.md) also records GPU training as pending. |
| Base-versus-fine-tuned accuracy and latency comparison | PASS | [results.md](../finetune/results.md), [colab.json](../finetune/results/colab.json), and [api.json](../finetune/results/api.json) record 140-sample results: base 72.1% / 148.7 ms, fine-tuned 98.6% / 196.2 ms, API 87.9% / 1511.7 ms. These stored results were not reproduced during this audit. |
| Meaningful fine-tuning/API cost comparison | FAIL | The same benchmark artifacts record `$0` per 1,000 requests. [config.py](../backend/config.py) defaults Groq prices to zero, and [metrics.py](../backend/reports/metrics.py) has no Gemini price configuration. `$0` is a free-tier/default assumption, not a measured cost estimate. |
| Edited/rejected replies are stored as feedback | PASS | Review endpoints in [reviews.py](../backend/api/reviews.py) persist the original reply, edit/rejection, reviewer, and reason. Phase 7 review tests passed. |
| Feedback influences future answers | PASS | [orchestrator.py](../backend/agents/orchestrator.py) retrieves route-matched prior corrections and approved prompt rules and passes them to Support/Orders. [learning.py](../backend/feedback/learning.py) bounds and de-identifies examples; Phase 8 tests include an edited-answer before/after case. This is prompt-context learning, not automatic model retraining. |
| Web chat and email channels | PASS | Web chat is in [chat.py](../backend/api/chat.py); Gmail IMAP/SMTP processing is in [email_poll.py](../backend/channels/email_poll.py) and [email_delivery.py](../backend/channels/email_delivery.py). Email tests use mocked IMAP/SMTP; no live mailbox was tested. |
| Automated/bulk email filtering and focused tests | FAIL | The current worktree version of [email_poll.py](../backend/channels/email_poll.py) contains no-reply, `Auto-Submitted`, `Precedence`, and mailing-list filters. No focused assertions for those filters are present in [test_phase6_email.py](../backend/tests/test_phase6_email.py); behavior is not yet demonstrated by tests. |
| Daily management report generation and email scheduling | PASS | [daily.py](../backend/reports/daily.py) aggregates volume, intents, refunds, feedback accuracy, latency, and token cost and queues report email. Phase 6C tests passed. Live scheduled delivery was not tested. |
| Slack escalation/error alerts and retry persistence | PASS | [outbox.py](../backend/outbox.py) persists Slack/email/LLM work with idempotency, bounded attempts, leases, and retry state. Mocked outbox tests passed; actual Slack delivery was not tested. |
| Guarantee that no message is lost under production failures | UNTESTED | Persistence and retry paths have unit tests, but no production database/provider outage or end-to-end live delivery test was performed. A codebase cannot establish an absolute “no lost messages” guarantee without operational verification. |
| Admin/agent login and server-side role authorization | PASS | JWT/cookie authentication and role dependencies are implemented in [auth.py](../backend/auth.py) and [api/auth.py](../backend/api/auth.py). Authentication and permission tests passed. |
| Live model-token streaming | FAIL | The public SSE endpoint in [chat.py](../backend/api/chat.py) first runs the complete pipeline, persists the reply, then emits chunks of the already-generated response. The UI displays those chunks progressively, but generation itself is not streamed from the provider. |
| Agent trace and tool-call visibility | PASS | Protected trace endpoints in [conversations.py](../backend/api/conversations.py) return router/specialist records, safe tool summaries, citations, tokens, latency, and cost fields. |
| Approve, edit, and reject workflow | PASS | [reviews.py](../backend/api/reviews.py) implements the three state transitions and preserves review metadata. The Conversations UI is in [page.tsx](../frontend/app/dashboard/conversations/page.tsx). |
| Analytics: auto-resolution, response time, cost/conversation, accuracy trends | PASS | Admin-only endpoints in [analytics.py](../backend/api/analytics.py) and charts in [analytics/page.tsx](../frontend/app/dashboard/analytics/page.tsx) expose these metrics and empty/loading/error states. Cost reliability remains subject to the zero-price issue above. |
| 50+ cases with expected outcomes and one-command runner | PASS | [cases.jsonl](../evals/cases.jsonl) and [run_evals.py](../evals/run_evals.py) implement a 60-case offline/live runner. The runner tests passed. A new offline run was not invoked because it writes result artifacts. |
| Current live evaluation meets its configured threshold | FAIL | The latest stored report, [latest.md](../evals/results/latest.md), records a live score of **75.0%**, below its **80%** threshold. It reports 62.5% citation rate and 90.0% tool accuracy. This audit did not rerun it. |
| Token usage and latency per request | PASS | [orchestrator.py](../backend/agents/orchestrator.py) records model token counts and latency on agent traces; the telemetry tests passed. |
| Token cost per request | FAIL | Cost fields exist, but default zero pricing causes Groq usage to appear free unless prices are configured; Gemini is currently treated as unpriced. See [config.py](../backend/config.py) and [metrics.py](../backend/reports/metrics.py). |
| Docker configuration | PASS | Root/backend [Dockerfiles](../Dockerfile), [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile), and [docker-compose.yml](../docker-compose.yml) configure API, frontend, outbox worker, report scheduler, and email poller. |
| Docker image build and Compose runtime | UNTESTED | No image build, `docker compose up`, container status, or log check was run. Compose includes an email poller and report scheduler that may send real email; do not start/rebuild these services until explicitly approved. |
| Live backend/frontend deployment | MISSING | No verified live URLs are supplied; README demo URL/video fields remain placeholders in [README.md](../README.md). Hugging Face/Vercel steps are documented in [deploy.md](./deploy.md), but no hosted deployment is verified. |
| Secrets supplied through environment variables | UNTESTED | Application settings read environment variables, [.env.example](../.env.example) contains blank secret placeholders, and [.gitignore](../.gitignore) excludes `.env`. The local `.env` was intentionally not opened, and no full Git-history secret scan was run, so local values/history are not certified. |
| FastAPI lifecycle and version requirement | FAIL | The current worktree pins `fastapi==0.115.12` in [requirements.txt](../backend/requirements.txt), but [main.py](../backend/main.py) still registers startup with deprecated `@app.on_event("startup")`; the test run emitted the deprecation warning. |
| Front-page links for customer chat and staff login | MISSING | [frontend/app/page.tsx](../frontend/app/page.tsx) redirects to `/dashboard` rather than offering “Customer chat” and “Staff login” choices. |
| Chat “New chat”, remembered email, suggested questions, and citation chips | FAIL | Current [chat/page.tsx](../frontend/app/chat/page.tsx) has an email input in the uncommitted worktree, but it is component state only (not remembered), has no New chat control or suggested questions, and renders citations as plain source text rather than chips. |
| README setup and Mermaid architecture diagram | PASS | [README.md](../README.md) contains setup instructions and a Mermaid architecture diagram. |
| Assessment write-up and final submission details | MISSING | `docs/WRITEUP.md` is absent. README still contains fine-tuning/demo placeholders; stored results exist separately in [finetune/results.md](../finetune/results.md). |

## Phase 1 conclusion

The implementation has substantial backend, dashboard, automation, and
evaluation coverage, and the isolated Python tests and frontend lint pass.
Passing mocked/unit tests do not establish live provider, email, Slack,
PostgreSQL, Docker, or hosted behavior. The most direct blockers are low-
confidence requests being escalated instead of clarified, no active fine-tuned
router, the failing stored live-eval score, cost defaults that report zero, and
the absence of a verified deployment and final submission assets.

## Manual actions before further phases

1. Review this audit and decide whether the existing uncommitted worktree changes
   are intended; they were not altered during Phase 1.
2. Provide/configure live provider/database credentials in the deployment
   secret store when ready; never paste secret values into chat or source.
3. Decide whether to proceed with Phase 2 fixes.
4. Approve Docker Compose startup/rebuild separately before it can start the
   email poller or report scheduler. No Compose service was started for this
   audit.
