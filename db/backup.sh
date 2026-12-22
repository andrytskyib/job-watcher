#!/bin/sh
# Database dumps in /backups, run by the `backup` service of compose.prod.yaml (docs/DEPLOY.md):
#   nightly        one dump now, then one every night at 03:00 UTC
#   once           one dump now
#   restore FILE   replace the whole database with a dump, all or nothing (stop the app first)
set -eu
umask 077 # dumps hold password hashes and private notes
KEEP_DAYS=14

dump() {
  f="/backups/jobwatcher-$(date -u +%Y%m%dT%H%M%SZ).dump"
  # A failed dump leaves no file that looks like a backup, and deletes no old one.
  if pg_dump -Fc -f "$f.part" && mv "$f.part" "$f"; then
    find /backups -name 'jobwatcher-*.dump' -mtime "+$((KEEP_DAYS - 1))" -delete
    find /backups -name 'jobwatcher-*.part' -mtime +0 -delete # left by a killed dump
    echo "backup: wrote $f"
  else
    rm -f "$f.part"
    echo "backup: FAILED" >&2
    return 1
  fi
}

case "${1:-}" in
  once) dump ;;
  nightly)
    while :; do
      dump || true # the healthcheck reports a day without a dump
      s=$(((86400 + 3 * 3600 - $(date +%s) % 86400) % 86400))
      sleep $((s > 0 ? s : 86400))
    done
    ;;
  restore)
    sql=$(mktemp)
    trap 'rm -f "$sql"' EXIT
    # The whole dump becomes SQL first: a damaged file stops here, before anything is dropped.
    echo 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;' >"$sql"
    pg_restore --no-owner -f - "$2" >>"$sql"
    # Sessions and links that were revoked after the dump must not work again.
    cat >>"$sql" <<'SQL'
DO $$ BEGIN
  IF to_regclass('public.sessions') IS NOT NULL THEN DELETE FROM public.sessions; END IF;
  IF to_regclass('public.invites') IS NOT NULL THEN
    DELETE FROM public.invites WHERE used_at IS NULL;
  END IF;
END $$;
SQL
    psql -q --single-transaction -v ON_ERROR_STOP=1 -f "$sql" >/dev/null
    echo "backup: restored $2"
    ;;
  *)
    echo "usage: backup.sh nightly | once | restore FILE" >&2
    exit 2
    ;;
esac
