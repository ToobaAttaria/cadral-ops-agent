# Project: Cadral Autonomous AI Operations Agent
At the START of every chat, read docs/context.md first. It tells you which file
to read for which information and what the current progress is.
At the END of every task, update docs/context.md (section 4) and docs/memory.md.

Always read docs/memory.md, docs/rules.md, docs/architecture.md and docs/agents.md
before making changes (if they exist).

## Rules
- Free tiers only. Backend: Python FastAPI. Frontend: Next.js + Tailwind.
- No secrets in code. Use environment variables and keep .env.example updated.
- Every AI answer must include citations or say "I don't know".
- Wrap every external API call in retry + error handling.
- Work ONLY on the current phase. Do not start the next phase.
- Keep code simple, readable and working.
- After finishing a task, update docs/memory.md (completed, current file, next, bugs).
- Do not create new git branches. Work and commit on the current branch (main).