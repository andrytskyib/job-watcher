# Deploying to a server

One Linux server, Docker, HTTPS from [Caddy](https://caddyserver.com) with a free Let's Encrypt
certificate. Caddy is the only service with public ports; the app and Postgres stay on Docker
networks. Reasons: [ADR 0010](decisions/0010-multi-user.md) §8, [ADR 0011](decisions/0011-postgres.md) §3.

`scripts/prod.sh` is `docker compose` with the production files; every compose command works with it
(`scripts/prod.sh ps`, `logs -f app`, `down`, …). Run it as a user who may use Docker.

## 1. What you need

- Any Linux server with a public IPv4 address, 2 GB of RAM (the image is built on it) and 10 GB of disk.
- Docker Engine 25 or newer with Compose 2.24.4 or newer: <https://docs.docker.com/engine/install/>.
- Ports 80 and 443 (TCP) open in the provider's firewall, plus 443 (UDP) for HTTP/3 if you want it.
  Nothing else but SSH.
- A host name whose DNS **A** record points to the server. No AAAA record, unless you turn on
  [IPv6 in Docker](https://docs.docker.com/engine/daemon/ipv6/): without it all IPv6 visitors have
  the same address for the app and share one sign-in rate limit.

## 2. Configure

```bash
git clone https://github.com/andrytskyib/job-watcher.git && cd job-watcher
cp db.env.example db.env && chmod 600 db.env
```

In `db.env` set the three passwords (`openssl rand -hex 24` for each) and `DOMAIN`. The passwords
are used once, when the database is created: changing them here later breaks the connection.

Optional: `backend/.env` (`chmod 600` too), with only the settings you need from
[`backend/.env.example`](../backend/.env.example):

| Variable | What |
|---|---|
| `TELEGRAM_BOT_TOKEN` | the bot that sends notifications; each user adds their chat id on `/account` |
| `RATES` | salary conversion to USD |

The compose files set the rest and win over `backend/.env`: `APP_ENV=prod` (Secure cookies, no API
docs), `ALLOWED_HOSTS` = `DOMAIN`, `CORS_ORIGINS` = none, `DATABASE_URL`. In prod the app refuses to
start when `ALLOWED_HOSTS` is empty or has a wildcard, or an allowed origin isn't `https://`.

## 3. Start

```bash
scripts/prod.sh up -d --build
scripts/prod.sh ps          # app, db and backup are "healthy" after a minute or two
scripts/prod.sh exec app python -m app.cli create-admin you@example.com   # asks for a password
```

Open `https://<DOMAIN>` and sign in. Then *Users* → *Invite user*: copy the link and send it to the
person yourself (the app sends no email). A link works once, for 7 days.

No certificate? See `scripts/prod.sh logs caddy`: usually DNS doesn't point here yet, or port 80 is
closed.

To monitor the app, poll `https://<DOMAIN>/api/health` (no sign-in, answers `{"status":"ok"}`).

## 4. Upgrade

```bash
scripts/prod.sh exec backup sh /backup.sh once   # a fresh dump
git pull
scripts/prod.sh build --pull                     # newest base images: security patches
scripts/prod.sh pull caddy db backup
scripts/prod.sh up -d                            # migrations run when the app starts
scripts/prod.sh up -d --force-recreate caddy backup   # they keep the old Caddyfile and backup.sh otherwise
```

If the new version doesn't work, go back: `scripts/prod.sh stop app`, `git checkout <old commit>`,
`scripts/prod.sh build`, then *Restore* below with the dump from before the upgrade. Don't start the
app in between: the new version would migrate the restored data again. Afterwards run
`scripts/prod.sh up -d --force-recreate caddy backup`, and `git checkout main` before the next upgrade.

A new Postgres **major** version also needs a dump and a restore.

Edits to `config/sources.yaml` need `scripts/prod.sh up -d --build` too: the file is in the image.

## 5. Backups

The `backup` service writes `backups/jobwatcher-<UTC time>.dump` when it starts and every night at
03:00 UTC, and deletes dumps older than 14 days. `scripts/prod.sh ps` shows it as *unhealthy* when the
newest one is over 26 hours old. Only root can read the files: they hold password hashes and notes.

**They are on the same disk as the database**: copy them elsewhere regularly, for example from your
own computer, onto an encrypted disk:

```bash
umask 077   # readable by you only
ssh you@server '/path/to/job-watcher/scripts/prod.sh exec -T backup tar -C / -c backups' > ~/job-watcher-backups.tar
tar -tf ~/job-watcher-backups.tar   # lists the dumps; an error or an empty list = no backup
```

### Restore

Replaces the whole database, in one transaction: a damaged dump changes nothing.

```bash
scripts/prod.sh stop app
scripts/prod.sh exec backup sh /backup.sh once                              # keep today's state
scripts/prod.sh exec backup sh /backup.sh restore /backups/jobwatcher-….dump
scripts/prod.sh up -d                                                       # not `start`: that keeps the old image
```

On a new server do steps 1–3 first (without `create-admin`), copy the dump to your home directory
there, run `sudo install -m 600 ~/<file> backups/` (Docker creates `backups/` as root), then restore.

Everyone has to sign in again, and open invite and reset links stop working. Accounts, roles
and passwords become what they were at the time of the dump: check *Users* at once for people you have
deactivated or demoted since, and send a new reset link to anyone whose password was reset since.

### Moving your local data to the server

On your computer:

```bash
umask 077   # readable by you only
docker compose --env-file db.env exec -T db pg_dump -U postgres -Fc jobwatcher > local.dump
```

Bring it to the server and restore it as above. Then delete every copy of `local.dump`: the 14-day
cleanup only removes the server's own dumps. If the dump is from before user accounts and has statuses or profiles, the app keeps restarting with "run `create-admin` first" in
its log. Then run `scripts/prod.sh run --rm app python -m app.cli create-admin you@example.com`; the
next restart finishes the upgrade.

## 6. How it is locked down

- HTTP only redirects to HTTPS. The app adds HSTS and a Content-Security-Policy (`app/middleware.py`).
- The app trusts `X-Forwarded-*` from Caddy's fixed address only. If `172.31.250.0/28` is taken on
  your network, change every `172.31.250.` in `compose.prod.yaml`.
- Invite links are secrets: the app's access log and Caddy's error log hide everything after
  `/invite/`. Don't add a Caddy `log` directive without the same filter.
- Exactly one app process: the scheduler, the rate limits and the decision cache live in it. Don't
  raise `--workers` and don't scale the `app` service.
