# Cadral AI Operations Agent - Product Requirements Document

## 1. Product Overview

Cadral is an autonomous AI operations system for a UK e-commerce company. It receives customer messages from multiple channels, routes each request to the correct specialist agent, answers from approved company knowledge, performs limited order operations, detects escalation cases, and records operational data for management.

The system is designed for a 5-day demonstration and must remain deployable on free tiers. It combines retrieval-augmented generation (RAG), structured tools, human review, evaluation, and scheduled reporting rather than relying on an unrestricted language model to invent answers or perform actions.

The primary demo outcome is one end-to-end system: a customer message reaches Cadral, is classified and handled, is recorded with trace and cost data, may be approved or corrected by an operator, and contributes to measurable improvements and daily management reporting.

## 2. Problem Statement

The company currently has repetitive customer operations spread across support inboxes, order systems, internal documents, and dashboards. Agents need to:

- answer policy and product questions consistently;
- look up real order status;
- issue only authorised refunds;
- update records through verified function calls;
- identify angry or high-risk cases for human attention;
- remember conversation and customer context;
- prove which source, agent, tool, and model produced an outcome;
- quantify AI accuracy, latency, cost, and resolution rate.

Without one controlled system, responses may be slow or inconsistent, and unverified AI output can create incorrect order, refund, or policy statements.

## 3. Target Users

### Customers

- Ask about products, delivery, returns, account issues, or order status.
- Use web chat, Telegram, or an email/web support channel.
- Receive cited responses and clear escalation when a request cannot be answered safely.
- Do not access internal dashboards or confidential data.

### Support Agents

- Review live and escalated conversations.
- Approve, edit, or reject suggested replies.
- Inspect the agent trace, retrieved evidence, tool calls, customer history, and AI confidence.
- Provide the correction or feedback that drives improvement.

### Admin and Management

- Administrators manage users and roles and configure operational limits.
- Management views volume, resolution, response time, cost, accuracy, escalations, refunds, and trends.
- Management receives the daily scheduled report and Slack alerts.
- Access is governed by role-based permissions: agent and admin roles are the minimum required.

## 4. Feature List Mapped to the 8 Task Sections

### 4.1 Section 1: Multi-Agent System

- A router agent classifies the request and selects a specialist.
- A support specialist answers policy and product questions using approved RAG sources.
- An orders specialist uses real database/tool functions for order lookup, authorised refund requests, and permitted record updates.
- An escalation specialist detects anger, vulnerability, fraud indicators, account risk, or requests outside safe boundaries.
- Specialist responses include a structured result, trace, citations, tool calls, and confidence status.
- Shared conversation memory retains recent turns; durable customer memory retains relevant history and prior cases.
- Every handoff records the sending agent, receiving agent, reason, and final outcome.

### 4.2 Section 2: Advanced RAG

- Ingest at least 20 source documents, including PDFs, web pages, and a CSV product catalogue.
- Extract text and metadata, assign stable document and chunk identifiers, and maintain source freshness.
- Use BM25 keyword search and ChromaDB vector search.
- Merge and deduplicate hybrid results, rerank them, and pass only relevant chunks to generation.
- Display document title, source, section or page, and relevant excerpt as citations.
- Every knowledge-grounded answer includes at least one citation.
- When evidence is insufficient or conflicting, respond exactly with "I don't know" and offer human escalation where appropriate.

### 4.3 Section 3: Model Fine-Tuning

- Fine-tune a 1B to 3B parameter open-source model for route classification or reply-tone classification.
- Use a versioned, reproducible training dataset and document held-out test data.
- Compare the fine-tuned model against the base model on accuracy, latency, and estimated cost.
- Use the fine-tuned model only for a low-cost, constrained classification or tone task.
- Use RAG for factual/company-specific questions.
- Use the large API model for complex generation, synthesis, or multi-step tool orchestration when required.
- The dashboard or report may expose model choice per request and an explanation of the selected model tier.

### 4.4 Section 4: Self-Improving Loop

- Dashboard actions capture human approval, edits, rejection, and optional reason.
- Feedback stores original response, final response, source citations, agent trace, model, and rating.
- Approved or corrected replies are added to a versioned candidate example set.
- Prompt examples and few-shot retrieval are updated or retraining data is regenerated.
- Improvements are tested against held-out examples before activation.
- Unsafe or unverifiable feedback is excluded and sensitive customer fields are redacted.

### 4.5 Section 5: Automation

- Ingest messages from at least two channels: Telegram plus web chat or email.
- Normalise channel payloads into one internal conversation format.
- Send an acknowledgement and stream or deliver the completed reply.
- Run a daily scheduled management report covering conversation volume, top issues, refunds issued, AI accuracy, escalation volume, and costs.
- Send daily reports by email.
- Send Slack webhook alerts for escalation cases and system errors.
- Persist failed jobs, outbound notifications, and external operations before retrying.
- Retry transient API and database failures with bounded exponential backoff and replay identifiers.
- Never silently drop a customer message or system event after an external API failure.

### 4.6 Section 6: Full-Stack Dashboard

- Provide secure login and role-based access for admin and agent users.
- Show a live conversation list and streaming response view.
- Display agent trace, router decision, tool calls, retrieval results, model, latency, and cost.
- Allow agent/admin users to approve, edit, or reject a reply.
- Prevent unauthorised refund or record-update actions through backend enforcement.
- Provide analytics for auto-resolution rate, median and p95 response time, cost per conversation, accuracy over time, top issues, escalations, and refunds.
- Keep dashboard and API state consistent with the conversation and feedback stores.

### 4.7 Section 7: Evals and Monitoring

- Maintain an automated test set of at least 50 messages with expected route, answer, citation, tool, or escalation outcomes.
- Provide one command that runs the suite and prints or saves a pass score.
- Score factual grounding/citation checks, routing, tool safety, refusal behaviour, and replayed conversation quality.
- Track token usage and estimated cost for every model request.
- Track end-to-end latency and component latency for routing, retrieval, reranking, generation, and tools.
- Record success, failure, and retry status for external providers and actions.
- Provide an operational status view for recent errors and provider health.

### 4.8 Section 8: Deployment

- Dockerise backend and supporting local services.
- Deploy the live backend and dashboard to free-tier hosting such as Render and Vercel.
- Store secrets only in environment variables.
- Use Supabase or SQLite as the primary data store depending on deployment needs.
- Support health checks and readiness checks.
- Include setup, environment, Docker, deployment, migration, eval, and demo instructions.
- Keep third-party network credentials out of source control and logs.

## 5. Success Metrics

The following are demonstration targets. Baseline values should be captured before changes and report only reproducible results.

| Metric | Target |
|---|---:|
| Automated eval pass rate | >= 90% of at least 50 test messages |
| Factual grounding/citation pass rate | >= 95% |
| Unknown-answer refusal pass rate | >= 95% |
| Router classification accuracy | >= 95% |
| Safe tool-action accuracy | 100% |
| End-to-end median response time | <= 5 seconds for cacheable support cases |
| API/model provider failure rate | < 2% after bounded retries |
| Escalation recall for explicitly risky messages | >= 95% |
| Human correction capture | 100% of rejected/edited dashboard replies |
| Auto-resolution rate | Reported, with no target that rewards unsafe automation |
| Cost tracking coverage | 100% of model requests |
| Daily report delivery | 100% on schedule or visibly flagged/retried |
| Test route/tool outcome accuracy | >= 95% |

Additional operational goals:

- Zero successful refund or record-update tool calls outside role and policy limits.
- Zero fabricated order identifiers or fabricated order statuses.
- Zero lost incoming messages or feedback records during provider outages.
- A live 3-4 minute demo can show at least two channels, two specialist routes, a real tool action or approved mock, escalation, dashboard edits, and analytics.

## 6. Out of Scope

- Replacing regulated legal, medical, or financial advice.
- Guaranteed 24/7 enterprise availability or formal disaster-recovery guarantees.
- Fully unattended refunds for high-value or fraud-sensitive cases.
- Inventing order data or claiming an action occurred if no tool result exists.
- Bulk migration of a company's complete knowledge base.
- Training or serving an on-device 1B-3B model unless benchmarked within free-tier or local constraints.
- General-purpose voice, SMS, or custom mobile applications.
- Unlimited data retention or advanced enterprise SSO.
- Autonomous access to arbitrary customer or internal systems outside the explicitly approved tools.
- Automatic retraining that bypasses evaluation and human review.
- Enterprise-scale load balancing, sharding, multi-region replication, or custom infrastructure.
