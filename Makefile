# Harbourline lab - operator verbs.
#
# WHY THIS FILE EXISTS.
# Every check in this repo used to be an improvised one-liner pasted into a
# terminal. Those fail in ways that have nothing to do with the cluster:
# a grep that matches the wrong Service, a "!" that bash expands as history,
# chained sleeps that stack up in a paste buffer and swallow the output.
# A target is written once, reviewed once, and is then the same every time.
#
#   make help
#
CTX ?= kind-harbourline
NS  ?= monitoring
PROM = kps-kube-prometheus-stack-prometheus
PVE  ?= 192.168.0.50
CURL = curlimages/curl:8.11.1

K = kubectl --context $(CTX)

.PHONY: help status apps sync pve-seal pve-verify pve-logs pve-targets \
        pve-restart deck-why render schema smoke test-api test-deck test-reports test-web test-migrations migrations \
        waves argocd-health keycloak-seal keycloak-status keycloak-user keycloak-admin-password auth-check oidc-clients auth-audit figma-capture \
        vm-seal-secrets vm-render floor-demo docs-images check-waves \
        longhorn-s3-key longhorn-backup-volumes longhorn-backup-now longhorn-backup-status \
        restore-drill restore-drill-verify restore-drill-clean prod-audit \
        ntfy-setup kps-upgrade db-compare db-freeze db-resync db-unfreeze db-in-use db-failover-test assist-check assist-key assist-question-test

help:
	@grep -E '^[a-z-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	 | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

status: ## Everything that is not Running or not Synced
	@echo "--- applications not Synced/Healthy ---"
	@$(K) -n argocd get applications.argoproj.io \
	  -o custom-columns=NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status \
	  --no-headers | grep -v "Synced *Healthy" || echo "  all green"
	@echo "--- pods not Running/Completed ---"
	@# awk exits 0 whether or not it printed anything, so "|| echo" never
	@# fired and a healthy cluster printed nothing at all. Count instead.
	@$(K) get pods -A --no-headers \
	  | awk '$$4!="Running" && $$4!="Completed" {print "  "$$1"/"$$2"  "$$4; n++} END {if (!n) print "  all green"}'

waves: ## Argo CD applications in sync-wave order, with sync and health
	@# No annotation means wave 0; sort -n reads "<none>" as 0, so it lands there.
	@$(K) -n argocd get applications.argoproj.io --no-headers \
	  -o custom-columns='WAVE:.metadata.annotations.argocd\.argoproj\.io/sync-wave,NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status' \
	  | sort -n -k1

argocd-health: ## Install the Application health check that makes sync waves wait
	@# Not managed by Argo CD: Argo manages everything except itself. Recorded
	@# in docs/cluster-state-not-in-git.md; a rebuilt cluster gets the same file
	@# from terraform/kind-bootstrap. Idempotent - safe to re-run.
	@$(K) -n argocd patch configmap argocd-cm --type merge -p "$$(python3 -c 'import json,sys; print(json.dumps({"data": {"resource.customizations.health.argoproj.io_Application": open(sys.argv[1]).read()}}))' k8s/argocd/config/application-health.lua)"

apps: ## All Argo CD applications
	@$(K) -n argocd get applications.argoproj.io

sync: ## Force Argo to re-read Git now.  make sync APP=monitoring-config
	@test -n "$(APP)" || { echo "usage: make sync APP=<application>"; exit 1; }
	@$(K) -n argocd patch application.argoproj.io $(APP) --type merge \
	  -p '{"metadata":{"annotations":{"argocd.argoproj.io/refresh":"hard"}}}'

pve-seal: ## Seal the Proxmox API token (prompts, or pass PVE_TOKEN=...)
	@bash scripts/seal-pve-token.sh

pve-restart: ## Restart the exporter so it re-reads its env vars
	@$(K) -n $(NS) rollout restart deploy/pve-exporter
	@$(K) -n $(NS) rollout status deploy/pve-exporter --timeout=90s

pve-verify: ## Ask the exporter directly - isolates exporter<->Proxmox
	@$(K) -n $(NS) run pvecheck-$$$$ --rm -i --restart=Never --quiet \
	  --image=$(CURL) -- -s "http://pve-exporter:9221/pve?target=$(PVE)" \
	  | head -20

pve-targets: ## Ask Prometheus - isolates Prometheus<->exporter
	@$(K) -n $(NS) run promcheck-$$$$ --rm -i --restart=Never --quiet \
	  --image=$(CURL) -- -s \
	  "http://$(PROM):9090/api/v1/query?query=count(pve_up)" | head -c 400
	@echo

pve-logs: ## Last 40 lines from the exporter
	@$(K) -n $(NS) logs -l app.kubernetes.io/name=pve-exporter --tail=40

deck-why: ## Why is a pod not starting - image, events, last state
	@$(K) -n harbourline describe pod -l app.kubernetes.io/name=deck \
	  | grep -iE "image:|reason|message|exit code" | tail -20

render: ## Prove every kustomize directory still builds before pushing
	@# Discovered, not listed. A hardcoded list silently stops covering a
	@# directory the day someone adds one - which is the same failure shape as
	@# the CI path filter that left deck unbuilt for two weeks.
	@for d in $$(find k8s -name kustomization.yaml -printf '%h\n' | sort); do \
	   $(K) kustomize $$d > /dev/null && echo "  OK   $$d" || echo "  FAIL $$d"; \
	 done

test-api: ## Run the api suite on CI's Python against a throwaway Postgres
	@# WSL python is 3.14; CI and the runtime images are 3.12. A pass on the
	@# wrong interpreter is weaker evidence than no pass at all, because it
	@# feels like proof. This runs the suite the way CI will run it.
	@docker rm -f plimsoll-test-db >/dev/null 2>&1 || true
	@docker network create plimsoll-test >/dev/null 2>&1 || true
	@docker run -d --rm --name plimsoll-test-db --network plimsoll-test \
	   -e POSTGRES_PASSWORD=postgres postgres:16-alpine >/dev/null
	@until docker exec plimsoll-test-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
	@docker run --rm --network plimsoll-test -v "$$PWD":/w -w /w/api \
	   -e TEST_DB_HOST=plimsoll-test-db -e TEST_DB_PASSWORD=postgres \
	   python:3.12-slim sh -c \
	   "pip install -q --root-user-action=ignore --disable-pip-version-check -r requirements.txt -r requirements-dev.txt && python -m pytest -q"; \
	 rc=$$?; \
	 docker rm -f plimsoll-test-db >/dev/null 2>&1; \
	 docker network rm plimsoll-test >/dev/null 2>&1; \
	 exit $$rc

smoke: ## Re-run the post-deployment smoke test and show the result
	@# The smoke test Job is rendered by the CHART, gated on
	@# smokeTest.enabled, which only values-web.yaml sets - so re-running it
	@# means syncing the `web` Application, not `harbourline`. That is not
	@# guessable from the Job's name or its namespace, and guessing it wrong
	@# re-runs db-init instead and reports a stale PASS from the previous run.
	@# Encoded here so nobody has to know. Note the Application is called
	@# harbourline-web, not web - the FILENAME is web.yaml, which is not the
	@# object's name. Assuming they match cost a round trip on 28 Nov.
	@#
	@# FIXED 29 Nov. This used to set the hard-refresh annotation and sleep 60.
	@# A refresh re-reads Git but only SYNCS if something changed, so on an
	@# idle cluster no sync ran, no hook fired, and the Job - deleted 15 min
	@# after finishing by ttlSecondsAfterFinished - was simply not there:
	@#   jobs.batch "harbourline-smoke-test" not found
	@# It only ever worked because a CI deploy had just triggered a sync.
	@# Now it starts a real sync operation, waits for a Job with a NEW uid
	@# (BeforeHookCreation recreates it, so the old one must not be read as
	@# the result), waits for it to finish, and prints its log.
	@old=$$($(K) -n harbourline get job harbourline-smoke-test -o jsonpath='{.metadata.uid}' 2>/dev/null); \
	 $(K) -n argocd patch application.argoproj.io harbourline-web --type merge \
	   -p '{"operation":{"initiatedBy":{"username":"make-smoke"},"sync":{"syncStrategy":{"hook":{}}}}}' >/dev/null && \
	 echo "sync started on harbourline-web (owner of the smoke test), waiting for the hook..." && \
	 for i in $$(seq 1 90); do \
	   uid=$$($(K) -n harbourline get job harbourline-smoke-test -o jsonpath='{.metadata.uid}' 2>/dev/null); \
	   [ -n "$$uid" ] && [ "$$uid" != "$$old" ] && break; sleep 2; \
	 done; \
	 [ -n "$$uid" ] && [ "$$uid" != "$$old" ] || { echo "no new smoke-test Job after 180s - check: make apps"; exit 1; }; \
	 $(K) -n harbourline wait --for=condition=complete --timeout=240s job/harbourline-smoke-test >/dev/null 2>&1; \
	 $(K) -n harbourline logs job/harbourline-smoke-test --tail=30; \
	 [ "$$($(K) -n harbourline get job harbourline-smoke-test -o jsonpath='{.status.succeeded}')" = "1" ]

schema: ## Objects and row counts the init Job will produce
	@$(K) -n harbourline exec sts/harbourline-db -- psql -U postgres -c "\\dt" 2>/dev/null \
	  || echo "database not reachable - is the harbourline Application synced?"

test-deck: ## Run the deck suite on CI's Python (no database needed)
	@docker run --rm -v "$$PWD":/w -w /w/deck python:3.12-slim sh -c \
	   "pip install -q --root-user-action=ignore --disable-pip-version-check -r requirements-dev.txt && python -m pytest -q"

check-waves: ## Fail if an Application in a negative sync wave renders an Ingress (it would block the weekly rebuild)
	@python3 scripts/check-waves.py

docs-images: ## Regenerate the Portal and Floor screenshots in docs/images from web/ (headless Chromium, mock backend)
	@python3 web/tests/capture_docs.py

test-web: ## Run the Portal UI checks in headless Chromium (no cluster needed)
	@# Same as the CI job: the real index.html against a mock Core and Insight.
	@# First run downloads Chromium into the container, about two minutes.
	@docker run --rm -v "$$PWD":/w -w /w -e SHOTS=web/tests/shots python:3.12-slim sh -c \
	   "pip install -q --root-user-action=ignore -r web/tests/requirements.txt \
	    && python -m playwright install --with-deps chromium >/dev/null 2>&1 \
	    && python web/tests/test_portal.py"

figma-capture: ## Freeze every Portal screen (desktop/tablet/phone) into HTML for Figma's html_to_figma
	@docker run --rm -v "$$PWD":/w -w /w python:3.12-slim sh -c \
	   "pip install -q --root-user-action=ignore -r web/tests/requirements.txt \
	    && python -m playwright install --with-deps chromium >/dev/null 2>&1 \
	    && python scripts/figma-capture.py"
	@echo "-> web/tests/shots/figma/ (git-ignored). POST each to an html_to_figma submit URL, cssSelector=.figma-frame"

test-migrations: ## Prove the migration runner: applies once, rolls back on failure, refuses edited history
	@# Same script CI runs. -h 127.0.0.1 on pg_isready matters: the postgres
	@# image runs a socket-only server during initdb, so a plain pg_isready
	@# says "ready" moments before the real server restarts.
	@docker rm -f plimsoll-mig-db >/dev/null 2>&1 || true
	@docker network create plimsoll-mig >/dev/null 2>&1 || true
	@docker run -d --rm --name plimsoll-mig-db --network plimsoll-mig \
	   -e POSTGRES_PASSWORD=postgres postgres:16-alpine >/dev/null
	@until docker exec plimsoll-mig-db pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
	@docker run --rm --network plimsoll-mig -v "$$PWD":/w:ro \
	   -e PGHOST=plimsoll-mig-db -e PGUSER=postgres -e PGPASSWORD=postgres \
	   postgres:16-alpine sh /w/k8s/base/sql/test-migrations.sh; \
	 rc=$$?; \
	 docker rm -f plimsoll-mig-db >/dev/null 2>&1; \
	 docker network rm plimsoll-mig >/dev/null 2>&1; \
	 exit $$rc

migrations: ## Which migrations the live database has applied
	@$(K) -n harbourline exec sts/harbourline-db -- psql -U postgres -c \
	  "SELECT version, left(checksum, 12) AS sha256, applied_at FROM schema_migrations ORDER BY version;"

keycloak-seal: ## Generate + seal Keycloak's DB and admin passwords (never displayed)
	@bash scripts/seal-keycloak-secrets.sh

keycloak-status: ## Keycloak rollout, and the realm's OIDC issuer as browsers see it
	@$(K) -n identity rollout status deploy/keycloak --timeout=300s
	@# --retry: the rollout reports Available a few seconds before the ingress
	@# routes to the new pod, and the first answer is an empty 503.
	@curl -sf --retry 10 --retry-delay 3 --retry-connrefused http://keycloak.localtest.me/realms/plimsoll/.well-known/openid-configuration \
	  | python3 -c 'import sys,json; d=json.load(sys.stdin); print("issuer:", d["issuer"]); print("jwks:  ", d["jwks_uri"])'

keycloak-user: ## Create a user with one role. make keycloak-user KC_USER=ramsin KC_ROLE=admin
	@bash scripts/keycloak-user.sh

auth-check: ## Prove Core verifies live Keycloak tokens (prints verdicts only, never the token)
	@bash scripts/auth-check.sh

oidc-clients: ## Give Deck and the smoke test Keycloak logins: set live + seal both namespaces (never displayed)
	@bash scripts/oidc-clients.sh

vm-seal-secrets: ## VM cluster: generate + seal Plimsoll's 4 secrets for harbourline-vm's own controller (never displayed)
	@bash scripts/vm-seal-secrets.sh

vm-render: ## VM cluster: render what its Argo CD would apply (kustomize + helm), no cluster needed
	@kubectl kustomize k8s/vm-apps/identity > /dev/null && echo "  identity     renders"
	@kubectl kustomize k8s/vm-apps/harbourline > /dev/null && echo "  harbourline  renders"
	@for r in api reports deck web; do helm template $$r helm/harbourline -f helm/harbourline/values.yaml \
	    -f helm/harbourline/values-$$r.yaml -f helm/harbourline/values-vm.yaml > /dev/null && echo "  $$r renders"; done
	@for r in api reports; do helm template $$r helm/harbourline -f helm/harbourline/values.yaml -f helm/harbourline/values-$$r.yaml \
	    -f helm/harbourline/values-vm.yaml -f helm/harbourline/values-vm-db.yaml | grep -A1 'name: DB_HOST'; done
	@helm template api helm/harbourline -f helm/harbourline/values.yaml -f helm/harbourline/values-api.yaml \
	    -f helm/harbourline/values-vm.yaml | grep -A1 'name: OIDC_ISSUER'

floor-demo: ## Build the Floor app's Workers demo (cloudflare/floor-demo/dist) from web/ - then: cd cloudflare/floor-demo && npx wrangler deploy
	@bash cloudflare/floor-demo/build.sh
	@echo "  next: cd cloudflare/floor-demo && npx wrangler login (once) && npx wrangler deploy"

# Longhorn backups to S3 on the VM cluster (docs/longhorn-backups.md). These always
# name harbourline-vm: kind has no Longhorn, and CTX defaults to kind.
longhorn-s3-key: ## VM cluster: create Longhorn's S3 key, seal it, prove it (never displayed). FORCE=1 rotates
	@bash scripts/seal-longhorn-s3.sh

longhorn-backup-volumes: ## VM cluster: put Plimsoll's and Keycloak's Postgres volumes in the nightly backup group
	@kubectl --context harbourline-vm -n harbourline label pvc pgdata-harbourline-db-0 recurring-job.longhorn.io/source=enabled recurring-job-group.longhorn.io/plimsoll=enabled --overwrite
	@kubectl --context harbourline-vm -n identity label pvc data-keycloak-db-0 recurring-job.longhorn.io/source=enabled recurring-job-group.longhorn.io/plimsoll=enabled --overwrite
# Longhorn copies PVC labels onto its volumes a few seconds later. Wait for both
# (14 Dec: a backup started right after found 0 volumes and did nothing).
	@for i in $$(seq 1 30); do [ "$$(kubectl --context harbourline-vm -n longhorn-system get volumes.longhorn.io -l recurring-job-group.longhorn.io/plimsoll=enabled -o name | wc -l)" -ge 2 ] && break; sleep 2; done
	@kubectl --context harbourline-vm -n longhorn-system get volumes.longhorn.io -l recurring-job-group.longhorn.io/plimsoll=enabled \
	   -o custom-columns='VOLUME:.metadata.name,PVC:.status.kubernetesStatus.pvcName,ROBUSTNESS:.status.robustness'

longhorn-backup-now: ## VM cluster: run the backup job now - refuses while another backup run is active
	@running=$$(kubectl --context harbourline-vm -n longhorn-system get jobs \
	  -o jsonpath='{range .items[?(@.status.active)]}{.metadata.name}{"\n"}{end}' \
	  | grep -E '^plimsoll-(nightly-)?backup-' || true); \
	if [ -n "$$running" ]; then \
	  echo "  NOT started - a backup run is already active: $$running"; \
	  echo "  Two runs at once delete each other's snapshots (docs/longhorn-backups.md, 19 Dec)."; \
	  echo "  Wait for it: make longhorn-backup-status"; \
	  exit 1; \
	fi; \
	kubectl --context harbourline-vm -n longhorn-system create job --from=cronjob/plimsoll-nightly-backup plimsoll-backup-$$(date +%s); \
	echo "  started - watch: make longhorn-backup-status"

longhorn-backup-status: ## VM cluster: backup target, backups Longhorn knows, and what is in S3
	@kubectl --context harbourline-vm -n longhorn-system get backuptargets.longhorn.io -o custom-columns='TARGET:.metadata.name,URL:.spec.backupTargetURL,AVAILABLE:.status.available'
	@kubectl --context harbourline-vm -n longhorn-system get backups.longhorn.io -o custom-columns='BACKUP:.metadata.name,VOLUME:.status.volumeName,STATE:.status.state,SIZE:.status.size,AT:.status.backupCreatedAt' 2>/dev/null || true
	@aws s3 ls s3://harbourline-longhorn-backups-$$(aws sts get-caller-identity --query Account --output text)/ --recursive --summarize | tail -2

db-compare: ## VM cluster: is the new two-copy database the same as the live one? Read-only
	@bash scripts/db-compare.sh

db-freeze: ## VM cluster: old database read-only, then compare it with the new one (switchover step 1)
	@bash scripts/db-freeze.sh freeze

db-resync: ## VM cluster: bring the new database up to date with the frozen old one (if db-freeze says DIFFERENT)
	@bash scripts/db-resync.sh

db-unfreeze: ## VM cluster: old database accepts writes again (the way back)
	@bash scripts/db-freeze.sh unfreeze

assist-check: ## The assistant: is it up, and are its walls real (its own database only, no internet)
	@bash scripts/assist-check.sh

assist-key: ## The assistant's Claude API key: pasted at a hidden prompt, checked, sealed. Does not switch the AI on
	@bash scripts/assist-key.sh

assist-question-test: ## 22 questions to the real AI with known answers. Costs cents, stops at US$1
	@bash scripts/assist-question-test.sh

db-in-use: ## VM cluster: which database every Core and Insight pod really uses. Read-only
	@bash scripts/db-in-use.sh

db-failover-test: ## VM cluster: delete the primary database pod during writes; measure the gap and any lost write
	@bash scripts/db-failover-test.sh

ntfy-setup: ## VM cluster: private ntfy topic for alerts, sealed into k8s/vm-cluster (once; FORCE=1 = new topic)
	@bash scripts/ntfy-setup.sh

kps-upgrade: ## VM cluster: apply k8s/vm-cluster/kps-values.yaml to the kps Helm release (same chart version)
	@helm --kube-context harbourline-vm -n monitoring upgrade kps prometheus-community/kube-prometheus-stack \
	  --version 92.3.1 -f k8s/vm-cluster/kps-values.yaml --wait --timeout 10m
	@kubectl --context harbourline-vm -n monitoring get pods -l app.kubernetes.io/name=alertmanager

prod-audit: ## Production-readiness audit: replicas, PDB, spread, probes, resources, non-root, tags (CTX=...)
	@CTX=$(or $(CTX),harbourline-vm) python3 scripts/prod-audit.py

restore-drill: ## VM cluster: newest DB backup -> a NEW volume + PVC in ns restore-drill (live DB untouched). TARGET=plimsoll|keycloak
	@bash scripts/restore-drill.sh restore

restore-drill-verify: ## VM cluster: start Postgres on the restored copy; live vs restored fingerprint; backup age. TARGET=...
	@bash scripts/restore-drill.sh verify

restore-drill-clean: ## VM cluster: remove what the restore drill created for TARGET (default plimsoll)
	@bash scripts/restore-drill.sh clean

auth-audit: ## Core's callers by token verdict - all must be verified before enforce. SINCE=2h to widen
	@bash scripts/auth-audit.sh

keycloak-admin-password: ## Copy the Keycloak admin password to the Windows clipboard (never printed)
	@$(K) -n identity get secret keycloak-secrets -o jsonpath='{.data.ADMIN_PASSWORD}' \
	  | base64 -d | clip.exe && echo "admin password copied to the clipboard - paste it into the login form"

test-reports: ## Run the reports suite on CI's Python against a throwaway Postgres
	@docker rm -f plimsoll-test-db >/dev/null 2>&1 || true
	@docker network create plimsoll-test >/dev/null 2>&1 || true
	@docker run -d --rm --name plimsoll-test-db --network plimsoll-test \
	   -e POSTGRES_PASSWORD=postgres postgres:16-alpine >/dev/null
	@until docker exec plimsoll-test-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
	@docker run --rm --network plimsoll-test -v "$$PWD":/w -w /w/reports \
	   -e TEST_DB_HOST=plimsoll-test-db -e TEST_DB_PASSWORD=postgres \
	   python:3.12-slim sh -c \
	   "pip install -q --root-user-action=ignore --disable-pip-version-check -r requirements.txt -r requirements-dev.txt && python -m pytest -q"; \
	 rc=$$?; \
	 docker rm -f plimsoll-test-db >/dev/null 2>&1; \
	 docker network rm plimsoll-test >/dev/null 2>&1; \
	 exit $$rc
