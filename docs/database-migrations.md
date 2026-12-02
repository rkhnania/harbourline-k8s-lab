# Database migrations

Plimsoll's schema changes through numbered SQL files in
[`k8s/base/sql/migrations/`](../k8s/base/sql/migrations/), applied by
[`migrate.sh`](../k8s/base/sql/migrate.sh) from the `harbourline-db-init` Job on
every Argo CD sync. Introduced on 2 Dec 2026 as the first increment of the
product roadmap (R0.1).

## Why

Until then the schema was one `schema.sql` of `CREATE TABLE IF NOT EXISTS`,
re-applied on every sync. That can create a table and can never change one. Every
item on the roadmap - lots and expiry, stock status, orders created by API,
warehouse ids - is an `ALTER`, so the old arrangement had to go first.

## How it works

1. `schema_migrations` records each applied file: version, sha256, time.
2. On every run the runner walks the directory in name order and applies only
   unrecorded files.
3. Each file runs in **one transaction together with its `schema_migrations`
   row**. A failure part-way rolls both back: never half a migration, never one
   recorded that didn't apply.
4. An applied file whose sha256 no longer matches stops the run. History is
   never edited in place.
5. `001_baseline.sql` is the schema as it stood on 2 Dec. Its `IF NOT EXISTS`
   statements are what let the live database adopt it without a special case.

The pytest fixtures for Core and Insight apply the same files the same way, so
the tests always run against the schema a deployment would have.

## Adding a migration

1. Create `k8s/base/sql/migrations/NNN_what_it_does.sql` - the next number,
   lowercase, underscores. Write plain DDL; **no `BEGIN`/`COMMIT`**, the runner
   wraps the file in a transaction.
2. Add it to the `harbourline-db-migrations` list in
   [`k8s/base/kustomization.yaml`](../k8s/base/kustomization.yaml). Kustomize
   does not glob; a file missing from that list never reaches the cluster.
3. `make test-migrations` - runs the real runner against a throwaway Postgres
   and checks step 2 for you.
4. `make test-api && make test-reports`, push, then `make migrations` shows it
   applied on the live database.

## Rules worth knowing before writing one

- **Never edit an applied migration.** Write a new one. The checksum check
  exists because two databases with the same version and different schemas is
  the failure that takes longest to find.
- **Additive first.** Add a column as nullable or with a default, backfill, then
  tighten it in a later migration. Three replicas of Core keep running the old
  code while a rollout is in progress.
- **Big tables, careful locks.** `CREATE INDEX CONCURRENTLY` cannot run inside a
  transaction, so it is out of scope for this runner. At Plimsoll's size a plain
  `CREATE INDEX` is fine; revisit when the ledger is large.
- **Down migrations are deliberately absent.** Rolling a WMS schema back would
  drop data written since. A mistake is fixed forwards with a new migration.

## Commands

| Command | What it shows |
|---|---|
| `make test-migrations` | 9 checks: apply once, no-op rerun, adopt an existing schema, roll back a failure, refuse an edit, refuse a bad name, every file shipped |
| `make migrations` | What the live database has applied |
| `kubectl --context kind-harbourline -n harbourline logs job/harbourline-db-init` | The last run: `apply NNN_...` per new file, then `migrations: N applied, M recorded` |
