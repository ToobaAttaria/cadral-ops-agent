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
| Agents, tools, RAG, feedback loop          | docs/agents.md          |
| Detailed progress log, bugs, decisions     | docs/memory.md          |
| Setup and run instructions                 | README.md               |

Quick rule: before any task, read context.md + memory.md + the file that matches the task.

## 3. Folder structure (update when it changes)
```
cadral-ops-agent/
├── .github/copilot-instructions.md
├── docs/            (all md files above)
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
│   └── seed.py
├── scripts/         (ingestion utilities and test-order listing)
├── frontend/        (Next.js + Tailwind public chat and protected dashboard)
│   ├── app/         (chat, login, conversations, analytics charts)
│   ├── components/  (role-aware dashboard navigation)
│   └── lib/         (credentialed API client)
├── finetune/        (dataset, Colab notebook, benchmark, comparison)
│   ├── data/        (generated JSONL classifier dataset)
│   ├── results/     (API and Colab benchmark JSON)
│   └── tests/       (fine-tuning script tests)
├── evals/           (60 synthetic cases, offline/live runner, mocked tests, latest reports)
│   ├── tests/
│   └── results/
├── data/            (PDF sources/outputs, docs, web pages, CSVs)
│   └── feedback/    (approved prompt rules; generated outputs are Git-ignored)
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## 4. Progress (UPDATE AFTER EVERY WORK SESSION)
Overall: Phase 5 implementation assets are complete; user-run GPU training remains. Phase 6A web chat/email, Phase 6B Slack alerts/outbox retries, Phase 6C daily management reports, Phase 7A authentication, Phase 7B conversations/live chat, Phase 7C traces/reply review, Phase 7D analytics, Phase 8 self-improving feedback, and Phase 9 evals/monitoring are implemented and validated.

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

Current phase: Phase 9 (evals and monitoring)
Currently working on: Live evaluation uses the production AgentOrchestrator with its router, RAG-backed support agent, orders tools, and escalation agent, backed by a temporary seeded SQLite database and the configured local RAG index. Application settings are captured before switching to the temporary database working directory. Router and specialist exception fallbacks preserve a safe `fallback_reason` in the orchestration trace and eval case report. The runner creates a conversation on the first turn and reuses the generated ID for later cases sharing that conversation ID. Router responses allow 1024 output tokens, extract JSON from surrounding text, and retry once on invalid structured output. `--offline`, `--resume`, `--live-delay-seconds`, and `--limit N` are available. Backend (108), fine-tuning (5), and eval (9) suites pass from empty temporary working directories; offline eval previously passed 60/60.
Last file touched: `docs/context.md`
Next step: Keep scope in Phase 9. Run `--live --limit 5` with the configured provider and inspect per-case `fallback_reason` if any fallback remains; do not run the full live suite until that smoke test is reviewed. Do not inspect `.env`.
Blockers / bugs: The current live provider path was not called during this fix; user reports a direct Groq call succeeds, but pipeline-side live behavior remains to be verified with the new safe fallback diagnostics. Production must provide a 32-byte `JWT_SECRET`, operator account env vars, and the deployed frontend origin. Cross-site deployments require secure cookies with `AUTH_COOKIE_SAMESITE=none`. Phase 5 GPU training and Hugging Face push remain user-run; no large model was run locally. SSE streams the validated/persisted response progressively, not raw provider tokens before citation validation.

## 5. Update rule (MANDATORY)
At the end of every task or session, update:
1. Section 4 of this file (tick finished phases, current phase, current file, next step)
2. docs/memory.md (detailed log: completed, in progress, bugs, decisions)
3. Section 3 if the folder structure changed
Then run git commit.