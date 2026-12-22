# Moving an old SQLite database to Postgres

Only for installs from before Postgres ([ADR 0011](decisions/0011-postgres.md)): copies
`backend/jobwatcher.db` into the Postgres database, once. The SQLite file is opened read-only and
never deleted. Stop the app first, so its scheduler doesn't write meanwhile.

```bash
cp backend/jobwatcher.db backend/jobwatcher.backup.db   # 1. back up the old file
make db-up                                              # 2. start Postgres
cd backend
uv run alembic upgrade f2f0a98d88b0                     # 3. the revision of the SQLite file
cd ..
make import-sqlite FILE=backend/jobwatcher.db           # 4. prints the row count per table
make migrate                                            # 5. the rest of the migrations
```

- **Step 3**: both sides must be at the same revision. If the file is older, the import names the
  revision to use. If Postgres is already past it, use `downgrade` instead of `upgrade`.
- **Step 4** runs in one transaction and compares the counts: either everything is imported or
  nothing changes. It refuses a database that has rows (for example from `make seed`).
  `make import-sqlite FILE=… FORCE=1` **deletes those rows first**; dump them if you may want
  them back: `docker compose --env-file db.env exec -T db pg_dump -U postgres -Fc jobwatcher > old.dump`.
- **Step 5**, once user accounts exist (#24): statuses, notes and profiles go to the first admin.
  `make migrate` stops with "run `create-admin` first"; run `make create-admin EMAIL=you@example.com`
  and `make migrate` again.
