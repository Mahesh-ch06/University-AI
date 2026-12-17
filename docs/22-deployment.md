# Deployment & Branching Strategy

## GitHub Branch Separation
To separate production and development safely:

| Branch | Environment | Purpose | Deployment Trigger |
| :--- | :--- | :--- | :--- |
| **`main`** | **Production** | Stable, thoroughly tested code deployed to students. | Auto-deploys to Render & Vercel Production. |
| **`develop`** | **Development** | Active day-to-day integration branch for new features, experiments, and PRs. | Local dev or Render/Vercel Staging/Preview. |

### Development Workflow:
1. Create feature branches off `develop` (e.g. `feat/attendance-calculator`, `fix/chat-scroll`).
2. Test locally against `develop`.
3. Open a Pull Request into `develop` and merge after review.
4. When ready for a production release, merge `develop` into `main`.

## Environments
Development -> Staging -> Production

## Recommended containers
- frontend
- backend
- postgres
- redis
- chromadb/vector service as selected
- ollama/local model service where appropriate

## Configuration
Use environment variables/secrets management.

Required examples:
LLM_PROVIDER
LLM_BASE_URL
LLM_MODEL
DATABASE_URL
REDIS_URL
JWT_SECRET

## Production
- HTTPS
- Backups
- Health checks
- Monitoring
- Log aggregation
- Resource limits
- Database migrations
- Rollback plan

## 100% Free Deployment Guide

### Frontend on Vercel
- **Root Directory**: `frontend`
- **Framework Preset**: Vite
- **Build Command**: `npm run build`
- **Output Directory**: `dist`
- **Environment Variable**: `VITE_API_BASE_URL` = `<your-backend-url>`
- **Routing**: Handled by [frontend/vercel.json](file:///home/mahesh/Documents/University-AI/frontend/vercel.json) rewrites.

### Backend Hosting Options (Free Tier)
1. **Render.com (Free Web Service)**:
   - Deploy backend using the included [backend/Dockerfile](file:///home/mahesh/Documents/University-AI/backend/Dockerfile).
   - Set environment variable `PORT=8080`.
   - Set `CHROMA_PERSIST_DIR=./chroma_data` for embedded persistent vector storage. An absolute path (a mounted
     volume such as `/data/chroma_data`) is used exactly as given for every index read and write and for the
     handbook fingerprint (`handbook.sha256`), even though the repository also bundles `backend/chroma_data`;
     a relative path keeps finding the bundled index (`app/db/chroma.py: persist_dir`).
   - Render's `RENDER=true` disables automatic handbook vector re-indexing on startup; the admissions agent reads
     handbook files directly and builds its BM25 index. Set `CHROMA_AUTO_INDEX_HANDBOOK_ON_RENDER=true` only when
     automatic Chroma indexing is desired.
   - Chroma operations taking at least one second emit `CHROMA_CALL_SLOW` warnings with thread-queue, lock-wait, and
     execution durations, so slow storage/index operations can be distinguished from model or stream delays in logs.
2. **Neon.tech (Free Serverless PostgreSQL)**:
   - Provides free `DATABASE_URL` (`postgresql+asyncpg://...`).
3. **Upstash (Free Serverless Redis)**:
   - Provides free `REDIS_URL` (`rediss://...`).
4. **Cloudflare Tunnel / ngrok (Tunnel Local Backend to Vercel)**:
   - Run existing Docker containers + Ollama locally.
   - Run `cloudflared tunnel --url http://localhost:8080` or `ngrok http 8080` to get a free HTTPS URL.
   - Set `VITE_API_BASE_URL` in Vercel to that tunnel URL.

### Versions (Dec 2026)
Python is **3.12** everywhere: `.python-version` (repository root and `backend/`) is read by Render's native Python
build and by CI (`actions/setup-python` `python-version-file`), and the Dockerfile uses `python:3.12-slim`. On Render,
remove any `PYTHON_VERSION` environment variable or set it to `3.12` (the variable wins over the file). Libraries are
pinned exactly in `backend/requirements.txt` (the versions of main's last green CI run); Dependabot proposes upgrades
weekly as pull requests, so a new library release reaches production only after the full test suite has passed with
it. Before pinning, Render built with Python 3.14 and whatever library versions were newest that day, which CI had
never run.
