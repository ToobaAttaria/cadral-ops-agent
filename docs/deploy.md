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
- Proxied backend health: `http://localhost:3000/health`
- Direct local backend health: `http://localhost:8000/health`

Compose starts the backend API, standalone Next.js frontend, outbox worker,
daily report scheduler, and email poller. The API health check must pass before
the frontend and workers start. Initial image builds need internet access to
install CPU-only Python dependencies and build the RAG index from the included
`data/` sources. The backend image build also downloads and caches the
embedding and reranker weights so the first support request does not need to
download them.

Browser calls stay on the frontend origin. Next.js rewrites `/api/...` and
`/health` to the backend service using `BACKEND_INTERNAL_URL`, which defaults
to the Compose service address `http://backend:7860`. Local `next dev` defaults
to `http://localhost:8000`. The chat-stream route uses a Next.js pass-through
handler rather than an external rewrite so SSE chunks are forwarded as they
arrive. FastAPI's `/docs`, `/redoc`, and `/openapi.json` HTTP endpoints are
disabled.

### Single-tunnel local demo

1. Start the Compose services and confirm the frontend works at
   `http://localhost:3000`.
2. Set `AUTH_COOKIE_SECURE=true` in the local `.env` for the HTTPS tunnel, then
   recreate the backend so the setting takes effect:

   ```powershell
   docker compose up -d --force-recreate backend
   ngrok http --domain=your-reserved-domain.ngrok-free.app 3000
   ```

   Replace the example domain with the one reserved in the ngrok account. Use
   only this tunnel to port `3000`; do not expose the backend port separately.
3. Share the frontend's HTTPS URL. Login, chat streaming, and queued-reply
   polling use that same origin; the backend remains reachable only to the
   Next.js container over the Compose network.
4. Keep the computer, containers, and tunnel running for the demo. This is a
   temporary link, not a hosted deployment.
5. To rotate weak demo operator passwords, replace `ADMIN_PASSWORD` and
   `AGENT_PASSWORD` in the ignored local `.env` with new unique values, then
   run `docker compose up -d --force-recreate backend`. Backend startup
   updates the stored password hashes for the configured operator emails; it
   does not require deleting the database volume. Keep the credentials out of
   shell history, screenshots, and Git. For plain-HTTP local development,
   restore `AUTH_COOKIE_SECURE=false` and recreate the backend.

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
   - `AUTH_COOKIE_SECURE=true`
   - `AUTH_COOKIE_SAMESITE=lax`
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
   arguments.
4. After the Space starts, verify `https://<space-domain>/health` reports
   `"db": "connected"`. A disconnected database returns HTTP 503; verify the
   Supabase URI and network configuration in the Space's secret settings
   without sharing the URI.

### 3. Deploy the frontend to Vercel

1. Import the repository in Vercel and set the project Root Directory to
   `frontend`.
2. Set `BACKEND_INTERNAL_URL` as a server-side build and runtime environment
   variable pointing to the backend's public HTTPS origin. Do not expose it
   under a `NEXT_PUBLIC_` name.

   Rewrites are resolved during the frontend build, so provide this value
   during build and at runtime for the streaming handler. The frontend uses
   same-origin requests, so `NEXT_PUBLIC_API_URL` is no longer used and CORS is
   not needed for browser calls through the proxy.
   Keep backend credentials only in the backend's secret settings.
3. Set `AUTH_COOKIE_SECURE` for HTTPS. The browser session cookie is issued by
   the backend and forwarded through the same-origin frontend proxy; `lax`
   SameSite cookies work for this same-origin flow.

## Background workers in production

Local Compose runs the outbox worker, report scheduler, and email poller as
separate processes using the same image, environment, database, and RAG index.
A Hugging Face Space runs only the API command. If production requires those
background jobs, deploy the same backend image as separate long-running worker
processes or scheduled jobs on a host that supports them; provide the same
`DATABASE_URL` and required integration variables. Do not run duplicate email
pollers against the same inbox.
