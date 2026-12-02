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
│   ├── db/          (SQLAlchemy engine and models)
│   ├── main.py
│   ├── config.py
│   └── seed.py
├── frontend/        (Next.js dashboard)
├── finetune/        (dataset, Colab notebook, benchmark)
├── evals/           (50+ test cases, run_evals.py)
├── data/            (20+ documents, products.csv)
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## 4. Progress (UPDATE AFTER EVERY WORK SESSION)
Overall: Phase 2, part 1 complete; Phase 1 of 10 complete. About 20% done.

- [x] Phase 0: Setup + Docs (repo, docs, Copilot, GitHub push)
- [x] Phase 1: Database + Backend skeleton
- [ ] Phase 2: Documents + Ingestion (part 1: company knowledge documents complete)
- [ ] Phase 3: Hybrid search + Rerank + Citations
- [ ] Phase 4: Multi-agent system
- [ ] Phase 5: Fine-tuning
- [ ] Phase 6: Channels + Automation
- [ ] Phase 7: Dashboard
- [ ] Phase 8: Self-improving loop
- [ ] Phase 9: Evals + Monitoring
- [ ] Phase 10: Docker + Deploy + Submission

Current phase: Phase 2, part 1 (create the knowledge documents)
Currently working on: Requested source documents and FAQ complete
Last file touched: data/csv/faq.csv
Next step: Continue Phase 2 only when requested; ingestion is not started
Blockers / bugs: none

## 5. Update rule (MANDATORY)
At the end of every task or session, update:
1. Section 4 of this file (tick finished phases, current phase, current file, next step)
2. docs/memory.md (detailed log: completed, in progress, bugs, decisions)
3. Section 3 if the folder structure changed
Then run git commit.