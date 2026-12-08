-- 004: a pick face holds one SKU (8 Dec 2026).
--
-- WHY. A picker walks to a face expecting one product; two on one face is how
-- the wrong item ships. On 5 Dec, clearing an overfilled face put cartons on
-- B-02-01 beside the strapping already there - nothing refused it. The Portal
-- learned the rule on 8 Dec (11a2a86); this makes it true for every writer.
--
-- WHICH SKU A FACE IS FOR: whatever is there. An empty face takes the first
-- SKU that arrives; while it holds stock, any OTHER SKU is refused. No
-- slotting master data yet - assigning faces to SKUs explicitly is the later,
-- fuller version of this rule.
--
-- SAME SHAPE AS 003: only increases are checked, so a face that is already
-- mixed (from before this rule) can still be emptied - but nothing may be
-- added to it, of either SKU, until it holds one. The location row is locked
-- first, so two writers bringing different SKUs to an empty face take turns
-- and the second is refused - the race a picker would otherwise discover.
--
-- THE REFUSAL. SQLSTATE 23514, constraint pick_face_one_sku, DETAIL JSON
-- (location, holds, sku) for Core's 409 body.
--
-- ALSO FIXES 003'S LOCK (found writing this one's race test). 003 locked the
-- location with FOR UPDATE. When two writers INSERT new stock rows at one
-- location at the same moment, each already holds FOR KEY SHARE on that
-- location row - the foreign-key check takes it - and FOR UPDATE conflicts
-- with KEY SHARE: each waits for the other, Postgres detects a deadlock and
-- cancels one, and Core answers 500 instead of a clean 409. FOR NO KEY UPDATE
-- does not conflict with KEY SHARE but does conflict with itself, so writers
-- still take turns and the second still sees the first's stock. 003 cannot be
-- edited (the runner refuses changed history), so its function is replaced
-- here with only that word changed.
CREATE OR REPLACE FUNCTION enforce_pick_face_one_sku() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    added integer := NEW.qty - CASE WHEN TG_OP = 'UPDATE' AND OLD.location = NEW.location AND OLD.sku = NEW.sku
                                    THEN OLD.qty ELSE 0 END;
    loc_zone text;
    other    text;
BEGIN
    IF added <= 0 THEN
        RETURN NEW;
    END IF;
    SELECT zone INTO loc_zone FROM locations WHERE code = NEW.location FOR NO KEY UPDATE;
    IF loc_zone IS DISTINCT FROM 'PICK' THEN
        RETURN NEW;
    END IF;
    SELECT sku INTO other FROM stock
     WHERE location = NEW.location AND sku <> NEW.sku AND qty > 0
     ORDER BY qty DESC LIMIT 1;
    IF other IS NOT NULL THEN
        RAISE EXCEPTION 'pick face % holds %; % cannot go there', NEW.location, other, NEW.sku
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'pick_face_one_sku',
                  DETAIL = json_build_object('location', NEW.location, 'holds', other, 'sku', NEW.sku)::text;
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS stock_pick_face_one_sku ON stock;
CREATE TRIGGER stock_pick_face_one_sku
    AFTER INSERT OR UPDATE OF qty, location, sku ON stock
    FOR EACH ROW EXECUTE FUNCTION enforce_pick_face_one_sku();

-- 003's capacity rule, identical but for the lock mode (see above).
CREATE OR REPLACE FUNCTION enforce_location_capacity() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    added integer := NEW.qty - CASE WHEN TG_OP = 'UPDATE' AND OLD.location = NEW.location THEN OLD.qty ELSE 0 END;
    cap   integer;
    held  bigint;
BEGIN
    IF added <= 0 THEN
        RETURN NEW;
    END IF;
    SELECT capacity INTO cap FROM locations WHERE code = NEW.location FOR NO KEY UPDATE;
    SELECT coalesce(sum(qty), 0) INTO held FROM stock WHERE location = NEW.location;
    IF held > cap THEN
        RAISE EXCEPTION 'location % is full: % held of % capacity', NEW.location, held - added, cap
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'location_capacity',
                  DETAIL = json_build_object(
                      'location', NEW.location, 'capacity', cap, 'held', held - added,
                      'free', greatest(cap - (held - added), 0), 'requested', added)::text;
    END IF;
    RETURN NEW;
END
$$;
