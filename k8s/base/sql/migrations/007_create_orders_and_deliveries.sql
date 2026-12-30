-- 007: orders and deliveries can be created (30 Dec 2026).
--
-- WHY. Until now every order and expected delivery came from seed.sql: one of
-- each. Once those were worked there was nothing left to do and no way to add
-- more. Core gains POST /orders and POST /receipts; this is what they need.
--
-- NUMBERS COME FROM THE DATABASE. A sequence gives each order and delivery the
-- next number, so two people creating at once can never get the same one. It
-- starts after the highest number in use, and never below the seed's own
-- (7001, 5001): on a new cluster this runs BEFORE the seed inserts those.
-- A creation that fails leaves a gap. Gaps are harmless; duplicates are not.
--
-- DATES ARE DATES, not times: "send by the 6th" has no hour. They are optional,
-- and empty for everything created before today.
--
-- WHO CREATED IT is kept on the document. The ledger records stock movements,
-- and creating an order moves nothing, so the ledger is not the place.

CREATE SEQUENCE order_numbers;
SELECT setval('order_numbers', greatest(7001, coalesce(max(substring(id FROM '^ORD-([0-9]{1,9})$')::int), 0))) FROM orders;

CREATE SEQUENCE receipt_numbers;
SELECT setval('receipt_numbers', greatest(5001, coalesce(max(substring(id FROM '^RCV-([0-9]{1,9})$')::int), 0))) FROM receipts;

ALTER TABLE orders
    ALTER COLUMN id SET DEFAULT 'ORD-' || nextval('order_numbers'),
    ADD COLUMN due_on     date CHECK (due_on BETWEEN '2020-01-01' AND '2099-12-31'),
    ADD COLUMN created_by text;

-- created_at stays empty for older deliveries: nobody recorded it, and today's
-- date would be a guess that looks like a fact.
ALTER TABLE receipts
    ALTER COLUMN id SET DEFAULT 'RCV-' || nextval('receipt_numbers'),
    ADD COLUMN expected_on date CHECK (expected_on BETWEEN '2020-01-01' AND '2099-12-31'),
    ADD COLUMN created_by  text,
    ADD COLUMN created_at  timestamptz;
ALTER TABLE receipts ALTER COLUMN created_at SET DEFAULT now();
