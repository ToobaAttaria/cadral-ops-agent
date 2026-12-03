# Cadral Build Plan

## Schedule Constraints

- Total budget: 3 days x 8 hours = 24 hours.
- The 5-day project specification is the product requirement; the implementation sprint is compressed into 24 effective build hours.
- Work one phase at a time unless the phase is explicitly marked parallel.
- Fine-tuning may train on Google Colab while database, backend, RAG, dashboard, or documentation work continues.
- Any work that exceeds an estimate should be reduced before scope is expanded.

## Phase Summary

| Phase | Estimated hours | Parallel opportunity |
|---|---:|---|
| 0. Setup + Docs | 2.0 | No |
| 1. Database + Backend Skeleton | 2.5 | No |
| 2. Documents + Ingestion | 2.0 | Partial: prepare data while backend work is stable |
| 3. Hybrid Search + Rerank + Citations | 2.5 | No |
| 4. Multi-Agent System | 3.0 | Partial: trace and tool tests in parallel |
| 5. Fine-Tuning | 3.0 | Yes: Colab training while implementation continues |
| 6. Channels + Automation | 2.5 | Partial: channel adapters and scheduler may be split |
| 7. Dashboard | 3.0 | Partial: UI and API contracts in parallel |
| 8. Self-Improving Loop | 1.5 | Partial: feedback UI can be integrated with Phase 7 |
| 9. Evals + Monitoring | 2.5 | No |
| 10. Docker + Deploy + Submission | 2.5 | No |
| **Total** | **27.0** | |

The initial table totals 27 hours, above the 24-hour budget. The executable sprint must use the following capped work allocation:

| Day | Working budget | Planned phases |
|---|---:|---|
| Day 1 | 8 hours | Phase 0 (2h), Phase 1 (2.5h), Phase 2 (2h), start Phase 3 (1.5h) |
| Day 2 | 8 hours | Finish Phase 3 (1h), Phase 4 (3h), Phase 5 prep/training (3h parallel), start/complete Phase 6 (1h) |
| Day 3 | 8 hours | Finish Phase 6 (1.5h), Phase 7 (3h), Phase 8 (1.5h), Phase 9 (1h), Phase 10 (1h) |

This is an 24-hour envelope. Phase 5 training is charged once and runs in Colab concurrently. Some Phase 9 and 10 work may need to finish after the 24-hour implementation budget, but must be prioritised below demo-critical features.

---

## Phase 0: Setup + Docs

**Estimate: 2 hours**

### Tasks

- Confirm repository structure and active source-of-truth documents.
- Create environment files and secret placeholders.
- Confirm Python, Node.js, Docker, and test tool availability.
- Review the PRD, architecture, coding rules, and database plan.
- Create `README.md` setup structure and add phase tracking.
- Decide the demo provider, channel, database, and reranker defaults.
- Create an initial Git branch and `.gitignore`.

### Parallel work

- None. Documentation decisions are prerequisites for implementation.

### Done when

- [ ] `task.md`, `prd.md`, `architecture.md`, and `rules.md` agree on scope.
- [ ] Repository structure matches the architecture.
- [ ] `.env.example` lists every required variable without real values.
- [ ] `.gitignore` excludes local databases, secrets, caches, and model exports.
- [ ] Python and Next.js project roots are prepared.
- [ ] Memory tracker identifies the active phase and next phase.
- [ ] README skeleton contains setup and deployment placeholders.

---

## Phase 1: Database + Backend Skeleton

**Estimate: 2.5 hours**

### Tasks

- Create FastAPI application entry point and configuration module.
- Add Pydantic request/response schemas.
- Implement SQLite migration/connection for local development.
- Implement users, customer, order, conversation, message, trace, feedback, and metrics models.
- Add authentication and role dependencies for agent/admin roles.
- Add health, readiness, and core API route stubs.
- Add API and authentication tests.

### Parallel work

- Seed data planning can begin after Phase 1 schema names are fixed.

### Done when

- [ ] FastAPI starts locally and `/health` returns success.
- [ ] Database migrations create all Phase 1 tables.
- [ ] Agent and admin roles are enforced on protected endpoints.
- [ ] Conversations and messages can be created and retrieved.
- [ ] Canonical message persistence occurs before provider calls.
- [ ] At least one API test covers auth and one covers conversation creation.

---

## Phase 2: Documents + Ingestion

**Estimate: 2 hours**

### Tasks

- Collect at least 20 source documents: PDFs, web pages, and product CSV data.
- Add a deterministic ingestion script.
- Extract text and preserve document title, origin, format, page/section, and source ID.
- Chunk documents with overlap and stable chunk IDs.
- Generate and persist embeddings.
- Index a BM25 corpus.
- Add data quality checks for blank, duplicate, stale, or oversized chunks.

### Parallel work

- Fine-tuning dataset preparation may begin while ingestion scripts are stable.

### Done when

- [ ] At least 20 sources are represented in the source registry.
- [ ] PDFs, web pages, and product CSV are ingestible.
- [ ] Chunk IDs are stable across repeat runs.
- [ ] ChromaDB and BM25 indexes can be rebuilt by one command.
- [ ] Retrieval metadata includes source title and location.
- [ ] An ingestion smoke test passes.

---

## Phase 3: Hybrid Search + Rerank + Citations

**Estimate: 2.5 hours**

### Tasks

- Implement ChromaDB vector search.
- Implement BM25 keyword search.
- Add result merging, deduplication, and source limits.
- Add a free cross-encoder reranker.
- Add a final context selector and token/character budget.
- Implement citation formatting with document title and page/URL/section.
- Implement the "I don't know" response path.
- Add grounding and citation unit tests.

### Parallel work

- Search benchmark fixtures can be prepared while reranker tuning is underway.

### Done when

- [ ] One retrieval call executes BM25 and vector search.
- [ ] Retrieved candidates are merged and reranked deterministically.
- [ ] Each answer includes source title and location.
- [ ] Unsupported queries return "I don't know".
- [ ] Conflicting sources do not produce a confident answer.
- [ ] Retrieval latency is recorded.
- [ ] Retriever tests pass for known, unknown, and conflicting queries.

---

## Phase 4: Multi-Agent System

**Estimate: 3 hours**

### Tasks

- Implement router agent and route classification.
- Implement support specialist using RAG.
- Implement orders specialist and tool contracts.
- Implement escalation detection and human handoff.
- Implement conversation/customer memory lookup.
- Persist `agent_traces` and tool call records.
- Integrate Groq/Gemini with bounded provider fallback.
- Add tests for route selection, tool safety, memory, and escalation.

### Parallel work

- Dashboard trace components can consume an agreed trace schema while specialist code is being implemented.

### Done when

- [ ] Support, orders, and escalation routes work.
- [ ] Customer and conversation memory are loaded for specialist calls.
- [ ] Router output is persisted with route, confidence, and reason.
- [ ] Order lookup uses a real database tool.
- [ ] Refund and update calls are idempotent and policy guarded.
- [ ] Escalations create durable records and Slack alert jobs.
- [ ] Agent trace includes tools, timing, and provider status.
- [ ] Multi-agent tests pass.

---

## Phase 5: Fine-Tuning

**Estimate: 3 hours**

### Tasks

- Prepare a labelled route or tone classification dataset.
- Split train, validation, and held-out test sets.
- Redact and deduplicate examples.
- Train a 1B-3B open-source model in Google Colab.
- Export only permitted model artifacts or adapter information.
- Evaluate base versus fine-tuned model on accuracy, latency, and estimated cost.
- Document when RAG, fine-tuned classification, and large API generation are used.

### Parallel work

- This phase runs in Google Colab in parallel with database refinement, ingestion, or dashboard contract work.

### Done when

- [ ] Dataset is versioned and free of customer-sensitive data.
- [ ] A 1B-3B model or adapter has been trained or a real blocker is documented.
- [ ] Base and fine-tuned models use the same held-out test set.
- [ ] Accuracy, latency, and cost are recorded.
- [ ] Fine-tuned output is used only for the bounded task.
- [ ] Results are written to `finetune/results/`.
- [ ] A fallback to rules or the large provider remains functional.

---

## Phase 6: Channels + Automation

**Estimate: 2.5 hours**

### Tasks

- Poll unread Gmail messages over IMAP, process them with the chat pipeline, and reply over SMTP.
- Support one-shot polling and a background polling loop with Message-ID idempotency.
- Accept web chat messages through `POST /chat`.
- Normalise channel payloads to internal conversation messages.
- Add Slack escalation and error alerts.
- Implement daily report generation and email delivery.
- Implement persisted outbox, retry worker, and dead-letter status.

Phase 6A (email and web chat) and Phase 6B (Slack alerts and durable outbox
retries) are implemented. Daily management reports remain for later Phase 6
work.

### Parallel work

- Slack alerts and scheduled reports may proceed independently.

### Done when

- [x] At least two message channels work: web chat and email.
- [x] Duplicate email Message-IDs do not create duplicate messages.
- [ ] Daily report contains volume, top issues, refunds, accuracy, and cost.
- [x] Slack escalation alerts are queued and sent for tested escalation cases.
- [x] Email, Slack, and failed LLM work is persisted and retried.
- [x] Retry tests cover transient success and permanent failure.

---

## Phase 7: Dashboard

**Estimate: 3 hours**

### Tasks

- Implement Next.js login and role-based route guards.
- Build conversation list and live conversation view.
- Stream or refresh assistant responses.
- Build agent trace, retrieval, and tool-call panels.
- Build approve/edit/reject controls.
- Build analytics cards and accuracy/resolution charts.
- Add admin-only configuration/user views.
- Integrate loading, empty, error, and escalated states.

### Parallel work

- Frontend layout and API client contracts may proceed in parallel with backend dashboard endpoints.

### Done when

- [ ] Agent and admin login work.
- [ ] Agents can view/edit/reject or approve permitted replies.
- [ ] Admin-only areas are inaccessible to agents.
- [ ] Live conversation view displays message and response state.
- [ ] Trace panel shows router, specialist, tools, citations, cost, and latency.
- [ ] Analytics cards show the required KPIs.
- [ ] Light/dark modes meet the design system.
- [ ] Dashboard builds and has a local smoke test.

---

## Phase 8: Self-Improving Loop

**Estimate: 1.5 hours**

### Tasks

- Persist approve/edit/reject feedback and reviewer reason.
- Preserve original and final response text.
- Exclude sensitive or unverifiable records from improvement data.
- Generate a versioned prompt-example or training-data candidate.
- Compare candidate data against the held-out evaluation set.
- Record activation/rollback status.

### Parallel work

- Feedback API and dashboard controls overlap with Phase 7.

### Done when

- [ ] Every edit/reject action creates a feedback record.
- [ ] Original, final, reviewer, and trace identifiers are retained.
- [ ] Candidate examples are redacted and versioned.
- [ ] Prompt/data changes require eval review.
- [ ] Rollback to the prior prompt remains possible.

---

## Phase 9: Evals + Monitoring

**Estimate: 2.5 hours; reduce to 1.5 hours in the compressed sprint**

### Tasks

- Create at least 50 eval messages across routing, RAG, tools, escalation, and unknown answers.
- Add one-command eval runner.
- Record route, citation, unknown-answer, tool-safety, and escalation scores.
- Track token usage, provider cost, and component latency.
- Add request/error logs and operational status.
- Add the demo smoke test and report output.

### Parallel work

- Eval fixture preparation can begin during Phases 2-4.

### Done when

- [x] Eval suite contains at least 50 synthetic test messages.
- [x] One command runs and prints/saves a score.
- [x] Routing, citation, tool-safety, and refusal outcomes are measured.
- [x] Model cost and latency are captured for requests.
- [x] Recent provider failures are visible through existing safe logs and outbox state.
- [x] Offline eval smoke test passes and saves report output.

---

## Phase 10: Docker + Deploy + Submission

**Estimate: 2.5 hours; reduce to 1 hour in the compressed sprint**

### Tasks

- Add backend and frontend Docker images.
- Add Docker Compose for local dependencies.
- Configure Render and Vercel deployment steps.
- Add production environment variable documentation.
- Deploy the live backend and dashboard.
- Verify health, web chat, email handling, dashboard, analytics, and evals.
- Create the README, architecture handoff, 3-4 minute demo, and short write-up.

### Parallel work

- README and demo script can be prepared while deployment is provisioning.

### Done when

- [ ] Docker build succeeds and local Compose run starts the demo.
- [ ] Backend is live on a free-tier host.
- [ ] Dashboard is live on Vercel or an equivalent free tier.
- [ ] No secrets exist in source or Docker configuration.
- [ ] One end-to-end customer request works on the live deployment.
- [ ] README documents setup, Docker, deploy, eval, and demo steps.
- [ ] Live demo link and 3-4 minute video are available.
- [ ] Short write-up covers architecture, trade-offs, fine-tuning, evals, and scale limits.

---

## Dependency Order

```text
Phase 0
  -> Phase 1
  -> Phase 2
  -> Phase 3
  -> Phase 4
  -> Phase 6
  -> Phase 7
  -> Phase 8
  -> Phase 9
  -> Phase 10

Phase 5 (fine-tuning) is independent after the route/tone dataset exists.
It can run on Google Colab while Phase 2, 3, 4, 6, or 7 is being implemented.
```

## Risk-Adjusted Priority

1. Working order lookup and refund safety.
2. Grounded RAG, citations, and unknown-answer behaviour.
3. Router, escalation, and trace.
4. Dashboard approval/edit/reject and analytics.
5. Two channels, scheduled report, Slack, retries.
6. Fine-tuning comparison and final documentation.

If time runs out, keep a working local/hosted demo and defer visual polish rather than correctness, source grounding, or tool safety.
