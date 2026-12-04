# Docker and Deployment

## Local Docker Compose

Install Docker Desktop with the Compose plugin, then run these commands from
the repository root in PowerShell:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Set any provider, operator, Slack, or Gmail values needed for your demo in the
local `.env`; do not commit it. The example uses a SQLite database at
`/data/cadral.db`, persisted in the `cadral-data` named volume. Compose pins
`ROUTER_MODE=api` and points all backend processes at the image's RAG index.

Open:

- Frontend: `http://localhost:3000`
- Backend: `http://localhost:8000`
- Backend health: `http://localhost:8000/health`

Compose starts the backend API, standalone Next.js frontend, outbox worker,
daily report scheduler, and email poller. The API health check must pass before
the frontend and workers start. Initial image builds need internet access to
install CPU-only Python dependencies and build the RAG index from the included
`data/` sources. Embedding and reranker weights are downloaded on the first
support request rather than copied into the runtime image.

Stop the containers while preserving the database volume:

```powershell
docker compose down
```

Do not add `-v` unless you intend to delete the local database.

## Hosted services

### 1. Create a Supabase PostgreSQL database

Create a Supabase project and copy its PostgreSQL connection URI from the
project's database settings. Use a URI compatible with SQLAlchemy and psycopg2,
for example:

```text
postgresql://<user>:<password>@<host>:5432/postgres?sslmode=require
```

Store this URI as the backend's `DATABASE_URL` secret. The backend image
includes `psycopg2-binary`; it also supports SQLite for local Compose runs.
Database tables and backward-compatible migrations are initialized at API
startup. The application uses the PostgreSQL connection directly; Supabase
REST keys are not required.

### 2. Deploy the backend to Hugging Face Spaces

1. Create a Space using the **Docker** SDK and deploy this repository. Spaces
   expects a root-level `Dockerfile`, provided here for that purpose. Local
   Compose builds the same backend image from `backend/Dockerfile`.
2. The image listens on port `7860` by default and uses the platform's `PORT`
   value when provided. The image builds the BM25 and ChromaDB RAG index during
   its Docker build from `data/`; it does not depend on the ignored local
   `chroma_db` directory.
3. In the Space's Variables and secrets settings, set:

   **Variables**

   - `PORT=7860`
   - `ROUTER_MODE=api`
   - `LLM_PROVIDER=groq` (or `gemini` when using Gemini)
   - `DATABASE_URL` to the Supabase URI
   - `CHROMA_PATH=/app/chroma_db`
   - `CORS_ALLOWED_ORIGINS=https://<your-vercel-domain>`
   - `AUTH_COOKIE_SECURE=true`
   - `AUTH_COOKIE_SAMESITE=none`
   - `JWT_ACCESS_TOKEN_MINUTES=30`
   - `ENVIRONMENT=production`

   **Secrets**

   - `JWT_SECRET` (at least 32 random bytes)
   - `GROQ_API_KEY` for Groq, or `GEMINI_API_KEY` for Gemini
   - `ADMIN_EMAIL` and `ADMIN_PASSWORD`
   - `AGENT_EMAIL` and `AGENT_PASSWORD`
   - Optional `SLACK_WEBHOOK_URL`, `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`,
     and `REPORT_RECIPIENT` when using those integrations

   Keep all credentials in Space secrets, not repository files or Docker build
   arguments. Use the Space's public app URL for the Vercel API origin below.
4. After the Space starts, verify `https://<space-domain>/health` reports
   `"db": "connected"`. A disconnected database returns HTTP 503; verify the
   Supabase URI and network configuration in the Space's secret settings
   without sharing the URI.

### 3. Deploy the frontend to Vercel

1. Import the repository in Vercel and set the project Root Directory to
   `frontend`.
2. Add these **public** environment variables in the Vercel project:

   - `NEXT_PUBLIC_API_URL=https://<space-domain>`
   - `NEXT_PUBLIC_APP_URL=https://<your-vercel-domain>`

   The Next.js build inlines `NEXT_PUBLIC_API_URL`; set it before building or
   redeploy after changing it. Do not add backend credentials to Vercel.
3. In the Hugging Face Space, set `CORS_ALLOWED_ORIGINS` to the exact Vercel
   origin, for example `https://<project>.vercel.app` (no trailing slash).
   Include additional trusted origins as a comma-separated list if needed.
4. Because the frontend and API are on different sites, set
   `AUTH_COOKIE_SECURE=true` and `AUTH_COOKIE_SAMESITE=none` on the backend.
   These settings require HTTPS.

## Background workers in production

Local Compose runs the outbox worker, report scheduler, and email poller as
separate processes using the same image, environment, database, and RAG index.
A Hugging Face Space runs only the API command. If production requires those
background jobs, deploy the same backend image as separate long-running worker
processes or scheduled jobs on a host that supports them; provide the same
`DATABASE_URL` and required integration variables. Do not run duplicate email
pollers against the same inbox.
