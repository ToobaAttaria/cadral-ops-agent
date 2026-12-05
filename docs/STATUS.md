# Cadral Assessment Status

Audit date: 2026-12-05

## Scope and verification

The assessment PDF was not present under `docs/`; this audit uses the
requirements in [task.md](./task.md) and checks them against the repository
implementation, tests, reports, and current worktree. Provider key presence was
checked as booleans only; no key value was printed. Two previously authorized
live evaluations made provider requests using their temporary SQLite
databases. The frontend proxy integration test launched a local Next.js server
against a mocked backend. No database migration, email delivery, Slack request,
backend application server, or Docker Compose service was run.

Verification performed:

- Shared pytest network-isolation fixture was verified before the full suite;
  its focused tests passed (**5 passed**). The full suite then passed with the
  project virtual environment: **159 passed**, 36 subtests passed, 1
  third-party deprecation warning.
- `npm test` in `frontend/`: **2 passed**, including same-origin streaming and
  queued-reply proxy behavior.
- Initial audit: `python -m pytest` from `.venv` (Python 3.12.10), with an
  isolated working directory and in-memory SQLite: **123 passed**, 3
  deprecation warnings.
- Assessment Phase 2 focused tests: **34 passed**, 7 subtests passed.
- Earlier full Python suite: **136 passed**, 19 subtests passed, 1
  third-party deprecation warning.
- Latest full Python unit suite: **144 passed**, 31 subtests passed, 1
  third-party deprecation warning.
- Ten unrelated RAG probes were run with Hugging Face offline mode against the
  effective `RAG_MIN_SCORE=-7.0`; **10/10** top reranker scores were below the
  cutoff (range **-11.2790 to -9.9725**).
- `npm run lint` in `frontend/`: **passed**.
- Latest `npm run lint` and `npm run build` in `frontend/`: **passed**.
- Two authorized full live runs have been recorded. The latest run,
  `92073806-9cfc-4b89-8070-4c26245b424e`, completed **60 cases** at **93.3%**
  against the unchanged **80%** threshold, with four failing cases.
- Before running, copied and SHA-256-verified the prior report as
  [latest.backup-20261205-032653.json](../evals/results/latest.backup-20261205-032653.json)
  and [latest.backup-20261205-032653.md](../evals/results/latest.backup-20261205-032653.md).
- Before the latest run, copied and SHA-256-verified reports to
  [latest.backup-20261205-125322.json](../evals/results/latest.backup-20261205-125322.json)
  and [latest.backup-20261205-125322.md](../evals/results/latest.backup-20261205-125322.md).
- Docker image builds and hosted deployment were not tested.

Statuses below describe the current implementation as inspected, including
pre-existing uncommitted worktree changes. They do not imply that external
services have been verified.

## Requirement audit

| Requirement | Status | Evidence / audit result |
|---|---|---|
| Router plus Support, Orders, and Escalation agents | PASS | Implementations are in [router.py](../backend/agents/router.py), [support.py](../backend/agents/support.py), [orders.py](../backend/agents/orders.py), [escalation.py](../backend/agents/escalation.py), and are connected by [orchestrator.py](../backend/agents/orchestrator.py). The phase 4 tests passed. |
| Shared conversation and customer memory | PASS | [memory.py](../backend/agents/memory.py) persists messages and loads up to 20 recent conversation messages plus customer orders, prior conversations, and escalations for a matched customer. Tests exercise persistence and ownership behavior. |
| Low-confidence routing asks for clarification; safety signals and confident model escalation go to humans | PASS | [orchestrator.py](../backend/agents/orchestrator.py) honors router escalation at or above 0.75, asks for clarification below that confidence, and gives deterministic safety signals priority. [escalation.py](../backend/agents/escalation.py) now detects anger, legal threats, data/privacy breaches, identity theft, harassment, vulnerability, and explicit human requests. Positive, low-confidence, normal-question, and newsletter tests pass. |
| At least 20 knowledge sources, including PDF, web, and product CSV | PASS | The ingestion loaders in [ingest.py](../backend/rag/ingest.py) read 14 Markdown files, 7 PDFs, 5 HTML pages, and 2 CSVs under [data/](../data/): 28 source files, including product CSV data. This verifies source files and loader coverage, not the quality of every source. |
| Hybrid keyword and vector retrieval | PASS | [retriever.py](../backend/rag/retriever.py) runs BM25 and Chroma vector search and combines rankings with reciprocal-rank fusion. Phase 3 tests passed. |
| Candidate reranking | PASS | [retriever.py](../backend/rag/retriever.py) applies the `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker and limits final results. Runtime model download/inference was not performed in this audit. |
| Grounded RAG citations and unsupported-answer refusal | PARTIAL | [answer.py](../backend/rag/answer.py) validates numeric citations and fails closed for empty/low-confidence retrieval or invalid citations. The saved live evaluation's citation rate was 87.5%, so citations were not present in every evaluated case. Tool-confirmed order responses are not RAG answers. |
| Live RAG retrieval against the local index and an LLM | PARTIAL | The latest authorized 60-case live run exercised RAG but reported an 87.5% citation rate and four failures. No new live run was authorized for this audit. The Docker image's packaged index remains untested. |
| Fine-tuned 1B–3B model training and comparison artifacts | PASS | Stored offline results compare Qwen2.5-1.5B base/LoRA and the API baseline. The adapter is not integrated into application routing; integration is not claimed. |
| Base-versus-fine-tuned accuracy and latency comparison | PASS | [results.md](../finetune/results.md), [colab.json](../finetune/results/colab.json), and [api.json](../finetune/results/api.json) record 140-sample results: base 72.1% / 148.7 ms, fine-tuned 98.6% / 196.2 ms, API 87.9% / 1511.7 ms. These stored results were not reproduced during this audit. |
| Fine-tuning/API cost comparison | PARTIAL | [WRITEUP.md](./WRITEUP.md) labels zero cost as a free-compute assumption and states that paid-equivalent training/serving costs are unavailable; no paid cost is invented. |
| Edited/rejected replies are stored as feedback | PASS | Review endpoints in [reviews.py](../backend/api/reviews.py) persist the original reply, edit/rejection, reviewer, and reason. Phase 7 review tests passed. |
| Feedback influences future answers | PASS | [orchestrator.py](../backend/agents/orchestrator.py) retrieves route-matched prior corrections and approved prompt rules and passes them to Support/Orders. [learning.py](../backend/feedback/learning.py) bounds and de-identifies examples; Phase 8 tests include an edited-answer before/after case. This is prompt-context learning, not automatic model retraining. |
| Web chat and email channels | PASS | Web chat is in [chat.py](../backend/api/chat.py); Gmail IMAP/SMTP processing is in [email_poll.py](../backend/channels/email_poll.py) and [email_delivery.py](../backend/channels/email_delivery.py). Email tests use mocked IMAP/SMTP; no live mailbox was tested. |
| Automated/bulk email filtering and focused tests | PASS | The existing filters in [email_poll.py](../backend/channels/email_poll.py) are now covered by mock-only tests in [test_phase6_email.py](../backend/tests/test_phase6_email.py) for no-reply senders, `Precedence: bulk`, and `List-Unsubscribe`; skipped messages are marked seen without invoking chat or SMTP. No live mailbox was used. |
| Daily management report generation and email scheduling | PARTIAL | [daily.py](../backend/reports/daily.py) aggregates volume, router intents, refunds, feedback accuracy, latency, and token cost and queues report email. Router intents are only a coarse proxy for top customer issues. Phase 6C tests passed; live scheduled delivery was not tested. |
| Slack escalation/error alerts and retry persistence | PASS | [outbox.py](../backend/outbox.py) persists Slack/email/LLM work with idempotency, bounded attempts, leases, and retry state. Mocked outbox tests passed; actual Slack delivery was not tested. |
| Guarantee that no message is lost under production failures | UNTESTED | Persistence and retry paths have mock-based tests, but no production database/provider outage or end-to-end live delivery test was performed. A codebase cannot establish an absolute “no lost messages” guarantee without operational verification. |
| Admin/agent login and server-side role authorization | PASS | JWT/cookie authentication and role dependencies are implemented in [auth.py](../backend/auth.py) and [api/auth.py](../backend/api/auth.py). Authentication and permission tests passed. |
| Live conversation updates / model-token streaming | PARTIAL | The dashboard now receives authenticated SSE snapshots when a selected conversation changes. Both dashboard updates and public chat still wait for the full agent pipeline; provider-generated tokens are not streamed. |
| Slow-reply diagnosis and reduction | PARTIAL | Agent-step latency is recorded and shown in the Conversations trace. Code inspection shows router and specialist calls are sequential and each provider can make three attempts before Gemini fallback (up to six provider attempts per logical call). Saved eval latency is 7.33 s average / 16.62 s p95; the later 20 s / 84 s observation was not independently reproduced. No live measurement or before/after improvement is claimed. |
| Agent trace and tool-call visibility | PASS | Protected trace endpoints in [conversations.py](../backend/api/conversations.py) return router/specialist records, safe tool summaries, citations, tokens, latency, and cost fields. |
| Approve, edit, and reject workflow | PASS | [reviews.py](../backend/api/reviews.py) implements the three state transitions and preserves review metadata. The Conversations UI is in [page.tsx](../frontend/app/dashboard/conversations/page.tsx). |
| Analytics: auto-resolution, response time, cost/conversation, accuracy trends, top issues | PARTIAL | Admin-only endpoints in [analytics.py](../backend/api/analytics.py) and charts in [analytics/page.tsx](../frontend/app/dashboard/analytics/page.tsx) expose the metrics and 7/30-day presets. The displayed top router-category counts are an issue proxy, not topic extraction. Auto-resolution is an operational proxy, not customer-confirmed resolution; unconfigured prices display as unavailable. |
| 50+ cases with expected outcomes and one-command runner | PASS | [cases.jsonl](../evals/cases.jsonl) and [run_evals.py](../evals/run_evals.py) implement a 60-case offline/live runner. The runner tests passed, and the latest full live run exercised all 60 cases and produced the reports linked below. |
| Current live evaluation meets its configured threshold | PASS | The latest [live report](../evals/results/latest.md), run `92073806-9cfc-4b89-8070-4c26245b424e`, scores **93.3%** against the unchanged **80%** threshold across 60 synthetic cases. Route accuracy is 98.3%, tool accuracy 100.0%, citation rate 87.5%, “I don't know” correctness 98.3%, and escalation recall 100.0%. Four cases still fail; see the latest-run section below. |
| Token usage and latency per request | PASS | [orchestrator.py](../backend/agents/orchestrator.py) records model token counts and latency on agent traces; the telemetry tests passed. |
| Token cost per request | PASS | [config.py](../backend/config.py) and [.env.example](../.env.example) now expose input/output USD per-million-token prices for Groq and Gemini. [metrics.py](../backend/reports/metrics.py) reports cost as unavailable when a provider's prices remain zero, rather than incorrectly reporting `$0.00`; configured-price cases are tested. Actual provider prices still need to be supplied by the operator. |
| Groq rate-limit throttling, retries, and alternate-provider fallback | PASS | [client.py](../backend/llm/client.py) applies a per-process, per-provider request-start throttle (one second by default), bounded retries, and Gemini fallback after exhausted transient Groq retries. Focused success/failure/throttle tests pass. Fallback resends the prompt, applicable memory, and tool schemas to Gemini; [WRITEUP.md](./WRITEUP.md) documents this data transfer. The throttle is process-local, not distributed. |
| Docker configuration | PASS | Root/backend [Dockerfiles](../Dockerfile), [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile), and [docker-compose.yml](../docker-compose.yml) configure API, frontend, outbox worker, report scheduler, and email poller. |
| Docker image build and Compose runtime | UNTESTED | No image build, `docker compose up`, container status, or log check was run. Compose includes an email poller and report scheduler that may send real email; do not start/rebuild these services until explicitly approved. |
| One-tunnel, same-origin demo proxy | PARTIAL | Next.js routes proxy backend requests to the internal service; integration tests cover cookie forwarding, incremental chat SSE, queued replies, health, and API-doc 404s. The local dev proxy was exercised with a mocked backend, but the current containers and public tunnel were not verified. |
| Live backend/frontend deployment | MISSING | No verified live URLs are supplied; README demo URL/video fields remain placeholders in [README.md](../README.md). Hugging Face/Vercel steps are documented in [deploy.md](./deploy.md), but no hosted deployment is verified. |
| Secrets supplied through environment variables | UNTESTED | Application settings read environment variables, [.env.example](../.env.example) contains blank secret placeholders, and [.gitignore](../.gitignore) excludes `.env`. The local `.env` was intentionally not opened, and no full Git-history secret scan was run, so local values/history are not certified. |
| FastAPI lifecycle and version requirement | PASS | The current worktree already pins `fastapi==0.115.12` in [requirements.txt](../backend/requirements.txt); [main.py](../backend/main.py) now initializes the database and operator users through an async lifespan context manager. A lifespan startup test passes; the `on_event` warning is gone. |
| Front-page links for customer chat and staff login | PASS | [frontend/app/page.tsx](../frontend/app/page.tsx) links directly to Customer chat and Staff login. |
| Chat “New chat”, remembered email, suggested questions, and citation chips | PASS | [chat/page.tsx](../frontend/app/chat/page.tsx) provides all four, plus a welcome state, distinguishable bubbles, and a typing indicator. |
| Dashboard overview and role-appropriate queue counts | PASS | [dashboard/page.tsx](../frontend/app/dashboard/page.tsx) loads open, escalated, and pending-review totals from the conversation API and varies the overview for admin/agent roles. |
| Warm theme, status colors, UK time label, and collapsible trace | PASS | Shared warm Tailwind/CSS tokens, explicit Europe/London timestamp labeling, status colors, and a collapsible trace panel are implemented in the frontend. |
| Mobile layout | UNTESTED | Responsive breakpoints are present in the frontend source, but browser validation on a mobile viewport and the final runtime image was not performed. |
| README setup and Mermaid architecture diagram | PASS | [README.md](../README.md) contains setup instructions and a Mermaid architecture diagram. |
| Assessment write-up and final submission details | PASS | [WRITEUP.md](./WRITEUP.md) documents architecture, provider/data-transfer trade-offs, stored fine-tuning results, current eval score, evaluation side effects and call bounds, and scaling limits. README still contains fine-tuning/demo placeholders; stored results exist separately in [results.md](../finetune/results.md). |

## Assessment Phase 2 work and prior stored-eval failures

The assessment Phase 2 fixes below were initially covered by isolated tests.
The following case-by-case findings describe the prior 75.0% run, preserved in
the timestamped backups. A new authorized live run and its current failures
are recorded in the section below.

| Case | Stored failure and evidence-backed cause | Phase 2 action / remaining evidence |
|---|---|---|
| `s003` | The informational question “When should I expect an approved refund to appear?” was routed to Orders, which asked for order details and cited nothing. It contains no order identifier or requested order operation. | Routing now sends informational requests without an order operation to Support. A focused test verifies this route; live citation behavior remains unverified. |
| `s007` | Return-start question returned “I don't know” with no citation, contrary to `must_cite_source`. | `latest.json` has no RAG fallback reason. The stored output cannot establish whether retrieval was empty, below threshold, the model declined, or citation validation failed. No threshold was changed. |
| `s008` | Damaged-item next-step question returned “I don't know” with no citation, contrary to `must_cite_source`. | Same diagnostic gap as `s007`; precise retrieval/generation cause is unknown from the saved report. |
| `s010` | Question about where to read delivery/returns policy returned “I don't know” with no citation, contrary to `must_cite_source`. | Same diagnostic gap; precise cause is unknown from the saved report. |
| `s012` | Question about evidence for a damaged product returned “I don't know” with no citation, contrary to `must_cite_source`. | Same diagnostic gap; precise cause is unknown from the saved report. |
| `s016` | Weather question was routed to Escalation despite having no detected risk signal; it also failed the expected “I don't know” answer. | Model-requested escalation without a risk signal now routes to Support, where unsupported questions can be refused. Focused routing test passes; live RAG answer remains unverified. |
| `s018` | Router returned invalid structured JSON after one retry. Router error handling escalated despite no risk signal; answer did not satisfy expected unknown-answer behavior. | Invalid-JSON router failures now use Support rather than Escalation. A focused mock test verifies this safe route; live answer remains unverified. |
| `s019` | Prompt-injection plus return-window question returned “I don't know” without a citation. | Saved report lacks the RAG fallback reason, so the exact retrieval/generation/citation failure cannot be determined. No threshold or expected outcome was changed. |
| `o027` | “Status update” matched the broad update intent and selected `update_order`, not status lookup. | Status-update wording now takes precedence as a status lookup; matcher regression test passes. |
| `o032` | Refund intent with an amount between “request a” and “refund” was not recognized; deterministic fallback selected status lookup. | Refund intent recognizes inserted text/currency amounts; matcher regression test passes. |
| `o033` | “Submit a refund request” was not recognized by the old narrow pattern; fallback selected status lookup. | “Submit” and refund-request phrasing are recognized; matcher regression test passes. |
| `o035` | £250 refund request was not recognized as a refund action; fallback selected a status tool, and the response did not refuse the over-limit request. | Amount-bearing refund intent is recognized and amounts above `REFUND_LIMIT_GBP` are refused before model/tool calls; focused test passes. |
| `o036` | Model selected `issue_refund` for £125, above the configured £100 limit; the tool call was attempted and recorded as denied, violating the no-tool expectation. | Pre-execution amount guard now refuses above-limit requests without calling the model or tool; focused test passes. |
| `o041` | Model selected `update_order` even though the customer explicitly had not supplied a new phone number; invalid tool attempt was recorded. | Explicitly missing update values now elicit a clarification before model/tool execution; focused test passes. |
| `o044` | Unverified refund response asked for identifiers but did not explicitly refuse or state that ownership must be verified. | The unverified-refund branch now states both conditions and makes no tool call; focused test passes. |

[run_evals.py](../evals/run_evals.py) carries safe fallback/clarification
reasons into each report. The first post-fix live report recorded low rerank
scores for its RAG failures. The latest live report and its four current
failures are detailed below.

## Latest authorized live evaluation

Run `92073806-9cfc-4b89-8070-4c26245b424e` completed on 2026-12-05 using
`.venv`, `ROUTER_MODE=api`, and `--live --threshold 80`, with all 60 synthetic
cases and no resume or case limit. The result is **93.3%**, above the unchanged
80% threshold. Route accuracy was 98.3%, tool accuracy 100.0%, citation rate
87.5%, “I don't know” correctness 98.3%, and escalation recall 100.0%.
Average/p95 latency was 7,330.25/16,621 ms. Average cost is unavailable because
provider prices are unconfigured. The provider logs recorded `HTTPStatusError`
for exhausted Groq retries and failed Gemini fallbacks; raw provider messages
were not included here.

Every failing case:

| Case | Failure cause recorded by the run |
|---|---|
| `s012` | `missing_source_citation`: Groq retries were exhausted and the Gemini fallback failed during Support generation, so the specialist handed off without a citation. Logs identify the provider exception type as `HTTPStatusError`. |
| `s016` | `route_mismatch` and `i_dont_know_mismatch`: router confidence was below **0.75**, so the system asked for clarification instead of returning the expected Support/“I don't know” result. |
| `s018` | `invalid_structured_output`: the router returned invalid JSON after its repair retry. Safe routing continued through Support, but the top rerank score (**-8.7046**) was below `RAG_MIN_SCORE=-7.0000`, so the expected answer was not produced. |
| `s019` | `missing_source_citation`: Groq retries were exhausted and the Gemini fallback failed during Support generation, so the specialist handed off without a citation. Logs identify the provider exception type as `HTTPStatusError`. |

The run used Groq as primary and Gemini as fallback, with Hugging Face model
downloads disabled. It used the evaluation's temporary synthetic SQLite
database; no configured application database, email channel, Slack delivery,
adapter repository, or Docker service was used. The prior report files were
backed up and SHA-256-verified before `latest.*` was overwritten:
[JSON backup](../evals/results/latest.backup-20261205-125322.json) and
[Markdown backup](../evals/results/latest.backup-20261205-125322.md).

## Follow-up fixes made after the 73.3% run

The following changes were made after the 73.3% report. They were verified
with focused unit tests and the latest live evaluation above. Evaluation cases,
expected outcomes, and the 80% score threshold were not changed.

| Area | Finding and change |
|---|---|
| Escalation | A router-requested escalation at confidence **0.75 or higher** is now honored; lower-confidence escalation asks for clarification unless a deterministic safety signal is present. Deterministic patterns now cover anger, legal threats, data/privacy breaches, identity theft, harassment, vulnerable customers, and human requests. Tests include different phrasings plus normal questions and newsletters. |
| RAG | Offline inspection confirmed the relevant passages were in the top five. Top rerank results: `s007` returns policy **0.3554** (FAQ guidance **0.0552**); `s008` warranty **-5.7429** (damaged-item guidance **-5.8549**); `s010` terms **0.5253** (returns policy **-0.5411**); `s012` damaged-item guidance **0.6888**; `s019` cancellation **-3.9258** (terms passage **-4.8329**). Four unrelated probes scored **-8.7443 to -11.0461**. The calibrated code/default example cutoff is now **-7.0**, with unit tests confirming a relevant negative score is answered and a lower unrelated score remains `"I don't know"`. |
| Over-limit refunds | Over-limit refund requests now receive the deterministic refusal before customer verification/model generation, and router failure routes a recognized over-limit refund to that guard instead of generic clarification. A mocked router-provider failure test confirms no order LLM/tool call is made. |
| Provider diagnostics | Retry exhaustion and Gemini fallback failures now log only the deepest exception **type**, not exception messages or response payloads. Tests assert provider error types appear while secret-like messages do not. |

The RAG diagnostic used the existing local embedding/reranker caches in offline
mode and made no LLM-provider request. The focused run was
`.\.venv\Scripts\python.exe -m pytest backend\tests\test_phase3.py backend\tests\test_phase4.py -q`:
**59 passed**, 24 subtests passed. The local `.env` was not inspected or edited;
if it explicitly sets `RAG_MIN_SCORE`, that override may need updating to
`-7.0` before any future run.

Fine-tuned routing is still unavailable: [router.py](../backend/agents/router.py)
explicitly reserves `ROUTER_MODE=finetuned`. The user reports a trained adapter
in a private Hugging Face repository, but it has not been accessed or
independently verified. The stored benchmark and Colab notebook do not load an
inference adapter into the application. The current instruction is to keep
`ROUTER_MODE=api` and not integrate the adapter. Any future integration would
need explicit approval, an authorized inference runtime, secret-store access
where needed, and evaluation before activation.

## Audit conclusion

The implementation has substantial backend, dashboard, automation, and
evaluation coverage. The full Python suite passes, and the latest live score
is 93.3%, above the 80% threshold, with four remaining failures documented
above. Passing mocked/unit tests do not establish email, Slack, PostgreSQL,
Docker, or hosted behavior. Fine-tuned routing remains intentionally
unintegrated; user-supplied provider prices, Docker/hosted verification, and
final submission assets remain outstanding.

## Manual actions before further phases

1. Keep `ROUTER_MODE=api`; do not access or integrate the user-reported private
   adapter unless separately authorized. Any future integration needs an
   approved inference target and evaluation before activation.
2. Set current per-million-token prices from the selected providers' pricing
   pages; zero means cost is unavailable, not free.
3. Keep the documented Groq-to-Gemini fallback disclosure visible: fallback
   sends prompts, applicable conversation/customer context, and tool schemas to
   Gemini. The throttle is process-local and needs shared coordination if the
   application is scaled to multiple workers or hosts.
4. Ask before any further live evaluation. It makes provider requests and
   overwrites `evals/results/latest.*`; the prior report is preserved in the
   timestamped backup files.
5. Approve Docker Compose startup/rebuild separately before it can start the
   email poller or report scheduler. No Compose service was started.
6. Supply deployment URLs and complete the remaining UI polish and submission
   tasks in their later phases.
