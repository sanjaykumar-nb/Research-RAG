# RAG Platform

A multi-tenant Retrieval-Augmented Generation platform: FastAPI backend,
React frontend, project-scoped document ingestion and citation-backed
querying with an optional web-search fallback. Built to run entirely on
free-tier hosting with no credit card required (Render + Cloudflare Pages +
Neon + Qdrant Cloud + Upstash + Backblaze B2 + Groq + Hugging Face + Tavily)
- see [render.yaml](render.yaml) and the Deploy section below.

---

## Architecture

```
┌─────────────┐        ┌──────────────────────────────────────────┐
│  Frontend   │  HTTP  │              FastAPI app                  │
│ React+Vite  │◄──────►│  /auth /projects /documents /query /admin │
│ (Cloudflare │        │                                            │
│  Pages)     │        │  Auth: JWT + API keys (security.py)       │
└─────────────┘        │  Ingestion: BackgroundTasks (no worker    │
                        │  service - services/ingestion.py)         │
                        │  Query: vector + keyword hybrid search,   │
                        │  Groq generation, Tavily web fallback     │
                        └───────────┬────────────────────────────────┘
                                    │
        ┌───────────────┬──────────┼───────────┬───────────────┐
        ▼               ▼          ▼           ▼               ▼
   ┌─────────┐    ┌──────────┐ ┌────────┐ ┌──────────┐   ┌──────────┐
   │ Postgres│    │  Redis   │ │ Qdrant │ │ S3-compat│   │Groq / HF │
   │ (Neon)  │    │(Upstash) │ │ Cloud  │ │(B2 / R2 /│   │ / Tavily │
   │ metadata│    │ cache +  │ │ single │ │  MinIO)  │   │ LLM +    │
   │ + RBAC  │    │rate limit│ │collection,│ documents│  │embeddings│
   │         │    │          │ │project_id │(encrypted)│ │+ web srch│
   │         │    │          │ │ filtered  │           │ │          │
   └─────────┘    └──────────┘ └────────┘ └──────────┘   └──────────┘
```

Multi-tenant isolation is enforced at the vector layer by always ANDing a
`project_id` filter into every Qdrant query (`VectorStore.build_filter` in
[services/embedding.py](src/rag/services/embedding.py)) rather than using
per-tenant collections - one shared collection, filtered per request.

---

## Tech stack

| Layer | Technology | Notes |
|-------|------------|-------|
| Backend | FastAPI + SQLAlchemy (async, asyncpg) + Pydantic v2 | |
| Database | PostgreSQL | Neon (prod, free) / local container (dev) |
| Vector DB | Qdrant | single shared collection, tenant-filtered |
| Cache / rate limiting | Redis | Upstash (prod, free) / local container (dev); fails open if unreachable |
| Object storage | Any S3-compatible provider | Backblaze B2 (prod, free, no card) / MinIO (dev) |
| LLM | Groq (`groq.AsyncGroq`) | required |
| Embeddings | Hugging Face Inference API | required at runtime |
| Web search fallback | Tavily | optional |
| Frontend | React + TypeScript + Vite + Tailwind v4 + React Router v7 | |
| Background jobs | FastAPI `BackgroundTasks` | no separate worker/Celery - fits a single free-tier service |

---

## Demo walkthrough (local, via Docker Compose)

This runs the whole backend stack (Postgres, Redis, Qdrant, MinIO as a local
S3 stand-in, and the API) in containers, and the frontend directly with
Vite. You'll need free API keys from **Groq** (required) and **Hugging
Face** (required for embeddings) before starting - Tavily is optional and
only powers the web-search fallback.

```bash
# 1. Configure environment
cp .env.example .env
# Edit .env: at minimum set GROQ_API_KEY and HF_API_TOKEN to real values,
# and generate JWT_SECRET / API_KEY_SALT / ENCRYPTION_KEY (commands are
# in the comments of .env.example). The DATABASE_URL/REDIS_URL/QDRANT_URL/
# S3_* values already in .env.example match docker-compose.yml's service
# names, so you don't need to change those for local use.

# 2. Start the backend stack
docker compose up --build
# Wait for the api service to report healthy - it creates all DB tables
# and the Qdrant collection automatically on first boot (no migration
# step needed for local dev).

# 3. In a second terminal, start the frontend
cd frontend
cp .env.example .env.local   # VITE_API_BASE_URL already points at localhost:8000
npm install
npm run dev
# Open http://localhost:3000
```

Then, in the browser:
1. **Register** an account, then **create a project**.
2. **Upload** [sample-data/demo-notes.md](sample-data/demo-notes.md) (or any
   PDF/txt/md/docx) to the project and wait for its status to become
   `indexed` (ingestion runs in the background - refresh the documents list).
3. **Ask a question** about it, e.g. *"What's the price for a 10-unit order,
   and what support SLA comes with it?"* - the answer streams back with
   citations pointing at the chunks it drew from.
4. To see the **admin panel**, promote your account once from a terminal:
   ```bash
   docker compose exec api python scripts/create_admin.py you@example.com
   ```
   Log out and back in (roles are baked into the JWT) and the Admin nav
   section becomes visible - system stats, user list, and all-projects list.

---

## Deploy to Render + Cloudflare Pages

See the walkthrough in this repo's deployment notes: create free accounts on
Neon (Postgres), Qdrant Cloud, Upstash (Redis), and Backblaze B2, plus API
keys from Groq, Hugging Face, and Tavily. Then:

1. **Render**: New → Blueprint → point at this repo (picks up
   [render.yaml](render.yaml)) → add the secrets listed in `.env.example`
   as environment variables in the Render dashboard → deploy.
2. **Cloudflare Pages**: connect this repo, root directory `frontend`,
   build command `npm run build`, output directory `dist`, env var
   `VITE_API_BASE_URL` set to your Render URL + `/api/v1`.
3. Back in Render, set `ALLOWED_ORIGINS` to your Pages domain and redeploy
   (CORS blocks the frontend otherwise).

Render's free tier spins the service down after 15 minutes idle; the first
request after that takes 30-60s to wake it back up.

---

## Project structure
```
rag-hosted/
├── src/rag/
│   ├── main.py               # FastAPI app entry, router registration
│   ├── config.py             # Pydantic Settings (env-driven)
│   ├── database.py           # Async SQLAlchemy engine/session, init_db()
│   ├── security.py           # JWT, password hashing, API keys, rate limiter
│   ├── models/orm_models.py  # SQLAlchemy models (User, Project, Document, Chunk, ...)
│   ├── api/routes/           # auth, projects, documents, query, admin
│   └── services/             # embedding/vector store, storage, ingestion,
│                              # query_service, rag_agent, streaming, admin
├── frontend/                  # React + Vite + Tailwind app
├── scripts/create_admin.py    # Promote a user to admin (demo/bootstrap)
├── sample-data/demo-notes.md  # Sample document for the demo walkthrough
├── docker-compose.yml         # Local dev stack (Postgres/Redis/Qdrant/MinIO/api)
├── docker-compose.test.yml    # CI/integration test stack
├── Dockerfile                 # Production image (used by both Docker Compose and Render)
├── render.yaml                # Render Blueprint
└── pyproject.toml             # Backend dependencies (pinned)
```

---

## 📝 Development Guidelines

### Testing
```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=src --cov-report=term-missing

# Lint
ruff check src/

# Type check
mypy src/
```

### Code Style
- Ruff for linting/formatting (line-length=100)
- Type hints required (mypy strict)
- Structured logging with correlation IDs
- Comprehensive error handling with custom exceptions

### Git Workflow
- Feature branches from `main`
- PRs require: tests passing, linting clean, type check clean
- Squash merge to `main`
- Semantic versioning

---

## 📄 License

MIT License - see LICENSE file for details.

---

## 🤝 Contributing

1. Fork the repository
2. Create feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open Pull Request

---

## 📞 Support

- **Issues**: GitHub Issues
- **Discussions**: GitHub Discussions
- **Security**: security@example.com (PGP key available)

---

*Built with ❤️ for researchers, engineers, and knowledge workers who value privacy and performance.*