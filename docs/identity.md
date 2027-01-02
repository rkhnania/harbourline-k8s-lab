# Identity — who is calling Plimsoll

Roadmap R0.4, built 3 Dec 2026. Every call to Plimsoll Core and Insight
carries a Keycloak access token, and both services refuse one that does not.
The ledger records **who** moved stock from a verified token, never from a
name someone typed.

## The pieces

| Caller | How it signs in | Keycloak client | What the ledger records |
|---|---|---|---|
| Portal (a person) | Authorization code + PKCE (S256) in the browser | `plimsoll-portal` (public) | `user/<username>` |
| Deck (RF gateway pods) | Client credentials | `plimsoll-deck` (confidential, role `operator`) | `client/plimsoll-deck:deck/<pod>/<operator>` |
| Smoke test (post-deployment Job) | Client credentials | `plimsoll-smoke` (confidential, **no role**: read-only) | — (reads only) |
| `make auth-check` | Client credentials, as `plimsoll-deck` | — | — (reads only) |

Keycloak 26 runs in its own namespace, `identity`, with its own PostgreSQL
(`k8s/identity/`). The realm, its roles and all three clients are code:
`k8s/identity/realm/plimsoll-realm.json`, imported on first boot.

**Roles** are realm roles, composite downwards: `admin` ⊃ `manager` ⊃
`supervisor` ⊃ `operator`. The four warehouse verbs (receive, putaway, pick,
dispatch) need `operator`. Creating or cancelling an order or a delivery, and
adding or changing a product, need `supervisor`. Anyone with `operator` can
report a wrong stock figure; approving or refusing it needs `supervisor`, and a
big one a different person from whoever reported it (migration 009). `integration` is deliberately not composite: a
machine gets exactly what it is granted, never a human role.

**Reading by role** (since 24 Dec 2026). Everyone signed in can read stock,
locations, orders, loads and the ledger. How much each person moved
(`/reports/throughput`, `by_actor`) is for `manager` and above: Insight leaves
it out for everyone else, so it cannot be fetched around the Portal.

## What Core and Insight check

`api/plimsoll/auth.py` — Insight runs a byte-for-byte copy,
`reports/auth.py`, and a test fails the build if the two differ.

- signature: RS256, by a key from the realm's JWKS, fetched **in-cluster**
  (`keycloak.identity:8080`) and cached for five minutes
- issuer: the **public** URL, `http://keycloak.localtest.me/realms/plimsoll`.
  Keycloak writes its public hostname into every token, including ones fetched
  through the in-cluster Service, so Deck and the smoke test can use the
  internal URL and still pass
- audience: `plimsoll-api` — an audience mapper on each client puts it there,
  so a token minted for some other application is refused
- expiry, with 30 s of leeway for clock skew

Every response says what happened: `X-Plimsoll-Auth: none | verified |
invalid`. Core's access log records it too (`auth=`).

## Modes, and the way back

`AUTH_MODE` on Core (`helm/harbourline/values-api.yaml`) and Insight
(`values-reports.yaml`):

| Mode | Missing / bad token | Verb without its role |
|---|---|---|
| `off` | ignored | allowed |
| `observe` | served, logged | served, logged as "would be refused" |
| `enforce` (current) | **401** | **403** |

`/health`, `/v1/health` and `/v1/openapi.json` stay public in every mode:
probes must not depend on Keycloak being up.

**The rollout was two commits on purpose.** `1fac473` made every caller send a
token while refusing nothing; the smoke test's two identity checks and
`make auth-audit` then proved on live traffic that every machine caller was
`verified`. Only then did `4934521` switch to enforce. If enforce ever locks
someone out, the way back is one line — `AUTH_MODE: observe` — and a sync.

## Secrets: generated, never seen

`make oidc-clients` (`scripts/oidc-clients.sh`):

1. generates the Deck and smoke-test client secrets into shell variables
2. sets them in the **live** realm through `kcadm` inside the Keycloak pod —
   a realm that already exists is never re-imported
3. seals them twice, because a SealedSecret belongs to one namespace:
   - `k8s/identity/keycloak-client-secrets-sealedsecret.yaml` — Keycloak's
     environment, which fills the `${PLIMSOLL_DECK_SECRET}` placeholders in the
     realm file, so a **rebuilt** cluster agrees from its first boot
   - `k8s/base/oidc-clients-sealedsecret.yaml` — read by Deck and the smoke
     test

The values leave the shell only through pipes (`printf` is a builtin, so they
never appear in a process listing) and are never echoed or written unencrypted.
Re-running with `FORCE=1` rotates both; restart Deck afterwards, since pods
read secrets when they start.

## Deploy order

The `identity` Argo CD Application is sync wave **-3**, beside `harbourline`
and after the Sealed Secrets controller (-4). The smoke test (wave -1) signs in
before it checks anything, and in enforce mode nothing works without Keycloak,
so the weekly rebuild-from-nothing must bring Keycloak up first.

NetworkPolicies are default-deny both ways, so each flow to Keycloak is a pair:
`allow-api-to-keycloak-egress`, `allow-oidc-clients-to-keycloak-egress`
(Insight, Deck) and `allow-smoke-test-to-keycloak-egress` in `harbourline`;
`allow-to-keycloak` admits exactly those pods in `identity`.

## The Portal

Signed out, the Portal shows a sign-in screen and makes **no** API calls. A
401 mid-session (token revoked, Keycloak restarted) clears the tokens and
returns to that screen; signing in again lands on the view that was open.
Tokens live in `sessionStorage` and die with the tab.

`harbourline.localtest.me` is plain HTTP, which browsers do not treat as a
secure context, so `crypto.subtle` is unavailable. The PKCE challenge is
computed by a bundled SHA-256 (FIPS 180-4), checked against the NIST test
vectors by the Portal's UI tests.

## Commands

| Command | What it proves or does |
|---|---|
| `make keycloak-status` | Keycloak rolled out; the issuer browsers see |
| `make auth-check` | live: 200 with a token, 401 without, 401 with a tampered one |
| `make auth-audit` | Core's callers by verdict over the last 30 min (`SINCE=2h`) |
| `make keycloak-user KC_USER=… KC_ROLE=…` | a person, with one role; password typed at a hidden prompt |
| `make keycloak-admin-password` | the master-realm admin password, to the clipboard |
| `make oidc-clients` | machine-client secrets: set live, sealed for both namespaces |

## Known gaps

- **HTTP, not HTTPS.** Tokens cross the lab network in clear. Acceptable on
  `localtest.me`; the first thing to fix before Plimsoll leaves the laptop.
- **Deck operators are vouched for, not authenticated.** Keycloak verifies the
  gateway; the operator name after `LOGIN` is the gateway's word. Badge-scan
  login per operator is the follow-up.
- **Keycloak's root filesystem is writable** (it builds its Quarkus
  configuration at start). An optimised image, built once, removes the
  exception.
- **kind runs one Keycloak replica** with a local cache: a restart there is a
  short sign-in outage. The VM cluster runs **two** since 19 Dec 2026 - one per
  worker, a distributed cache (ispn, peers found through the database with
  jdbc-ping), rolling updates, a PDB and a NetworkPolicy door between them
  (`k8s/vm-apps/identity/keycloak-ha.yaml`, patch 6). The first rollout stuck
  a pod Pending: the spread rule counted old and new pods together, so the
  surge pod had no legal node on two workers - fixed with
  `matchLabelKeys: [pod-template-hash]` and `nodeTaintsPolicy: Honor`.
