#!/bin/sh
# Plimsoll schema migrations - apply every unapplied file in <dir>, in order.
#
#   sh migrate.sh /migrations        (connection from PGHOST, PGUSER, PGPASSWORD)
#
# WHY THIS EXISTS. The schema used to be one file of CREATE ... IF NOT EXISTS,
# re-applied on every sync. That can create a table; it can never change one.
# Every feature on the roadmap needs an ALTER, so schema changes are now
# numbered files, each applied exactly once and recorded in schema_migrations.
#
# THE RULES IT ENFORCES
#   - Order is the file name: 001_baseline.sql, 002_..., sorted.
#   - Names must match NNN_lower_snake.sql. The version is interpolated into
#     SQL below, so a name that could carry a quote is refused, not escaped.
#   - Each file runs in ONE transaction together with its schema_migrations
#     row. A failure part-way rolls back both: never half a migration, and
#     never a migration recorded as applied that wasn't.
#   - An applied file must not change. Its sha256 is stored; a mismatch stops
#     the run. Editing history in place is how two databases end up with the
#     same version number and different schemas.
#
# Kept in POSIX sh because it runs in postgres:16-alpine (busybox), the image
# the db-init Job already uses - no new image, nothing to scan.
set -eu

dir="${1:?usage: migrate.sh <migrations dir>}"
q() { psql -X -q -v ON_ERROR_STOP=1 "$@"; }
# The baseline's IF NOT EXISTS prints a NOTICE per existing table when it is
# adopted by a live database. Warnings and errors still show.
export PGOPTIONS="${PGOPTIONS:-} -c client_min_messages=warning"

q -c "CREATE TABLE IF NOT EXISTS schema_migrations (
        version    text        PRIMARY KEY,
        checksum   text        NOT NULL,
        applied_at timestamptz NOT NULL DEFAULT now());"

applied=0
for f in $(ls "$dir"/*.sql | sort); do
  v=$(basename "$f" .sql)
  case "$v" in
    [0-9][0-9][0-9]_*) ;;
    *) echo "FAIL $v: migration names must look like 001_baseline.sql"; exit 1 ;;
  esac
  if printf '%s' "$v" | grep -q '[^0-9a-z_]'; then
    echo "FAIL $v: lowercase letters, digits and underscores only"; exit 1
  fi

  sum=$(sha256sum "$f" | cut -d' ' -f1)
  have=$(q -t -A -c "SELECT checksum FROM schema_migrations WHERE version = '$v';")

  if [ -n "$have" ]; then
    if [ "$have" != "$sum" ]; then
      echo "FAIL $v was changed after it was applied (sha256 differs)."
      echo "     Revert the edit and put the change in a new numbered file."
      exit 1
    fi
    continue
  fi

  echo "apply $v"
  { cat "$f"
    printf "\nINSERT INTO schema_migrations (version, checksum) VALUES ('%s', '%s');\n" "$v" "$sum"
  } | q --single-transaction -f -
  applied=$((applied + 1))
done

echo "migrations: $applied applied, $(q -t -A -c 'SELECT count(*) FROM schema_migrations;') recorded"
