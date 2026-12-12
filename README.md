# Job Watcher

Personal job-vacancy monitor: FastAPI + SQLite backend, Angular frontend.

## Backend (no Docker)

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself).

```sh
cd backend
cp .env.example .env
uv sync
uv run alembic upgrade head      # create / migrate the DB
uv run python -m app.seed        # ~20 fake vacancies (skips if DB has data)
uv run uvicorn app.main:app --reload   # http://localhost:8000/docs
uv run pytest
uv run ruff format . && uv run ruff check .
```

After changing `app/models.py`: `uv run alembic revision --autogenerate -m "..."`.

## Frontend (no Docker)

Requires Node 22+. The dev server proxies `/api` to `localhost:8000` (`frontend/proxy.conf.json`).

```sh
cd frontend
npm install
npm start                 # http://localhost:4200
npm test -- --watch=false
npm run format            # prettier
```
