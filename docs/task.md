# Cadral AI Test Task: Autonomous AI Operations Agent
Scenario: A UK e-commerce company wants one AI system that runs its customer
operations on its own: answers customers, takes real actions, learns from
corrections, and reports to management.
Time: 5 days. Submit: GitHub repo + live demo + 3-4 min demo video.

## 1. Multi-agent system
- Router agent reads each incoming message and sends it to the right specialist
- Support agent: answers from company docs (RAG)
- Orders agent: uses tools to check order status, issue refunds and update records
  in a database (real function calls, not fake text)
- Escalation agent: detects angry or high-risk customers and hands them to a human
  with a summary
- Agents must share memory of the conversation and the customer's history

## 2. Advanced RAG
- At least 20 documents (PDF, web pages, CSV of products)
- Hybrid search (keyword + vector) with reranking
- Citations in every answer
- Must say "I don't know" instead of making things up

## 3. Model fine-tuning
- Fine-tune a small open-source model (1B to 3B) for classification or reply-tone
- Compare with base model on a test set: accuracy, latency, cost
- Explain when to use fine-tuned model vs RAG vs a large API model

## 4. Self-improving loop
- When a human edits or rejects a reply on the dashboard, save it as feedback
- Use that feedback to improve future answers (prompt updates, examples or a
  re-training dataset)

## 5. Automation
- Messages arrive from at least 2 channels (email + web chat or Telegram)
- Daily scheduled job: management report by email (volume, top issues, refunds
  issued, AI accuracy)
- Slack alerts for escalations and system errors
- Retries and error handling: nothing is lost if an API fails

## 6. Full-stack dashboard
- Login with roles (admin, agent)
- Live conversation view with streaming responses
- Agent trace: which agent handled it, which tools were called and why
- Approve / edit / reject replies
- Analytics: auto-resolution %, response time, cost per conversation, accuracy
  over time

## 7. Evals & monitoring
- Automated test set of at least 50 sample messages with expected outcomes
- One command runs the evals and outputs a score
- Track token cost and latency per request

## 8. Deployment
- Deployed live, Dockerised
- Secrets in environment variables, none in the code

## Rules
- Any stack and tools, free tiers only. AI coding tools allowed.
- Clean GitHub repo with README, architecture diagram and setup steps.

## Deliverables
1. GitHub repo 2. Live demo link 3. 3-4 min demo video (polished)
4. Short write-up: architecture, trade-offs, fine-tuning results, eval scores,
   what breaks at scale and how you'd fix it