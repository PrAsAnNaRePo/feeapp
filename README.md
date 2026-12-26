# FeeLink

Fee collection for tuition centers, academies and clubs. See `PLAN.md`.

| Folder | What |
|---|---|
| `backend/` | FastAPI API + background worker (Postgres, Redis) |
| `frontend/` | Next.js admin app + the parents' pay page |

## Run everything (Docker / Colima)

```bash
cp .env.example .env            # optional; local defaults work as-is
docker-compose up --build -d
```

- App: http://localhost:3000 (sign up to create a center)
- API docs: http://localhost:8000/docs
- Database migrations run automatically when the API starts.
- WhatsApp messages are printed to the logs: `docker-compose logs -f api worker`

Stop: `docker-compose down` (add `-v` to also delete the database).

## Develop

See `backend/README.md` and `frontend/README.md`. With the stack's `db` running,
backend tests can use real Postgres:

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://feeapp:feeapp@localhost:5432/feeapp_test uv run pytest
```

(create the test database once: `docker-compose exec db psql -U feeapp -c "CREATE DATABASE feeapp_test"`)
