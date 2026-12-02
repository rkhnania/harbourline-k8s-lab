-- Plimsoll WMS - migration 002: idempotency keys for the warehouse verbs.
--
-- One row per (key, method, path). status_code is NULL while the request is
-- running; afterwards it and response_body hold what was returned, so a retry
-- with the same key gets the same answer instead of a second movement. See
-- api/plimsoll/idempotency.py for the semantics.
CREATE TABLE idempotency_keys (
    key            text        NOT NULL,
    method         text        NOT NULL,
    path           text        NOT NULL,
    request_sha256 text        NOT NULL,
    status_code    integer     CHECK (status_code BETWEEN 100 AND 599),
    response_body  jsonb,
    created_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (key, method, path)
);

-- Expiry sweeps (24 h) scan by age.
CREATE INDEX idempotency_keys_created_at ON idempotency_keys (created_at);
