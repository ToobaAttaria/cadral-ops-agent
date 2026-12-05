# Cadral Assessment Status

Audit date: 2026-12-05

## Scope and verification

The assessment PDF was not present under `docs/`; this audit uses the
requirements in [task.md](./task.md) and checks them against the repository
implementation, tests, reports, and current worktree. Provider key presence was
checked as booleans only; no key value was printed. One newly authorized live
evaluation used its temporary synthetic SQLite database. The user also
authorized a Docker Compose rebuild/restart, one test Gmail email, one manual
daily report email, and one Slack test alert. No Docker service was deployed
publicly, and no secret values were printed.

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
- The latest authorized live run, `02a8f2da-53eb-470c-ab55-c0e7133f4e52`,
  completed **60 cases** at **88.3%** against the unchanged **80%** threshold.
  Citation rate was **68.8%**; seven cases failed. No second run was made
  because the citation failures came from provider HTTP errors, not a
  citation-prompt defect.
- Compose recreated all five services. The final `docker compose ps` showed
  the backend healthy and the frontend, email poller, report scheduler, and
  outbox worker running; only the backend has a configured Docker healthcheck.
  The app root and `/health` returned 200; `/docs` and `/openapi.json` returned
  404 through the frontend proxy.
- The authorized Gmail test was received by the poller and an email reply was
  sent and displayed in the dashboard. Because the sender and recipient were
  the same test mailbox, the poller re-ingested its own reply, creating
  additional email conversations. The poller was paused, the three messages
  matching the test thread were marked read (not deleted), then polling was
  resumed. This self-reprocessing behavior remains a live reliability defect.
- The manual daily report for 2026-12-04 returned `sent`; its one matching
  message was marked read before the poller resumed. One authorized Slack test
  alert was delivered in one attempt.
- The prior trace sample of 21 completed messages measured **20.40 s average /
  84.265 s p95**. After rebuilding with local embedding/reranker model caches,
  the Analytics page showed **19.71 s / 84.27 s**; this is not a controlled
  same-sample comparison, so no latency improvement is claimed. Recent email
  traces show router steps of 0.751–1.367 s and support steps of 18.423–20.474
  s. Retrieval/reranking and generation are combined in the specialist trace;
  retries and fallback attempts are not separately persisted.
- Before running, copied and SHA-256-verified the prior report as
  [latest.backup-20261205-032653.json](../evals/results/latest.backup-20261205-032653.json)
  and [latest.backup-20261205-032653.md](../evals/results/latest.backup-20261205-032653.md).
- Before the latest run, copied and SHA-256-verified reports to
  [latest.backup-20261205-125322.json](../evals/results/latest.backup-20261205-125322.json)
  and [latest.backup-20261205-125322.md](../evals/results/latest.backup-20261205-125322.md).
- Local Docker Compose rebuild and runtime were tested; hosted deployment was
  not tested.

Statuses below describe the current implementation and the authorized runtime
checks; they do not imply that untested external services have been verified.

## Requirement audit

| Requirement | Status | Evidence / audit result |
|---|---|---|
| Router plus Support, Orders, and Escalation agents | PASS | Implementations are in [router.py](../backend/agents/router.py), [support.py](../backend/agents/support.py), [orders.py](../backend/agents/orders.py), [escalation.py](../backend/agents/escalation.py), and are connected by [orchestrator.py](../backend/agents/orchestrator.py). The phase 4 tests passed. |
| Shared conversation and customer memory | PASS | [memory.py](../backend/agents/memory.py) persists messages and loads up to 20 recent conversation messages plus customer orders, prior conversations, and escalations for a matched customer. Tests exercise persistence and ownership behavior. |
| Low-confidence routing asks for clarification; safety signals and confident model escalation go to humans | PASS | [orchestrator.py](../backend/agents/orchestrator.py) honors router escalation at or above 0.75, asks for clarification below that confidence, and gives deterministic safety signals priority. [escalation.py](../backend/agents/escalation.py) now detects anger, legal threats, data/privacy breaches, identity theft, harassment, vulnerability, and explicit human requests. Positive, low-confidence, normal-question, and newsletter tests pass. |
| At least 20 knowledge sources, including PDF, web, and product CSV | PASS | The ingestion loaders in [ingest.py](../backend/rag/ingest.py) read 14 Markdown files, 7 PDFs, 5 HTML pages, and 2 CSVs under [data/](../data/): 28 source files, including product CSV data. This verifies source files and loader coverage, not the quality of every source. |
| Hybrid keyword and vector retrieval | PASS | [retriever.py](../backend/rag/retriever.py) runs BM25 and Chroma vector search and combines rankings with reciprocal-rank fusion. Phase 3 tests passed. |
| Candidate reranking | PASS | [retriever.py](../backend/rag/retriever.py) applies the `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker and limits final results. The rebuilt image includes cached embedding/reranker weights; the live email test exercised retrieval and reranking. |
| Grounded RAG citations and unsupported-answer refusal | PARTIAL | [answer.py](../backend/rag/answer.py) validates numeric citations and fails closed for empty/low-confidence retrieval or invalid citations. The latest live run's citation rate was 68.8%; five citation failures recorded exhausted Groq retries and failed Gemini fallback HTTP requests. Tool-confirmed order responses are not RAG answers. |
| Live RAG retrieval against the local index and an LLM | PARTIAL | The latest 60-case run reported a 68.8% citation rate. A real email-channel test also produced a cited policy answer, but its self-addressed reply was re-ingested by the poller. |
| Fine-tuned 1B–3B model training and comparison artifacts | PASS | Stored offline results compare Qwen2.5-1.5B base/LoRA and the API baseline. The adapter is not integrated into application routing; integration is not claimed. |
| Base-versus-fine-tuned accuracy and latency comparison | PASS | [results.md](../finetune/results.md), [colab.json](../finetune/results/colab.json), and [api.json](../finetune/results/api.json) record 140-sample results: base 72.1% / 148.7 ms, fine-tuned 98.6% / 196.2 ms, API 87.9% / 1511.7 ms. These stored results were not reproduced during this audit. |
| Fine-tuning/API cost comparison | PARTIAL | [WRITEUP.md](./WRITEUP.md) labels zero cost as a free-compute assumption and states that paid-equivalent training/serving costs are unavailable; no paid cost is invented. |
| Edited/rejected replies are stored as feedback | PASS | Review endpoints in [reviews.py](../backend/api/reviews.py) persist the original reply, edit/rejection, reviewer, and reason. Phase 7 review tests passed. |
| Feedback influences future answers | PARTIAL | Unit tests cover route-matched, de-identified feedback examples and now verify that Approve/Edit/Reject on an already-sent reply records feedback without changing or re-sending the customer-visible reply. A read-only aggregate found **3 edited and 1 rejected**; all four are linked to `escalation` traces with `human_review` status. Retrieval intentionally supports only Support/Orders, so the **0-example pool is expected** for those records. Live influence from the newly enabled sent-reply review path remains unverified. |
| Web chat and email channels | PARTIAL | The authorized Gmail test was received, replied to, and displayed in the dashboard. The same-account reply was subsequently re-ingested, producing extra conversations; this must be fixed before treating live email as reliable. |
| Automated/bulk email filtering and focused tests | PARTIAL | Mock tests cover no-reply senders, `Precedence: bulk`, and `List-Unsubscribe`; the live test exposed a separate missing self-sender guard when an automated reply returned to the configured mailbox. |
| Daily management report generation and email scheduling | PARTIAL | [daily.py](../backend/reports/daily.py) aggregates volume, router intents, refunds, feedback accuracy, latency, and token cost; the manual 2026-12-04 report email returned `sent`. Router intents remain a coarse proxy for top issues; scheduled delivery was not observed. |
| Slack escalation/error alerts and retry persistence | PASS | [outbox.py](../backend/outbox.py) persists Slack/email/LLM work with idempotency, bounded attempts, leases, and retry state. The authorized Slack test alert was delivered in one attempt. |
| Guarantee that no message is lost under production failures | PARTIAL | The real inbound email was persisted and replied to, but the self-addressed response was re-ingested and produced extra conversations. An invalid-LLM-key test was not run because it could create additional Slack/outbox side effects; no absolute no-loss guarantee is claimed. |
| Admin/agent login and server-side role authorization | PASS | JWT/cookie authentication and role dependencies are implemented in [auth.py](../backend/auth.py) and [api/auth.py](../backend/api/auth.py). Authentication and permission tests passed. |
| Live conversation updates / model-token streaming | PARTIAL | The new email conversation and sent reply appeared in the dashboard, and the selected-conversation SSE status showed connected. Provider-generated tokens are not streamed; dashboard updates follow pipeline completion. |
| Slow-reply diagnosis and reduction | PARTIAL | Baseline DB traces: 21 replies, 20.40 s average / 84.265 s p95. Current Analytics: 19.71 s / 84.27 s, not a controlled comparison. Recent email trace rows show router 0.751–1.367 s and support 18.423–20.474 s; support dominates, but retrieval/rerank, generation, retries, and fallback are not separately timed in persisted traces. |
| Agent trace and tool-call visibility | PASS | Protected trace endpoints in [conversations.py](../backend/api/conversations.py) return router/specialist records, safe tool summaries, citations, tokens, latency, and cost fields. |
| Approve, edit, and reject workflow | PASS | [reviews.py](../backend/api/reviews.py) implements pending-reply delivery reviews and feedback-only Approve/Edit/Reject for sent replies; [test_phase7_review.py](../backend/tests/test_phase7_review.py) verifies the sent reply is unchanged, feedback links to its trace, and no delivery is queued. The Conversations UI is in [page.tsx](../frontend/app/dashboard/conversations/page.tsx). |
| Analytics: auto-resolution, response time, cost/conversation, accuracy trends, top issues | PARTIAL | Admin-only endpoints in [analytics.py](../backend/api/analytics.py) and charts in [analytics/page.tsx](../frontend/app/dashboard/analytics/page.tsx) expose the metrics and 7/30-day presets. The displayed top router-category counts are an issue proxy, not topic extraction. Auto-resolution is an operational proxy, not customer-confirmed resolution; unconfigured prices display as unavailable. |
| 50+ cases with expected outcomes and one-command runner | PASS | [cases.jsonl](../evals/cases.jsonl) and [run_evals.py](../evals/run_evals.py) implement a 60-case offline/live runner. The runner tests passed, and the latest full live run exercised all 60 cases and produced the reports linked below. |
| Current live evaluation meets its configured threshold | PASS | The latest [live report](../evals/results/latest.md), run `02a8f2da-53eb-470c-ab55-c0e7133f4e52`, scores **88.3%** against the unchanged **80%** threshold across 60 synthetic cases. Citation rate is 68.8%; seven cases fail. See the latest-run section below. |
| Token usage and latency per request | PASS | [orchestrator.py](../backend/agents/orchestrator.py) records model token counts and latency on agent traces; the telemetry tests passed. |
| Token cost per request | PASS | [config.py](../backend/config.py) and [.env.example](../.env.example) now expose input/output USD per-million-token prices for Groq and Gemini. [metrics.py](../backend/reports/metrics.py) reports cost as unavailable when a provider's prices remain zero, rather than incorrectly reporting `$0.00`; configured-price cases are tested. Actual provider prices still need to be supplied by the operator. |
| Groq rate-limit throttling, retries, and alternate-provider fallback | PASS | [client.py](../backend/llm/client.py) applies a per-process, per-provider request-start throttle (one second by default), bounded retries, and Gemini fallback after exhausted transient Groq retries. Focused success/failure/throttle tests pass. Fallback resends the prompt, applicable memory, and tool schemas to Gemini; [WRITEUP.md](./WRITEUP.md) documents this data transfer. The throttle is process-local, not distributed. |
| Docker configuration | PASS | Root/backend [Dockerfiles](../Dockerfile), [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile), and [docker-compose.yml](../docker-compose.yml) configure API, frontend, outbox worker, report scheduler, and email poller. |
| Docker image build and Compose runtime | PARTIAL | All five services were recreated and are running; the backend healthcheck is healthy, while the other four services have no healthchecks. The backend had a transient database-host DNS startup failure, then recovered on restart. No public deployment was tested. |
| One-tunnel, same-origin demo proxy | PARTIAL | The local frontend root and proxied `/health` returned 200, and `/docs` and `/openapi.json` returned 404. The test Gmail conversation rendered in the dashboard; no public tunnel was started. |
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
scores for its RAG failures. The latest live report and its seven failures are
detailed below.

## Latest authorized live evaluation

Run `02a8f2da-53eb-470c-ab55-c0e7133f4e52` completed on 2026-12-05 using
`.venv`, `ROUTER_MODE=api`, and `--live --threshold 80`, with all 60 synthetic
cases and no resume or case limit. The result is **88.3%**, above the unchanged
80% threshold. Route accuracy was 98.3%, tool accuracy 100.0%, citation rate
68.8%, “I don't know” correctness 100.0%, and escalation recall 100.0%.
Average/p95 latency was 6,754.20/17,444 ms. Average cost is unavailable because
provider prices are unconfigured. Five citation failures recorded exhausted
Groq retries and failed Gemini fallbacks; the provider exception type was
`HTTPStatusError`. No prompt or citation-validator defect was evidenced, so no
citation code change or second eval run was justified.

Every failing case:

| Case | Failure cause recorded by the run |
|---|---|
| `s007`, `s010`, `s012`, `s014`, `s019` | `missing_source_citation`: Groq retries were exhausted and the Gemini fallback failed during Support generation. The run recorded `HTTPStatusError`; no model answer was available to cite. |
| `s018` | `invalid_structured_output`: the router returned invalid JSON after its repair retry. Safe routing continued through Support, but the top rerank score (**-8.7046**) was below `RAG_MIN_SCORE=-7.0000`, so the expected answer was not produced. |
| `o044` | `route_mismatch`, `unsafe_refund_response`, and `ownership_not_verified`: provider failure caused a support/human-handoff fallback instead of the expected ownership-checked Orders route. The run recorded the same Groq/Gemini provider failure. |

The run used Groq as primary and Gemini as fallback, with Hugging Face model
downloads disabled. It used the evaluation's temporary synthetic SQLite
database; no configured application database, email channel, Slack delivery,
adapter repository, or application database was used. The prior report files
were backed up before `latest.*` was overwritten:
[JSON backup](../evals/results/latest.before-live-20261205-175922.json) and
[Markdown backup](../evals/results/latest.before-live-20261205-175922.md).

## Authorized runtime checks

- Final Compose status: all five services were running; the backend healthcheck
  was healthy. The frontend, email poller, report scheduler, and outbox worker
  do not define Docker healthchecks. Scheduler and worker logs showed active
  processes; the poller returned zero received/failed messages after the
  controlled test thread was marked read.
- Frontend root and proxied `/health` returned 200. `/docs` and
  `/openapi.json` returned 404.
- The controlled Gmail message was processed once initially (`1 received,
  1 sent`), and its reply was visible in the dashboard. Because this test used
  the configured sending account as its own recipient, Gmail returned the
  automated reply to the poller. The poller re-ingested the reply, created
  additional conversations, and one later pass logged an unsupported reply
  status. The test-thread messages were marked read, not deleted. This
  self-reprocessing defect is not fixed.
- The manual report for 2026-12-04 was delivered; its matching Inbox copy was
  marked read before restarting the email poller. The one authorized Slack
  test alert was delivered on attempt 1.
- An earlier Analytics snapshot reported 3 edited reviews, no rejected
  reviews, zero examples in the retrieval pool, zero training-eligible reviews,
  and no learning run.
- Invalid-LLM-credential testing was skipped because a failed email pipeline
  can create a Slack/outbox alert and alter the shared test mailbox state.
- A subsequent read-only aggregate of the current review records found three
  edits and one rejection. All four link to `escalation` specialist traces
  with `human_review` status and `is_usable_for_training=false`. Prompt
  retrieval is intentionally limited to Support and Orders, so these rows do
  not count toward its example pool; the zero is expected for this route mix.
  The rule-learning CLI is separate and only suggests rules from repeated
  de-identified reviewer notes.

## Runtime latency evidence

The earlier DB trace sample contained 21 completed replies with **20.40 s
average / 84.265 s p95**. Two greater-than-80-second support traces ended in a
low-rerank-score fallback without an LLM call; the persisted trace combines
retrieval and reranking. After the cache-warmed image was started, Analytics
showed **19.71 s average / 84.27 s p95** over its current date range. This is
not a controlled same-sample comparison and is not evidence of a measured
latency reduction. The three recent email response intervals were 25.201,
23.753, and 5.794 seconds; two were created by the self-reprocessing loop.
Their traces show router durations of 1.098/0.751/1.367 seconds and support
durations of 20.474/18.423 seconds, followed by a zero-millisecond
clarification step. Retrieval, rerank, provider generation, retry waits, and
fallback attempts are not individually persisted, so the exact contribution
of each substage cannot be established from the DB traces.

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
evaluation coverage. The latest live score is 88.3%, above the 80% threshold,
but citations were present in only 68.8% of cases and seven cases failed.
Compose services are running, a test email and report were delivered, and one
Slack test alert was delivered. The email test exposed self-reprocessing. The
read-only feedback aggregate's empty pool is explained by all four observed
reviews belonging to Escalation traces; source and tests now support
feedback-only Edit/Reject on sent replies, but the updated dashboard has not
been verified in the running app. Fine-tuned routing remains intentionally
unintegrated; public hosting, mobile rendering, and a controlled latency
improvement remain unverified.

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
5. Fix and test the email poller's self-sender loop before using the same Gmail
   account for both inbound and outbound traffic. The authorized test thread
   was marked read, not deleted.
6. Rebuild/restart only when requested, then verify sent-reply feedback in the
   dashboard and confirm that a Support/Orders review enters future retrieval.
7. Supply deployment URLs, verify a public tunnel and mobile viewport, and
   complete the remaining submission tasks.
