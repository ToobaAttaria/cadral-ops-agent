# PROJECT CONTEXT (READ THIS FIRST IN EVERY NEW CHAT)

## 1. What I am building
Cadral AI test task: "Autonomous AI Operations Agent" for a UK e-commerce company.
One AI system that answers customers, takes real actions (orders/refunds), escalates
angry customers to humans, learns from human corrections, and reports to management.

My goal: complete EVERY section of docs/task.md (not a reduced version), using free
tiers only, built with GitHub Copilot in VS Code on Windows.
Time budget: 3 days x 8 hours. Official deadline: 5 days.
Deliverables: GitHub repo, live demo, 3-4 min demo video, short write-up.

## 2. Which file to read for which information
| I need to know...                          | Read this file          |
|--------------------------------------------|-------------------------|
| What the assignment requires               | docs/task.md            |
| What we are building, users, features      | docs/prd.md             |
| System design, flow, tech stack, folders   | docs/architecture.md    |
| Coding rules, what to avoid, AI boundaries | docs/rules.md           |
| Build phases and checklists                | docs/phases.md          |
| Colors, fonts, UI components               | docs/design.md          |
| Tables, columns, relations, seed data      | docs/database.md        |
| API endpoints                              | docs/api.md             |
| Docker and deployment steps                | docs/deploy.md          |
| Agents, tools, RAG, feedback loop          | docs/agents.md          |
| Detailed progress log, bugs, decisions     | docs/memory.md          |
| Setup and run instructions                 | README.md               |

Quick rule: before any task, read context.md + memory.md + the file that matches the task.

## 3. Folder structure (update when it changes)
```
cadral-ops-agent/
├── .github/copilot-instructions.md
├── docs/            (project docs, including STATUS.md audit report)
├── backend/         (FastAPI skeleton, db models, seed)
│   ├── api/         (public chat and protected operator endpoints)
│   │   ├── auth.py  (Phase 7A login, logout, and current-user routes)
│   │   ├── chat.py  (public synchronous and SSE chat routes)
│   │   ├── conversations.py (protected conversation list/detail/trace routes)
│   │   ├── reviews.py (protected approve/edit/reject actions)
│   │   ├── feedback.py (learning statistics and reviewer eligibility updates)
│   │   └── analytics.py (admin-only analytics summary and timeseries)
│   ├── auth.py      (JWT, role dependencies, and operator seeding)
│   ├── channels/    (Gmail IMAP polling and queued SMTP replies)
│   │   └── email_delivery.py
│   ├── workers/     (outbox delivery worker)
│   ├── outbox.py    (durable email, Slack, and LLM retry queue)
│   ├── reports/     (daily report and reusable metric calculations)
│   │   ├── daily.py (daily management report builder and scheduler)
│   │   └── metrics.py (shared accuracy, latency, and token-cost calculations)
│   ├── agents/      (memory, router, support, orders, escalation, orchestration)
│   ├── feedback/    (privacy-safe examples, rule learning, dataset exports)
│   ├── db/          (SQLAlchemy engine and models)
│   │   └── migrations/ (backward-compatible schema updates)
│   │       ├── phase6_outbox_delivery.py
│   │       ├── phase7c_email_review_context.py
│   │       └── phase9_trace_cost_availability.py
│   ├── llm/         (provider client wrapper)
│   ├── rag/         (document ingestion and indexes)
│   ├── tests/       (phase-focused backend tests, including Phase 7D analytics tests)
│   ├── main.py
│   ├── config.py
│   ├── seed.py
│   └── Dockerfile    (Python 3.12 slim backend image)
├── scripts/         (ingestion utilities and test-order listing)
├── frontend/        (Next.js + Tailwind public chat and protected dashboard)
│   ├── app/         (chat, login, conversations, analytics charts)
│   ├── components/  (role-aware dashboard navigation)
│   ├── lib/         (credentialed API client)
│   ├── Dockerfile   (standalone Next.js production image)
│   └── .dockerignore
├── finetune/        (dataset, Colab notebook, benchmark, comparison)
│   ├── data/        (generated JSONL classifier dataset)
│   ├── results/     (API and Colab benchmark JSON)
│   └── tests/       (fine-tuning script tests)
├── evals/           (60 synthetic cases, offline/live runner, mocked tests, latest reports)
│   ├── tests/
│   └── results/
├── data/            (PDF sources/outputs, docs, web pages, CSVs)
│   └── feedback/    (approved prompt rules; generated outputs are Git-ignored)
├── Dockerfile       (Hugging Face Spaces backend image)
├── .dockerignore
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## 4. Progress (UPDATE AFTER EVERY WORK SESSION)
Overall: Phase 5 implementation assets are complete; user-run GPU training remains. Phase 6A web chat/email, Phase 6B Slack alerts/outbox retries, Phase 6C daily management reports, Phase 7A authentication, Phase 7B conversations/live chat, Phase 7C traces/reply review, Phase 7D analytics, Phase 8 self-improving feedback, and Phase 9 evals/monitoring are implemented and validated. Phase 10A Docker/deployment configuration and documentation are implemented; daemon-backed image and hosted deployment checks remain pending.

- [x] Phase 0: Setup + Docs (repo, docs, Copilot, GitHub push)
- [x] Phase 1: Database + Backend skeleton
- [x] Phase 2: Documents + Ingestion (parts 1 and 2 complete)
- [x] Phase 3: Hybrid search + Rerank + Citations
- [x] Phase 4: Multi-agent system
- [ ] Phase 5: Fine-tuning (implementation complete; GPU run pending)
- [x] Phase 6: Channels + Automation (6A/6B/6C implemented)
- [x] Phase 7: Dashboard (7A/7B/7C/7D implemented)
- [x] Phase 8: Self-improving loop
- [x] Phase 9: Evals + Monitoring
- [ ] Phase 10: Docker + Deploy + Submission
  - [x] Phase 10A: backend/frontend Dockerfiles, Compose services, environment examples, and deployment documentation

Current phase: Assessment Phase 1 audit is complete. Assessment Phase 2 fixes are implemented except fine-tuned routing integration and live-score verification of the follow-up fixes.
Currently working on: After the authorized 2026-12-05 run (73.3%, 16 failures), added broad deterministic safety signals, honored router-requested escalations at confidence >=0.75, calibrated `RAG_MIN_SCORE` default to -7.0 from offline top-chunk and unrelated-query probes, added a provider-independent over-limit refund refusal path, and logged deepest provider exception types without messages. Focused unit tests pass (59 tests, 24 subtests). No live eval was run after these fixes; eval cases, expected outcomes, and the 80% threshold remain unchanged. The assessment PDF is absent; `docs/task.md` remains the source of truth.
Last file touched: `backend/agents/escalation.py`, `backend/agents/orchestrator.py`, `backend/agents/orders.py`, `backend/llm/client.py`, `backend/config.py`, `.env.example`, focused unit tests, `docs/agents.md`, `docs/STATUS.md`, `docs/context.md`, and `docs/memory.md`.
Next step: Provide the fine-tuned adapter directory or private repository identifier after GPU training, set its runtime access secret privately, and confirm the inference target/resources. Configure actual provider token prices. The local `.env` was not inspected or edited; if it explicitly sets `RAG_MIN_SCORE=1.5`, change that one value to `-7.0` before the next run. Do not change expected outcomes or the 80% threshold; ask before another live eval or Docker Compose startup/rebuild. Do not print secrets, commit, or push.
Blockers / bugs: The previous full `.venv` Python suite passed 136 tests and 19 subtests; the focused post-fix unit suites pass 59 tests and 24 subtests. The last live run scored 73.3% versus 80% before these changes. The five RAG queries retrieved relevant chunks below the previous cutoff, while four unrelated probes scored below -8.7; the new -7.0 cutoff is unit-tested but not live-eval validated. Escalation detection and provider-independent refund refusal are unit-tested but not live-eval validated. Fine-tuned routing remains reserved in `backend/agents/router.py`. Groq retries, per-process throttling, and Gemini fallback are implemented; the throttle is not distributed, and fallback sends prompt/context/tool schemas to Gemini as disclosed in `docs/WRITEUP.md`. Provider prices remain unconfigured. Docker Compose, email, Slack, PostgreSQL, and hosting remain unverified. Pre-existing uncommitted changes remain preserved. The latest task ran only local retrieval diagnostics and unit tests; no live provider call, email, Slack, Docker, commit, or push was performed.

## 5. Update rule (MANDATORY)
At the end of every task or session, update:
1. Section 4 of this file (tick finished phases, current phase, current file, next step)
2. docs/memory.md (detailed log: completed, in progress, bugs, decisions)
3. Section 3 if the folder structure changed
Then run git commit.