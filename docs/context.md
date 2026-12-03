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
│   ├── agents/      (memory, router, support, orders, escalation, orchestration)
│   ├── db/          (SQLAlchemy engine and models)
│   │   └── migrations/ (backward-compatible schema updates)
│   ├── llm/         (provider client wrapper)
│   ├── rag/         (document ingestion and indexes)
│   ├── tests/       (phase-focused backend tests)
│   ├── main.py
│   ├── config.py
│   └── seed.py
├── scripts/         (ingestion utilities and test-order listing)
├── frontend/        (Next.js dashboard)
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
Overall: Phase 4 complete; Phase 5 fine-tuning implementation in progress. 5 of 10 phases complete, about 50% done.

- [x] Phase 0: Setup + Docs (repo, docs, Copilot, GitHub push)
- [x] Phase 1: Database + Backend skeleton
- [x] Phase 2: Documents + Ingestion (parts 1 and 2 complete)
- [x] Phase 3: Hybrid search + Rerank + Citations
- [x] Phase 4: Multi-agent system
- [ ] Phase 5: Fine-tuning
- [ ] Phase 6: Channels + Automation
- [ ] Phase 7: Dashboard
- [ ] Phase 8: Self-improving loop
- [ ] Phase 9: Evals + Monitoring
- [ ] Phase 10: Docker + Deploy + Submission

Current phase: Phase 5 (Fine-tuning)
Currently working on: Dataset generation, API benchmarking, and the comparison report are complete. Groq `openai/gpt-oss-20b` scored 87.86% on 140 test messages (1,511.7 ms average; free-tier cost estimate $0); two unparseable outputs count as incorrect. Colab and Kaggle training/evaluation notebooks are ready; GPU training and the Hugging Face push remain. Imported seven Apify pages with query/fragment-free citation URLs; the index remains at 28 documents and 138 chunks, with clean URLs verified in answer citations.
Last file touched: scripts/apify_to_docs.py
Next step: Run either training notebook, copy its `colab.json` into `finetune/results/`, rerun the comparison; do not start Phase 6.
Blockers / bugs: No large model has been downloaded or run locally. Training results are pending a user-run Colab or Kaggle GPU session; the API benchmark counted two unparseable outputs as invalid. The Apify import and live retrieval/citation checks used no `.env` values or provider secrets.

## 5. Update rule (MANDATORY)
At the end of every task or session, update:
1. Section 4 of this file (tick finished phases, current phase, current file, next step)
2. docs/memory.md (detailed log: completed, in progress, bugs, decisions)
3. Section 3 if the folder structure changed
Then run git commit.