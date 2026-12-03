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
│   ├── api/         (public chat, protected conversations, and review endpoints)
│   │   ├── auth.py  (Phase 7A login, logout, and current-user routes)
│   │   ├── chat.py  (public synchronous and SSE chat routes)
│   │   ├── conversations.py (protected conversation list/detail/trace routes)
│   │   └── reviews.py (protected approve/edit/reject actions)
│   ├── auth.py      (JWT, role dependencies, and operator seeding)
│   ├── channels/    (Gmail IMAP polling and queued SMTP replies)
│   │   └── email_delivery.py
│   ├── workers/     (outbox delivery worker)
│   ├── outbox.py    (durable email, Slack, and LLM retry queue)
│   ├── reports/     (daily management report builder and scheduler)
│   ├── agents/      (memory, router, support, orders, escalation, orchestration)
│   ├── db/          (SQLAlchemy engine and models)
│   │   └── migrations/ (backward-compatible schema updates)
│   │       ├── phase6_outbox_delivery.py
│   │       └── phase7c_email_review_context.py
│   ├── llm/         (provider client wrapper)
│   ├── rag/         (document ingestion and indexes)
│   ├── tests/       (phase-focused backend tests, including Phase 7C review tests)
│   ├── main.py
│   ├── config.py
│   └── seed.py
├── scripts/         (ingestion utilities and test-order listing)
├── frontend/        (Next.js + Tailwind public chat and protected dashboard)
│   ├── app/         (chat, login, conversations, analytics routes)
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
Overall: Phase 5 implementation assets are complete; user-run GPU training remains. Phase 6A web chat/email, Phase 6B Slack alerts/outbox retries, Phase 6C daily management reports, and Phase 7A authentication, Phase 7B conversations/live chat, and Phase 7C traces/reply review are implemented and validated. Phase 7 analytics remains.

- [x] Phase 0: Setup + Docs (repo, docs, Copilot, GitHub push)
- [x] Phase 1: Database + Backend skeleton
- [x] Phase 2: Documents + Ingestion (parts 1 and 2 complete)
- [x] Phase 3: Hybrid search + Rerank + Citations
- [x] Phase 4: Multi-agent system
- [ ] Phase 5: Fine-tuning (implementation complete; GPU run pending)
- [x] Phase 6: Channels + Automation (6A/6B/6C implemented)
- [ ] Phase 7: Dashboard (7A, 7B, and 7C done; analytics remains)
- [ ] Phase 8: Self-improving loop
- [ ] Phase 9: Evals + Monitoring
- [ ] Phase 10: Docker + Deploy + Submission

Current phase: Phase 7C (agent traces and reply review) — complete
Currently working on: Phase 7C adds admin/agent-only paginated traces per assistant reply and idempotent approve/edit/reject actions. The dashboard now displays router/specialist details, safe tool summaries, citations, latency/cost/tokens, and review controls with reviewer attribution and original/final text for edits. Email approvals queue through the outbox; web approvals are marked sent; rejected replies are not sent. The existing feedback table is reused, and a backward-compatible migration stores email review context only while pending.
Last file touched: `docs/context.md`
Next step: Stop at Phase 7C; continue the remaining Phase 7 analytics work only when requested.
Blockers / bugs: No Phase 7C blockers. Production must provide a 32-byte `JWT_SECRET`, operator account env vars, and the deployed frontend origin. Cross-site deployments require secure cookies with `AUTH_COOKIE_SAMESITE=none`. Phase 5 GPU training and Hugging Face push remain user-run; no large model was run locally. SSE streams the validated/persisted response progressively, not raw provider tokens before citation validation.

## 5. Update rule (MANDATORY)
At the end of every task or session, update:
1. Section 4 of this file (tick finished phases, current phase, current file, next step)
2. docs/memory.md (detailed log: completed, in progress, bugs, decisions)
3. Section 3 if the folder structure changed
Then run git commit.