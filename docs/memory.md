# Cadral Progress Tracker

Last updated: 2026-12-04

## Completed

- Fixed live eval settings being first imported only after `LivePipeline` changed into its temporary DB directory. Since `Settings` uses a relative `.env` path, that caused the live pipeline to resolve routing/provider settings from the temporary directory rather than the invoking working directory. The configured singleton is now loaded before that directory change. `RouterAgent` reads `settings.router_mode` from that singleton; `LivePipeline` already passes its shared `LLMClient` into the router, support agent, and orders agent.
- Added safe `fallback_reason` type/message details to both router and specialist fallback traces and to each eval report case; router causes include only controlled safe summaries, and raw specialist exception messages are suppressed. Markdown reports now show the reason. The pre-fix mocked error showed the trace only contained `Router API request failed.` while its chained cause was `LLMClientError: Set GROQ_API_KEY or LLM_API_KEY to use Groq.` The new mocked regression tests initially failed with `KeyError: 'fallback_reason'`.
- Validation from empty temporary working directories with `.\.venv\Scripts\python.exe`: all 108 backend tests, all 5 fine-tuning tests, and all 9 eval tests pass. `git diff --check` passes. The live provider was not called; no `.env` or secret was read, printed, or logged.
- Fixed `LivePipeline.evaluate` passing a nonexistent case conversation ID into `AgentOrchestrator`. It now lets the orchestrator create a conversation on the first turn and remembers the returned ID by case conversation key, so later turns sharing that key reuse it. The mocked regression first reproduced `LookupError: Conversation was not found.` and passes after the fix.
- Added `--limit N` to run a prefix of the JSONL cases in either offline or live mode; values below one fail clearly. Updated the eval instructions to describe real live agent/tool execution against the temporary database and document `--limit`.
- Validation from empty temporary working directories with `.\.venv\Scripts\python.exe`: all 106 backend tests, all 5 fine-tuning tests, and all 8 eval tests pass. `python -m evals.run_evals --offline` passes 60/60; `--offline --limit 5` reports exactly the first five cases. `git diff --check` passes. No `.env` or secret was read, printed, or logged; no live provider call was made.
- Corrected Phase 9 live evaluation to exercise `AgentOrchestrator` and the real router, RAG-backed support agent, orders agent/tools, and escalation agent. Each live run uses a temporary seeded SQLite database with synthetic customers/orders and the configured real local RAG index; alerts are queued locally but not delivered. The live-only synthetic prompt was removed. Offline behavior, `--resume`, and `--live-delay-seconds` remain unchanged.
- Increased router output allowance to 1024 tokens, added balanced-brace JSON-object extraction (including fenced/prose-wrapped output), and retry once after invalid schema/JSON. Retry token and latency usage is aggregated into the router trace. Added mocked router parsing/retry tests and live-orchestrator adapter coverage.
- The pre-fix live probe for `s001`, `e045`, and `o041` could not reach the provider because no credential was present in the process environment. Each attempt returned `LLMClientError: Set GROQ_API_KEY or LLM_API_KEY to use Groq.` Static inspection confirmed the previous adapter used `max_tokens=512` and parsed the entire response directly with `json.loads`, but no provider raw output was obtained to prove which caused the reported failures. No `.env` or secret was read, printed, or logged; the requested five-case live pilot remains pending.
- Full-suite validation from empty temporary working directories with `.\.venv\Scripts\python.exe`: all 106 backend tests, all 5 fine-tuning tests, and all 6 eval tests pass. The full offline eval passes 60/60. The first backend full-suite run exposed `TypeError: ...answer_with_mocked_llm() got an unexpected keyword argument 'llm_client'`; preserved the existing default call shape when no injected client is supplied, then reran all 106 backend tests successfully. `git diff --check` passes. No live provider call was made.
- Implemented Phase 9 with 60 synthetic cases spanning support, orders/tools, escalation, citations, unknown questions, prompt injection, ownership, refund limits, and out-of-scope requests. `python -m evals.run_evals --offline` runs the deterministic fixture suite; `--live` uses the existing retrying LLM client, rate-limits between requests, supports `--resume`, enforces a configurable threshold, and writes JSON/Markdown reports with per-case outcomes, route/tool/citation/unknown/escalation scores, average/p95 latency, token totals, and average cost per request/conversation.
- Added mock-only eval-runner tests for metric math, mocked live responses, resume/threshold behavior, and redaction of generated contact details. Initial test failure `AssertionError: False is not true` came from checking a report after its temporary directory had been deleted; moved the assertion into the directory scope. The first offline report exposed failing cases `o035`, `o036`, and `e057`; fixed refund-intent handling and escalation false positives, after which all 60 fixture cases passed.
- Persisted request latency, input/output tokens, and configured estimated cost on router/specialist traces. Added `estimated_cost_available` plus a backward-compatible Phase 9 migration so missing provider prices are shown as unavailable, not falsely reported as free; the conversation trace UI now displays USD. No schema fields were added for token or latency data.
- The first final offline report attempt showed `WinError 5` replacing `evals/results/latest.json.tmp` with `latest.json`; file metadata and permissions were normal, and rerunning succeeded without a code change. Latest JSON and Markdown reports are generated from the passing fixture run.
- Final validation from separate empty temporary working directories with `.\.venv\Scripts\python.exe`: all 104 backend tests, all 5 fine-tuning tests, and all 6 eval-runner tests pass. Frontend lint and production build pass with no Next.js-loadable environment files present. Pylance reports no diagnostics in the changed implementation/test files; `backend/db/database.py` retains an unrelated existing unused `_connection_record` warning. `git diff --check` passes. Offline eval: 60/60 passed; route, tool, citation, "I don't know", escalation recall, and overall scores are all 100%. Fixture latency/cost figures are smoke-test measurements, not live model quality or spend. No live provider call was made, and no `.env` or secret was opened or logged.
- Implemented Phase 8 using the existing `feedback`, `messages`, and `agent_traces` rows; no migration or new table was needed. Specialist retrieval now uses route-matched BM25 examples (approved/edited positive examples and reasoned rejection notes), capped at three examples and 850 estimated prompt tokens. PII redaction covers emails, UK/international phones, order IDs, postcodes, address patterns, and known customer values. Support still uses current approved source excerpts for facts; orders still rely on validated tools.
- Added deterministic `python -m backend.feedback.learn` to group repeated de-identified review notes from the previous 90 days into `data/feedback/suggested_rules.md`. Suggestions are never loaded directly. Only explicit administrator-approved bullet rules in tracked `data/feedback/approved_rules.md` are read at runtime. Added `python -m backend.feedback.export_dataset` for deduplicated router `text`/`label` rows and edited-reply chat `messages`; exports require successful traces and `is_usable_for_training=true`. Generated customer-derived outputs are Git-ignored.
- Added admin-only `GET /api/v1/feedback/stats` and an Analytics feedback-learning card with action counts, eligible retrieval-pool size, per-prompt cap, training eligibility, last learn run, and loading/error/retry states. Added the documented `PATCH /api/v1/feedback/{feedback_id}` eligibility control for admins or the agent who reviewed that record; stats count only eligible records with a successful trace and valid customer-message route.
- Added mock-only Phase 8 tests for admin/agent/unauthenticated access, feedback eligibility ownership, BM25 route scoping and bounds, privacy redaction, approval/rejection prompt semantics, before/after reply change with a mocked LLM, suggestions not being auto-applied, and eligible de-identified exports. The first full backend run found `ImportError: cannot import name 'load_approved_prompt_rules'`; corrected the orchestrator to call `read_approved_prompt_rules`. A later focused run showed `edited: 2 != 1` and `last_learn_run: None` instead of the expected marker; corrected the fixture count and made the parser accept Windows CRLF line endings. Final validation from empty temporary working directories with the project venv passes all 101 backend tests and all 5 fine-tuning tests. Frontend lint and production build pass; Pylance reports no diagnostics in the changed feedback API, learning module, and tests (the existing FastAPI `on_event` deprecation warning remains elsewhere) and `git diff --check` is clean. Next.js was run with no loadable frontend env files present; no `.env` or secret was opened or logged.
- Implemented Phase 7D admin-only `GET /api/v1/analytics/summary` and `/timeseries` with inclusive UTC date ranges (maximum 366 days), response average/p95, auto-resolution, channel volumes, token costs, AI accuracy, escalations, and GBP refunds. Accuracy is unavailable until at least five feedback records exist; auto-resolution excludes any conversation with an edited/rejected reply or escalation.
- Extracted UTC bounds, feedback accuracy, response-time samples/statistics, and token-cost estimation into `backend/reports/metrics.py`; the daily management report and analytics endpoints now share these calculations. No database migration was needed.
- Replaced the Analytics placeholder with date controls, KPI cards, Recharts charts for accuracy, channel volume, per-conversation cost, and response time, plus loading, empty, insufficient-feedback, and error/retry states. Added Recharts to the frontend dependencies; `npm install` reported zero vulnerabilities.
- Added seeded in-memory API tests for admin authorization, `401`/`403`, date filtering, response-time/p95 and cost math, feedback threshold, auto-resolution, refund/escalation totals, timeseries, and empty ranges. Initial test errors were `AssertionError: 2 != 1` (exclusive UTC end bound included the next day), `401 != 422` (invalid-range check ran after removing the auth override), and then `403 != 422` (agent role still active during validation); corrected the day bound and ordered the checks with admin auth restored.
- Final validation from separate empty temporary working directories with `.\.venv\Scripts\python.exe`: all 92 backend tests and all 5 fine-tuning tests pass. Frontend `npm run lint` and `npm run build` pass; Pylance reports no diagnostics in the changed Python/TypeScript files; `git diff --check` passes. No `.env` or secret files were read, and no provider or email service was called. Updated the API, architecture, agents, design, context, and memory documentation.
- Implemented Phase 7C on `main`: added admin/agent-only paginated `GET /api/v1/conversations/{conversation_id}/traces`, returning router decision/reason, specialist steps, safe tool summaries, citations, latency, tokens, and estimated cost. Added idempotent `POST /api/v1/messages/{message_id}/approve`, `/edit`, and `/reject`; actions require a pending assistant reply and persist reviewer, timestamp, original/final text, reason, and trace in the existing `feedback` table. Web approval marks the reply sent, email approval queues through the existing outbox without inline SMTP, and rejection records the reason without queueing or sending.
- Kept review-pending web messages in `pending`. Added `messages.delivery_context_json` with the backward-compatible `phase7c_email_review_context` migration so pending email replies retain recipient and threading headers until review; context is cleared after review. No feedback-table migration was needed.
- Extended the Conversations dashboard with per-reply trace panels, safe citations and tool summaries, latency/cost/token details, and approve/edit/reject forms with visible request errors and persisted success states. Successful reviews identify the reviewer and expose the stored original/final text for edits. List, message, and trace data continue to refresh every five seconds.
- Added mock-only Phase 7C tests for role access, `401`/`403`, paginated/redacted trace payloads, pending-state transitions, double-approve idempotency, edit original/final feedback, email outbox queueing without SMTP, missing email context, rejection without sending, migration compatibility, and email review-context persistence. The first focused test run showed `AssertionError: 2 != 1` because the test requested page 2 but asserted page 1; corrected the test expectation. A later strengthened rejection test showed `NameError: name 'send_email' is not defined`; bound the mock in that test and reran successfully.
- Final validation from separate empty temporary working directories with `.\.venv\Scripts\python.exe`: all 88 backend tests and all 5 fine-tuning tests pass. Frontend `npm run lint` and `npm run build` pass; Pylance reports no diagnostics in the new review API and trace API; `git diff --check` passes. No `.env` or secret files were read, and no live provider/email service was called. Updated the API, architecture, agents, design, database, and project context documentation.
- Implemented Phase 7B conversation data and live web chat, committed on `main` as `e4b77c7`. Added admin/agent-only `GET /api/v1/conversations` with status, channel, assignment, and text filters plus bounded pagination and latest-message previews; added protected detail retrieval with ordered messages, sender, status, channel, and timestamps. Legacy `webchat` values are exposed as `web`; no schema migration was needed.
- Added public `POST /api/v1/chat/stream` using SSE and preserved `POST /chat`. Both routes share request validation, idempotency, orchestration, persistence, and error mapping. The stream emits incremental token frames only after the normal pipeline has validated and persisted the reply, followed by a `done` event containing message/conversation IDs and citations.
- Added public `/chat` with a channel=`web` request, streamed text display, and source citations. Replaced the dashboard Conversations placeholder with searchable/filterable/paginated left-side inbox, selected message history, channel/status badges, and five-second list/detail refresh.
- Added mocked conversation API tests for admin/agent access, unauthenticated `401`, forbidden `403`, filters, pagination, message ordering/status/timestamps, missing conversations, and public SSE event framing. The first focused test run showed `TypeError: can't compare offset-naive and offset-aware datetimes`; detail ordering now normalizes timestamps before comparing. First frontend lint showed `react-hooks/set-state-in-effect` for effect-triggered fetches/state clearing; initial loads are scheduled and stale detail is hidden by the selected ID. All 79 backend tests and 5 fine-tuning tests pass from empty temporary directories; frontend lint and production build pass.
- Updated the API and architecture contracts and this progress tracker for Phase 7B. No external provider calls or secret/config-file reads were used.
- Implemented Phase 7A operator authentication: idempotently seeds configured admin/agent accounts from `ADMIN_EMAIL`/`ADMIN_PASSWORD` and `AGENT_EMAIL`/`AGENT_PASSWORD` using bcrypt; incomplete pairs and duplicate operator emails fail explicitly. Passwords over bcrypt's 72-byte input limit are rejected rather than truncated.
- Added `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, and cookie-clearing logout. Login returns a short-lived HS256 JWT and sets it as an HttpOnly cookie. API clients may use Bearer tokens. JWTs require at least 32 bytes of `JWT_SECRET`; user active status and current role are checked against the database on every authenticated request. `require_roles("admin")` and `require_roles("admin", "agent")` provide server-side role dependencies; customer `POST /chat` remains public.
- Replaced wildcard CORS with comma-separated `CORS_ALLOWED_ORIGINS`; added token duration, cookie secure/SameSite settings, and JWT/operator variables to `.env.example`.
- Created the Next.js + React + TypeScript + Tailwind dashboard shell: `/login`, protected `/dashboard`, Conversations, admin-only Analytics navigation, role guard, and logout. The frontend keeps the JWT in an HttpOnly cookie (not localStorage/sessionStorage), sends credentialed requests using `NEXT_PUBLIC_API_URL`, and has `frontend/.env.example`.
- The first `npm install` command ran from the repository root and failed with `ENOENT: ... E:\\Cadral\\cadral-ops-agent\\package.json`; it was rerun from `frontend/`. The initial Next 14 audit found critical Next.js and high-severity PostCSS advisories, so the app was upgraded to Next 16.5.0/React 19.2.0 and PostCSS 8.5.23.
- The first Next 16 lint run failed with `ESLint couldn't find an eslint.config.(js|mjs|cjs) file` because ESLint 9 no longer loads `.eslintrc`; replacing it with the flat config fixed lint. A later full audit found two low-severity ESLint/plugin-kit advisories; upgrading ESLint to 9.39.5 resolved them. Final frontend lint, production build, and full `npm audit` pass; audit reports zero vulnerabilities.
- During final validation, npm commands were initially run from the repository root and reported `ENOENT ... package.json` and `ENOLOCK`; rerunning them from `frontend/` passed. No source changes were needed for this working-directory error.
- Added isolated API tests for login success/failure, cookie and bearer sessions, invalid/expired tokens, admin-vs-agent 403, role-change invalidation, idempotent hashed account seeding, missing JWT config, secure cross-site cookie configuration, and logout. All 10 focused authentication tests pass. The complete backend suite passes 74 tests and the fine-tuning suite passes 5 tests from an empty temporary working directory using the project venv. Pylance diagnostics for the auth implementation/tests are clean.
- Implemented Phase 6C daily management reports in `backend/reports/daily.py`: UTC-day conversation volume by channel, top router intents, GBP refunds, escalations, approval-rate accuracy proxy, average completed response time, token totals, and estimated token cost. Missing feedback and unpriced providers are explicitly shown as unavailable.
- Added an HTML report email with a plain-text alternative. The report is persisted as outbox `kind=email` to `REPORT_RECIPIENT`, with `daily-management-report:<date>` idempotency and a deterministic Message-ID. Generic email delivery now supports HTML alternatives; retry behavior reuses existing SMTP/outbox handling.
- Added `python -m backend.reports.daily` with `--date`, `--dry-run`, and `--loop`; the loop schedules the prior complete UTC day at `REPORT_HOUR_UTC`. Documented deployment cron and continuous outbox worker operation.
- Added mocked tests for period aggregation, accuracy/no-feedback handling, provider pricing gaps, HTML escaping, MIME fallback, idempotent delivery, dry-run, and UTC scheduling. The first isolated run failed in the fixture with `sqlite3.IntegrityError: FOREIGN KEY constraint failed` while inserting a refund because its referenced tool-call fixture had not been flushed; adding an explicit fixture flush fixed it. The focused report tests then passed.
- The first Windows CLI smoke test printed the GBP symbol and dash as replacement characters; configuring stdout as UTF-8 before report output fixed the display. CLI dry-run now prints the expected GBP figures and does not enqueue mail.
- Final validation from empty temporary working directories with the project venv passed: 64 backend tests and 5 fine-tuning tests. Pylance syntax/type diagnostics are clean for the new report module and tests; `git diff --check` passes.
- Added `REPORT_RECIPIENT` and `REPORT_HOUR_UTC` to `.env.example`; configured existing Groq price variables for token-cost estimates. No database migration was needed.
- Implemented Phase 6B durable delivery: an idempotent database outbox now handles queued email replies, Slack alerts, and failed LLM calls, with atomic leases, bounded exponential backoff, per-item attempt limits, safe error codes, and `pending`/`sent`/`failed` states. Added a backward-compatible migration and shared startup initialization used by the API, email poller, and worker.
- Added `send_alert` with a four-second HTTPX timeout. Escalations queue customer, channel, short summary, and conversation ID in the escalation transaction. Chat API, LLM, SMTP, and IMAP failures enqueue safe alerts; a missing/invalid/failing webhook warns and does not crash the request. HTTPX request logs redact the configured webhook URL.
- Email replies are committed to the outbox before inbound mail is marked read; SMTP delivery runs immediately after queueing and retries through `python -m backend.workers.outbox`. Human-review replies remain pending and are never sent automatically.
- Failed LLM request payloads are durably queued after provider retry exhaustion. The outbox worker replays them and stores successful output in `result_json` for review; it does not silently replace a customer-facing fallback.
- Added mocked tests for Slack success/failure/missing and invalid configuration, webhook redaction, SMTP delivery and safe error handling, email idempotency and retries, API/IMAP/LLM alerts, LLM replay results, escalation details, and the legacy outbox migration. The initial focused test exposed `TypeError: can't compare offset-naive and offset-aware datetimes` in SQLAlchemy's bulk-update evaluator; disabling ORM synchronization made the database evaluate the UTC claim predicate. A subsequent stale-object assertion (`'queued' != 'sent'`) and naive timestamp assertion were fixed by refreshing/normalizing only the test values.
- Baseline before Phase 6B changes passed: 42 backend tests and 5 fine-tuning tests. Final full suites from an empty temp directory pass: 56 backend tests and 5 fine-tuning tests; backend compilation and `git diff --check` pass. The standalone outbox worker initializes the database and reports an empty queue successfully.
- Added `httpx` to backend requirements and documented Slack/outbox variables, retry behavior, worker commands, and the fact that asynchronous LLM retry outputs require review.
- Implemented Phase 6A email and web chat: `/chat` accepts `channel="web"`; the Gmail IMAP poller supports one-shot and `--loop` modes, parses plain-text/HTML MIME bodies, passes the inbound `Message-ID` as the idempotency key, and sends replies through Gmail SMTP.
- Email assistant messages move from `pending` to `queued` before SMTP delivery. The poller stores human-review replies as pending without sending, marks inbound mail read only after durable outbox/human-review storage, and lets the worker retry transient SMTP failures without logging credentials or message contents.
- Fixed the email delivery-state regression: inbound customer messages remain `sent`, while unsent email assistant messages start `pending`. The original focused failures reported `AssertionError: 0 != 1 : PollSummary(received=1, sent=0, pending_human=0, deferred=0, failed=0)` because the poller saw the reply as already sent and skipped SMTP.
- Fixed retry classification so permanent SMTP responses are not retried as transient socket errors. Mocked tests cover delivery, pending human review, idempotency, transient retry, permanent failure without provider-response logging, and the web chat route.
- The complete test suites pass from an empty working directory using the project venv: 42 backend tests and 5 fine-tuning tests. Compilation and `git diff --check` pass; no live Gmail access was used.
- Updated the plan and project documentation to use web chat and email as the supported channels.
- Implemented Phase 5 fine-tuning assets: a resumable, deduplicating API dataset generator; Colab and Kaggle Unsloth/Qwen2.5-1.5B-Instruct 4-bit LoRA classifier notebooks; the Groq held-out benchmark; and the JSON-to-Markdown comparison report.
- Generated and verified 700 synthetic examples balanced across support (234), orders (233), and escalation (233), split deterministically into 560 train and 140 test rows. Verified no duplicate text or detected email/phone contact details.
- Benchmarked the configured `openai/gpt-oss-20b` Groq model on all 140 test rows: 87.86% accuracy, 1,511.7 ms average latency, and $0/1,000 requests at the free-tier default. Two responses produced no parseable label and count as invalid/incorrect; per-class metrics are in `finetune/results/api.json`.
- Fixed the benchmark's initial empty-output failure: the 8-token generation cap was consumed by the model's reasoning (finish reason `length`), leaving response text empty. Increasing the cap to 256 returned labels; the final run completed with 2 invalid outputs.
- Generated `finetune/results.md` from the API benchmark. The base/fine-tuned comparison rows will appear after a user-run Colab or Kaggle session saves `colab.json`.
- Added focused fine-tuning tests for stratification, dataset privacy filtering, classification metrics, cost configuration, and comparison-result parsing. The 5-test fine-tuning suite and 35-test backend suite pass; notebook JSON and code cells parse.
- Added `finetune/train_kaggle.ipynb`, preserving the Colab prompt, model, training settings, evaluation metrics, and result fields. It locates the JSONL inputs under `/kaggle/input/`, reads `HF_TOKEN` through Kaggle Secrets, saves `colab.json` and the adapter under `/kaggle/working/`, retains the GPU check and asks for the Hub repository ID. Notebook JSON and embedded code syntax were validated with the project venv; core training/evaluation cells and output fields were checked against the Colab notebook.
- Added optional `GROQ_INPUT_PRICE_PER_MILLION_USD` and `GROQ_OUTPUT_PRICE_PER_MILLION_USD` settings, defaulting to zero for free-tier cost estimates.
- Fixed the Phase 4 support regression: history remains available to answer generation but no longer pollutes the retrieval query. Calibrated the default `RAG_MIN_SCORE` to 1.5 based on the relevant return-policy query's 1.9407 reranker score; unrelated electric-scooter and CEO queries scored below -8. The RAG prompt now explicitly requires numeric citations on every factual sentence.
- RAG results now include status, exact fallback reason, provider/model, and token usage; these fields are persisted in the support trace. Live `/chat` answered the return-policy question with a citation to `data/pdf/returns-policy.pdf`, page 1.
- Fixed explicit-order handling: the selected tool is determined from the request when needed, the extracted order number overrides model arguments, and a deterministic validated tool call is used if the model returns no tool call or fails. Unspecified refund amounts use the server-verified remaining balance; customer reason text is retained. Duplicate refunds and cross-customer order access are denied without exposing order details.
- Added Phase 3/4 regression tests for relevant low rerank scores, citation prompting, support retrieval-query separation, trace fallback metadata, explicit refund tool fallback, missing-amount safety, provider failure, duplicate balance, and ownership checks. `.\.venv\Scripts\python.exe -m unittest discover -s backend\tests` passes all 35 tests; backend compilation and `git diff --check` pass.
- Ran all four requested orchestrator scenarios against a disposable SQLite clone: return policy answered with citations; CAD-UK-100002 refunded for £38.97 with reason “it arrived damaged”; repeat refund denied as already issued; CAD-UK-100004 denied as not found for the identified customer. The first live verification also recorded that £38.97 refund in the original local `app.db`; no payment-gateway request was made.
- Completed Phase 4: added shared conversation/customer memory, validated API-mode routing, RAG support specialist, function-calling order specialist, database-backed status/refund/update tools, deterministic escalation, and orchestration with persisted agent/tool traces.
- Added synchronous unauthenticated `POST /chat`, optional body/header idempotency, explicit validation/access/database errors, and `scripts/show_test_orders.py`.
- Added refund audit records and backward-compatible startup migration for existing `tool_calls`/`agent_traces` schemas. Response citations are persisted so idempotent replays preserve them.
- Added `ROUTER_MODE=api|finetuned` and `REFUND_LIMIT_GBP`; fine-tuned routing remains reserved for Phase 5. Added final RAG answer normalization for full-width citation brackets and non-breaking hyphens.
- Added isolated Phase 4 tests for memory and ownership, router output, refund safety/idempotency, model-selected order tools, escalation, orchestration fallback/replay, API registration, the order listing script, and schema migration.
- Ran Phase 3 and Phase 4 tests through `.\.venv\Scripts\python.exe`: 35 tests pass. Python compilation passed; focused Pylance diagnostics found no issues (the existing FastAPI `on_event` deprecation warning remains).
- Updated the API, agents, architecture, database, and project context documentation to distinguish implemented Phase 4 behavior from planned features.
- Implemented Phase 2, part 2 ingestion tooling: Markdown-to-PDF conversion, retrying web-page fetch/cleanup, and product-table CSV export.
- Added the initial RAG ingestion package: PDF, Markdown, HTML, and CSV row loaders; model-tokenizer chunking (500 tokens, 80 overlap); stable chunk IDs and metadata; CPU BGE embeddings; persistent ChromaDB rebuilds; and a JSON BM25 corpus.
- Verified `data/apify/export.json` as valid JSON: 7 records, 3 unique domains, all records have titles and text of at least 1,828 characters, with no duplicate URLs or empty/short text. Imported the 7 pages as UTF-8 Markdown into `data/docs`; source URLs now drop query strings, fragments, and encoded `%23` text-fragment suffixes. Deterministic URL-derived filenames continue to overwrite rather than duplicate; the importer wrote the same 7 files on reruns.
- Preserved each Apify page's source URL as the ingested citation source by reading its `Source URL:` header in `load_markdown`. Added a focused test that checks the URL and title metadata.
- Rebuilt the RAG index after URL cleanup: PDF 7, Markdown 14, HTML 5, CSV 2 (28 source documents total), with 138 Chroma and 138 BM25 chunks; before the Apify import there were 21 documents and 114 chunks. Verified all 7 indexed Apify source URLs are clean.
- Tested citations from both Citizens Advice pages whose original URLs contained query/text-fragment suffixes; their answers cite the cleaned canonical URLs.
- Verified three real retrieval paths with fixture LLM output to avoid `.env`/secret access: a parcel-responsibility answer cited the House of Commons Library URL; the Northfield delivery answer cited the existing shipping PDF; the electric-scooter question returned `I don't know` below threshold (-8.7816 versus 1.5). The retrieval and citation mapping used the rebuilt index.
- Ran the Phase 3 test module through the project venv from an empty working directory; all 17 tests passed. URL cleanup, importer reruns, and `git diff --check` passed.
- Added the ingestion dependencies, configured the PyTorch CPU wheel index, and documented `CHROMA_PATH` and `EMBEDDING_MODEL` in `.env.example`.
- Installed backend requirements into `.venv`; generated seven PDFs, exported 40 products, and built the indexes with 105 matching ChromaDB/BM25 chunks (7 PDFs, 7 Markdown files, 3 HTML pages, and 2 CSVs).
- Rebuilt the indexes a second time and verified the chunk counts remained at 105 without duplicates. Checked PDF currency characters, cleaned HTML output, and product CSV row count.
- Added the Groq-default/Gemini-optional LLM wrapper with bounded exponential retries, timeouts, token usage, latency, and normalized function calls.
- Added BM25 plus Chroma vector retrieval with reciprocal-rank fusion, CPU cross-encoder reranking (top 20 to top 5), score metadata, and source locations.
- Added retrieved-context-only answer generation, citation-number/location validation, the configurable `RAG_MIN_SCORE` refusal, and the `python -m backend.rag.ask` JSON CLI.
- Added Phase 3 configuration, provider dependencies, and 10 focused unit tests. Verified hybrid ranking against the persisted index and exercised the unknown-answer CLI path.
- Added `--debug` output for retrieved source/score pairs, `RAG_MIN_SCORE`, raw LLM output, and explicit fallback reasons.
- Fixed citation parsing to accept `[1]`, `[1][2]`, `[1, 2]`, and full-width `【1】【2】` markers. Answers now fail closed only when there is no recognized citation or a cited ID is outside the retrieved chunks; citations grouped at the end no longer cause valid answers to be discarded.
- Diagnosed the three reported failures with live debug runs: reranker scores were all above threshold (8.8728, 8.5758, and 5.3328), while citation format/placement validation rejected the raw outputs.
- Updated the CLI to emit UTF-8 so valid Unicode model output (including full-width citations and typographic dashes) prints correctly on Windows.
- Added citation-format, answer-end citation, invalid-ID, no-citation, and debug-reason tests. The 13-test suite, Python compile, Pylance, and whitespace checks pass.
- Ran the five requested live Groq CLI questions without debug; supported questions now return cited answers, while unsupported questions return the no-citation refusal.
- Read and used `docs/task.md` as the project source of truth.
- Created `docs/prd.md`.
- Created `docs/architecture.md`.
- Created `docs/rules.md`.
- Created `docs/phases.md`.
- Created `docs/design.md`.
- Created `docs/database.md`.
- Created `docs/api.md`.
- Created `docs/agents.md`.
- Created the project-root `README.md`.
- Completed Phase 0: Setup + Docs.
- Completed Phase 1: Database + Backend skeleton.
- Created the FastAPI application entry point, health endpoint, CORS, logging, settings, SQLAlchemy engine, and database package.
- Implemented every documented core and operational database table in `backend/db/models.py`.
- Created `backend/seed.py` and verified repeat reseeding.
- Verified seed counts: 2 users, 50 customers, 40 products, 100 orders, and 245 order items.
- Verified `/health` returns `{"status":"ok","db":"connected"}`.
- Completed Phase 2, part 1: created 14 fictional Northfield Home & Living knowledge documents and a 30-row FAQ CSV.
- Added seven return, refund and delivery source documents under `data/pdf_source/` and seven customer-information and product documents under `data/docs/`.
- Set consistent UK policies across the documents: 30-day change-of-mind return window, 14-day statutory online cancellation notice plus 14 days to return, £100 automatic refund limit, £4.95 standard delivery below £50 and free delivery at/above £50, UK delivery estimate of 3-5 working days, and standard refund processing of 5 working days plus 5-10 working days for provider posting.
- Created `data/csv/faq.csv` with columns `question,answer,category` and 30 entries covering orders, shipping, returns, refunds, payments and accounts.
- Validated that all 14 knowledge documents contain 300-600 words and the FAQ CSV has the requested header and 30 data rows across the six requested categories.

## In Progress

- **Current phase:** Phase 9 complete (evals and monitoring)
- **Current files:** `backend/agents/orchestrator.py`, `evals/run_evals.py`, their tests, and Phase 9 docs.
- Current regression suites pass: 108 backend tests, 5 fine-tuning tests, and 9 eval tests from empty temporary working directories. Offline eval previously passed 60/60; this task did not call a live provider.
- Phase 5 assets are complete, but GPU training/evaluation and the Hub push remain user-run steps; no large model was downloaded or run locally.

## Next

1. Stop at Phase 9; start Phase 10 only when requested.
2. Run GPU training and evaluation later through Colab or Kaggle; do not download a large model locally.

## Known Bugs

- Two existing URLs in `data/web_urls.txt` returned HTTP 404; three pages were saved successfully and the failed URLs were reported.
- The optional `google-generativeai` package emits a deprecation warning on import; its function-schema conversion was tested, but no live Gemini API call was made.
- One local demo `app.db` test run recorded a £38.97 refund for `CAD-UK-100002`; this database-side action does not call a payment gateway. The four repeatable scenario checks used a disposable database clone that was removed after testing.
- The legacy-schema migration test currently covers SQLite; a PostgreSQL migration has not been exercised.
- SQLAlchemy creates `app.db` from the default SQLite URL.
- The selected provider quota and reranker model must be verified against the local/free-tier environment.
- Supabase versus SQLite deployment mode is not yet finalised for hosted demo use.
- The seed script drops and recreates the schema; use it only with a disposable demo database.
- Gmail polling has only been verified with mocked IMAP/SMTP; no live account test has been performed.
- Phase 7A-7D dashboard features are implemented. Cross-site browser deployments need HTTPS and `AUTH_COOKIE_SAMESITE=none`; frontend routing guards are for UX, while backend APIs must apply role dependencies.
- Phase 7B's SSE progressively sends validated persisted reply text after generation; it does not expose raw provider tokens before citation validation.
- The Colab/Kaggle training/evaluation and Hugging Face adapter push are not yet executed; the notebooks read `HF_TOKEN` from their respective secret stores and do not print it.
- The API benchmark counted two model responses without a parseable label as invalid; current aggregate metrics include both as incorrect.

## Decisions Made

- Keep [task.md](./task.md) as the requirement source of truth.
- Use the following documented precedence: task, PRD, architecture, coding rules.
- Build backend in FastAPI and frontend in Next.js.
- Use Groq/Gemini as the free-tier large-model providers.
- Use ChromaDB plus BM25 and a reranker for hybrid RAG.
- Use SQLite locally and support Supabase for hosted persistence.
- Use web chat and Gmail email; the demo must provide at least two channels.
- Use Slack webhooks for escalation and error alerts.
- Use Vercel for the frontend and Render or Docker-compatible free hosting for the backend.
- Fine-tuning will target a 1B-3B open-source model for route or tone classification.
- Colab or Kaggle GPU training can run in parallel with implementation work.
- Human edits, approvals, and rejections will be persisted as feedback.
- Refund and order actions require server-side validation and will not be fabricated.
- All external API calls require persistence and bounded retry handling.
- AI answers require citations or "I don't know".
- Phase 4 chat is synchronous and unauthenticated; add authentication and abuse controls before public deployment.

## Env Vars Needed

No real values should be placed in source control.

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq model inference |
| `GEMINI_API_KEY` | Gemini model fallback/inference |
| `LLM_API_KEY` | Legacy/generic Groq key fallback |
| `LLM_PROVIDER` | Selected provider: `groq` or `gemini` |
| `LLM_MODEL` | Optional provider model override |
| `RAG_MIN_SCORE` | Minimum cross-encoder score for answering (default `1.5`) |
| `ROUTER_MODE` | `api` for Phase 4; `finetuned` is reserved for Phase 5 |
| `REFUND_LIMIT_GBP` | Maximum amount allowed per automated refund |
| `GROQ_INPUT_PRICE_PER_MILLION_USD` | Optional paid-equivalent input token price for API benchmark estimates |
| `GROQ_OUTPUT_PRICE_PER_MILLION_USD` | Optional paid-equivalent output token price for API benchmark estimates |
| `CHROMA_PATH` | Persistent ChromaDB and BM25 index directory |
| `EMBEDDING_MODEL` | Sentence-transformer embedding model |
| `SUPABASE_URL` | Hosted Supabase database/API URL |
| `SUPABASE_ANON_KEY` | Supabase client access |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only Supabase administration; never expose to frontend |
| `DATABASE_URL` | SQLite or PostgreSQL connection URL |
| `SLACK_WEBHOOK_URL` | Escalation and error notifications |
| `EMAIL_ADDRESS` | Gmail inbox and SMTP account |
| `EMAIL_APP_PASSWORD` | Gmail app password; keep secret |
| `EMAIL_POLL_INTERVAL_SECONDS` | Background email polling interval |
| `JWT_SECRET` | HS256 signing secret; at least 32 bytes |
| `JWT_ACCESS_TOKEN_MINUTES` | Operator access-token lifetime |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Seeded administrator login |
| `AGENT_EMAIL` / `AGENT_PASSWORD` | Seeded agent login |
| `AUTH_COOKIE_SECURE` | Require HTTPS for the auth cookie |
| `AUTH_COOKIE_SAMESITE` | Cookie policy (`lax`, `strict`, or `none`) |
| `CORS_ALLOWED_ORIGINS` | Comma-separated browser frontend origins |
| `REPORT_RECIPIENT` | Management email recipient for daily reports |
| `REPORT_HOUR_UTC` | UTC hour (0-23) for the daily report scheduler |
| `OUTBOX_MAX_ATTEMPTS` | Maximum delivery attempts per outbox item |
| `OUTBOX_BASE_DELAY_SECONDS` | Initial retry backoff delay |
| `OUTBOX_MAX_DELAY_SECONDS` | Maximum retry backoff delay |
| `OUTBOX_WORKER_INTERVAL_SECONDS` | Background outbox worker interval |
| `NEXT_PUBLIC_API_URL` | Browser-accessible FastAPI base URL |
| `NEXT_PUBLIC_APP_URL` | Deployed dashboard URL |
| `AUTH_SECRET` | Dashboard session/auth signing secret |
| `ENVIRONMENT` | `development`, `test`, or `production` |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins |

Do not add provider credentials or webhook URLs to commits, logs, screenshots, eval exports, or fine-tuning datasets.
