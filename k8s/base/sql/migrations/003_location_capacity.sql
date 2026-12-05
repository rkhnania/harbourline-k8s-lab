-- 003: a location never holds more than its capacity (5 Dec 2026).
--
-- WHY. locations.capacity existed from the start and nothing enforced it. On
-- 5 Dec the live Portal showed the pick faces holding 688 units against a
-- capacity of 600: putaway and receipt wrote whatever they were asked to.
-- Like every other invariant in this schema, the rule belongs in the
-- database, so it holds whichever service, script or hotfix does the write.
--
-- WHY A TRIGGER, NOT A CHECK. A CHECK sees one row; capacity is a limit on
-- the SUM of every stock row at a location.
--
-- WHY IT LOCKS THE LOCATION ROW. Two scanners putting stock into the same
-- face at the same moment would each see the other's units missing and both
-- pass. SELECT ... FOR UPDATE on the location makes writers to one location
-- take turns; under READ COMMITTED the sum that follows then includes the
-- other writer's committed units. Different locations never wait on each other.
--
-- ONLY INCREASES ARE CHECKED. A location that is already over capacity must
-- still be allowed to shrink - otherwise the stock that overfilled it could
-- never be moved back out. So existing overfill is left as it is, visible in
-- the Portal, and nothing can add to it.
--
-- THE REFUSAL. SQLSTATE 23514 (check_violation) and constraint name
-- location_capacity, so Core's existing handler answers 409 and names it; the
-- DETAIL is JSON (location, capacity, held, free, requested) that Core adds
-- to the body, so a scanner can say "room for 12" instead of just "no".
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
    SELECT capacity INTO cap FROM locations WHERE code = NEW.location FOR UPDATE;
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

DROP TRIGGER IF EXISTS stock_location_capacity ON stock;
CREATE TRIGGER stock_location_capacity
    AFTER INSERT OR UPDATE OF qty, location ON stock
    FOR EACH ROW EXECUTE FUNCTION enforce_location_capacity();
