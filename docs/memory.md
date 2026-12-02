# Cadral Progress Tracker

Last updated: 2026-12-03

## Completed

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
- Started Phase 0 planning and repository documentation.
- Completed the initial architecture and implementation documentation.

## In Progress

- **Current phase:** Phase 0 - Setup + Docs
- **Current file:** `docs/memory.md`
- Complete the documentation plan before backend or frontend implementation begins.

## Next

1. Establish the project environment and `.env.example`.
2. Add repository setup files that do not conflict with current implementation scope.
3. Begin Phase 1: database migrations and FastAPI skeleton.
4. Implement authentication and role dependencies before dashboard integration.
5. Begin the ingestion path only after the database and API skeleton are working.

## Known Bugs

- No implementation bugs exist yet; no application code has been written.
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
