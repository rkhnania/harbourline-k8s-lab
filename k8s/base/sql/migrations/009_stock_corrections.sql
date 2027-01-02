-- 009: a wrong stock figure can be corrected, with approval (2 Jan 2027).
--
-- WHY. The audit could say that stock and ledger disagree, and a person could
-- see that a shelf and Plimsoll disagree, and nobody could put either right.
--
-- A CORRECTION IS A REPORT FIRST. Anyone on the floor says what they counted
-- and why. Nothing moves. A supervisor approves it, and in that transaction the
-- balance, the ledger (reason ADJUST) and this row change together.
--
-- IT HOLDS A DIFFERENCE, NOT A NEW FIGURE. Work goes on while it waits: if 20
-- are picked before "12 fewer" is approved, 12 come off what is there then.
-- Writing the old count back would undo those picks.
--
-- A BIG ONE NEEDS A SECOND PERSON (Ramsin, 30 Dec). From skus.second_from
-- units, the person who reported it cannot approve it. What was corrected for
-- the same product that day counts too, or 60 missing could go through as 30
-- and 30. Core works that out and sets needs_second; the rule that the two
-- names then differ is here, so it holds for whatever writes to the database.

ALTER TABLE skus
    ADD COLUMN second_from integer NOT NULL DEFAULT 50 CHECK (second_from BETWEEN 1 AND 100000);
COMMENT ON COLUMN skus.second_from IS
    'A stock correction of this many units or more, in a day, needs a second supervisor';

CREATE SEQUENCE correction_numbers;

CREATE TABLE corrections (
    id           text        PRIMARY KEY DEFAULT 'COR-' || nextval('correction_numbers'),
    sku          text        NOT NULL REFERENCES skus(sku),
    location     text        NOT NULL REFERENCES locations(code),
    said         integer     NOT NULL CHECK (said >= 0),       -- what Plimsoll had at the time
    counted      integer     NOT NULL CHECK (counted BETWEEN 0 AND 1000000),
    diff         integer     GENERATED ALWAYS AS (counted - said) STORED,
    reason       text        NOT NULL CHECK (reason IN ('DAMAGED', 'MISSING', 'FOUND', 'MISCOUNT', 'OTHER')),
    note         text,
    reported_by  text        NOT NULL,
    reported_at  timestamptz NOT NULL DEFAULT now(),
    needs_second boolean     NOT NULL DEFAULT false,
    status       text        NOT NULL DEFAULT 'WAITING' CHECK (status IN ('WAITING', 'APPROVED', 'REFUSED')),
    decided_by   text,
    decided_at   timestamptz,
    decide_why   text,
    was          integer,                                       -- the balance just before, and just after
    now          integer     CHECK (now >= 0),
    movement_id  bigint      UNIQUE REFERENCES movements(id),
    CONSTRAINT correction_changes_something CHECK (counted <> said),
    CONSTRAINT correction_other_needs_a_note CHECK (reason <> 'OTHER' OR note IS NOT NULL),
    CONSTRAINT correction_decided_has_a_name CHECK
        ((status = 'WAITING') = (decided_by IS NULL) AND (status = 'WAITING') = (decided_at IS NULL)),
    CONSTRAINT correction_approved_moved_stock CHECK
        ((status = 'APPROVED') = (movement_id IS NOT NULL AND was IS NOT NULL AND now IS NOT NULL)),
    CONSTRAINT correction_adds_up CHECK (now IS NULL OR now = was + (counted - said)),
    CONSTRAINT correction_needs_a_second_person CHECK
        (NOT (status = 'APPROVED' AND needs_second AND decided_by = reported_by))
);
-- One open question per product in a bay: two would both be measured from the
-- same wrong figure, and approving both would correct it twice.
CREATE UNIQUE INDEX corrections_one_waiting ON corrections (sku, location) WHERE status = 'WAITING';
CREATE INDEX corrections_by_product ON corrections (sku, decided_at) WHERE status = 'APPROVED';

CREATE FUNCTION decided_correction_is_final() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% was decided; that is final', OLD.id
        USING ERRCODE = 'check_violation', CONSTRAINT = 'correction_is_final';
END
$$;
CREATE TRIGGER corrections_final BEFORE UPDATE OR DELETE ON corrections
    FOR EACH ROW WHEN (OLD.status <> 'WAITING')
    EXECUTE FUNCTION decided_correction_is_final();
