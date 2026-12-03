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
│   ├── api/         (Phase 4 chat endpoint)
│   │   └── auth.py  (Phase 7A login, logout, and current-user routes)
│   ├── auth.py      (JWT, role dependencies, and operator seeding)
│   ├── channels/    (Gmail IMAP polling and queued SMTP replies)
│   │   └── email_delivery.py
│   ├── workers/     (outbox delivery worker)
│   ├── outbox.py    (durable email, Slack, and LLM retry queue)
│   ├── reports/     (daily management report builder and scheduler)
│   ├── agents/      (memory, router, support, orders, escalation, orchestration)
│   ├── db/          (SQLAlchemy engine and models)
│   │   └── migrations/ (backward-compatible schema updates)
│   │       └── phase6_outbox_delivery.py
│   ├── llm/         (provider client wrapper)
│   ├── rag/         (document ingestion and indexes)
│   ├── tests/       (phase-focused backend tests)
│   ├── main.py
│   ├── config.py
│   └── seed.py
├── scripts/         (ingestion utilities and test-order listing)
├── frontend/        (Next.js + Tailwind login and protected dashboard shell)
│   ├── app/         (login, conversations, analytics routes)
│   ├── components/  (role-aware dashboard navigation)
│   └── lib/         (credentialed API client)
├── finetune/        (dataset, Colab notebook, benchmark, comparison)
│   ├── data/        (generated JSONL classifier dataset)
│   ├── results/     (API and Colab benchmark JSON)
│   └── tests/       (fine-tuning script tests)
├── evals/           (50+ test cases, run_evals.py)
├── data/            (PDF sources/outputs, docs, web pages, CSVs)
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## 4. Progress (UPDATE AFTER EVERY WORK SESSION)
Overall: Phase 5 implementation assets are complete; user-run GPU training remains. Phase 6A web chat/email, Phase 6B Slack alerts/outbox retries, Phase 6C daily management reports, and Phase 7A authentication/dashboard shell are implemented and validated.

- [x] Phase 0: Setup + Docs (repo, docs, Copilot, GitHub push)
- [x] Phase 1: Database + Backend skeleton
- [x] Phase 2: Documents + Ingestion (parts 1 and 2 complete)
- [x] Phase 3: Hybrid search + Rerank + Citations
- [x] Phase 4: Multi-agent system
- [ ] Phase 5: Fine-tuning (implementation complete; GPU run pending)
- [x] Phase 6: Channels + Automation (6A/6B/6C implemented)
- [ ] Phase 7: Dashboard (7A authentication and shell implemented; data workspaces remain)
- [ ] Phase 8: Self-improving loop
- [ ] Phase 9: Evals + Monitoring
- [ ] Phase 10: Docker + Deploy + Submission

Current phase: Phase 7A (login and role-based dashboard shell; implementation complete)
Currently working on: Phase 7A authentication and dashboard shell are complete. Admin/agent accounts are seeded from environment values with bcrypt hashes. Login issues short-lived JWTs in HttpOnly cookies; API role dependencies distinguish admin from admin/agent, CORS uses configured origins, and `/chat` remains public. The Next.js/Tailwind dashboard has login, protected shell, role-aware links, and logout. Backend tests (74), fine-tuning tests (5), frontend lint/build, and npm audit all pass.
Last file touched: `docs/context.md`
Next step: Continue with the remaining dashboard workspace only when requested.
Blockers / bugs: Production must provide a 32-byte `JWT_SECRET`, operator account env vars, and the deployed frontend origin. Cross-site deployments require secure cookies with `AUTH_COOKIE_SAMESITE=none`. Phase 5 GPU training and Hugging Face push remain user-run; no large model was run locally.

## 5. Update rule (MANDATORY)
At the end of every task or session, update:
1. Section 4 of this file (tick finished phases, current phase, current file, next step)
2. docs/memory.md (detailed log: completed, in progress, bugs, decisions)
3. Section 3 if the folder structure changed
Then run git commit.