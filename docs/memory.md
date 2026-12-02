# Cadral Progress Tracker

Last updated: 2026-12-03

## Completed

- Implemented Phase 2, part 2 ingestion tooling: Markdown-to-PDF conversion, retrying web-page fetch/cleanup, and product-table CSV export.
- Added the initial RAG ingestion package: PDF, Markdown, HTML, and CSV row loaders; model-tokenizer chunking (500 tokens, 80 overlap); stable chunk IDs and metadata; CPU BGE embeddings; persistent ChromaDB rebuilds; and a JSON BM25 corpus.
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

- **Current phase:** Phase 3 (Hybrid search + Rerank + Citations) - complete
- **Current file:** `backend/rag/ask.py`
- No work remains in this requested phase.

## Next

1. Wait for the next request. Do not implement agents or begin Phase 4.

## Known Bugs

- Two existing URLs in `data/web_urls.txt` returned HTTP 404; three pages were saved successfully and the failed URLs were reported.
- The optional `google-generativeai` package emits a deprecation warning on import; its function-schema conversion was tested, but no live Gemini API call was made.
- Live Groq requests succeeded for this task; Gemini still requires configured credentials and has not been live-tested. SDK retry behavior is covered by mocks.
- Default `python` currently resolves to Python 3.13, whose standard-library/pip environment was missing `tempfile` in this workspace. Validation used Python 3.12.
- SQLAlchemy creates `app.db` from the default SQLite URL.
- The selected provider quota and reranker model must be verified against the local/free-tier environment.
- Supabase versus SQLite deployment mode is not yet finalised for hosted demo use.
- The database seed plan is defined but seed scripts do not exist.
- Eval fixtures and fine-tuning datasets do not exist yet.
- Telegram and email credentials are not available until environment variables are supplied.

## Decisions Made

- Keep [task.md](./task.md) as the requirement source of truth.
- Use the following documented precedence: task, PRD, architecture, coding rules.
- Build backend in FastAPI and frontend in Next.js.
- Use Groq/Gemini as the free-tier large-model providers.
- Use ChromaDB plus BM25 and a reranker for hybrid RAG.
- Use SQLite locally and support Supabase for hosted persistence.
- Use Telegram and web chat/email adapters; the demo must provide at least two channels.
- Use Slack webhooks for escalation and error alerts.
- Use Vercel for the frontend and Render or Docker-compatible free hosting for the backend.
- Fine-tuning will target a 1B-3B open-source model for route or tone classification.
- Google Colab training can run in parallel with implementation work.
- Human edits, approvals, and rejections will be persisted as feedback.
- Refund and order actions require server-side validation and will not be fabricated.
- All external API calls require persistence and bounded retry handling.
- AI answers require citations or "I don't know".

## Env Vars Needed

No real values should be placed in source control.

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq model inference |
| `GEMINI_API_KEY` | Gemini model fallback/inference |
| `LLM_API_KEY` | Legacy/generic Groq key fallback |
| `LLM_PROVIDER` | Selected provider: `groq` or `gemini` |
| `LLM_MODEL` | Optional provider model override |
| `RAG_MIN_SCORE` | Minimum cross-encoder score for answering |
| `CHROMA_PATH` | Persistent ChromaDB and BM25 index directory |
| `EMBEDDING_MODEL` | Sentence-transformer embedding model |
| `SUPABASE_URL` | Hosted Supabase database/API URL |
| `SUPABASE_ANON_KEY` | Supabase client access |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only Supabase administration; never expose to frontend |
| `DATABASE_URL` | SQLite or PostgreSQL connection URL |
| `TELEGRAM_BOT_TOKEN` | Telegram webhook/bot delivery |
| `TELEGRAM_WEBHOOK_SECRET` | Telegram webhook verification |
| `SLACK_WEBHOOK_URL` | Escalation and error notifications |
| `EMAIL_API_KEY` | Email report/provider adapter |
| `EMAIL_FROM` | Sender address for management reports |
| `EMAIL_TO` | Management report recipient |
| `NEXT_PUBLIC_API_URL` | Browser-accessible FastAPI base URL |
| `NEXT_PUBLIC_APP_URL` | Deployed dashboard URL |
| `AUTH_SECRET` | Dashboard session/auth signing secret |
| `ENVIRONMENT` | `development`, `test`, or `production` |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins |
| `ORDER_REFUND_LIMIT_GBP` | Maximum automatic refund amount |
| `DAILY_REFUND_LIMIT_GBP` | Maximum aggregate demo refund amount |

Do not add provider credentials or webhook URLs to commits, logs, screenshots, eval exports, or fine-tuning datasets.
