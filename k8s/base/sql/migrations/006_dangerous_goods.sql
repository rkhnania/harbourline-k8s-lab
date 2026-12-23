-- 006: dangerous goods go in a bay for their class, and nothing else does
-- (23 Dec 2026).
--
-- WHY. skus.hazard_class has existed since the first schema, "because
-- segregation rules are the most common reason a putaway is rejected in a real
-- WMS" - and nothing rejected one. The Portal and Floor SUGGESTED a safe bay;
-- Core accepted any. The lab's own lithium cells sat in ordinary bulk. Like
-- every other invariant here, the rule belongs in the database, so it holds
-- whichever service, script or hotfix does the write.
--
-- THE RULE, both ways round:
--   1. Dangerous goods may be stored only in a bay marked for their class.
--   2. A marked bay takes only that class: no ordinary stock, no other class.
-- Receiving and despatch lanes are exempt. Goods pass through them on the way
-- in and out; refusing them there would mean refusing the delivery.
--
-- ONE CLASS PER BAY (Ramsin, 23 Dec): DG-01 class 9, DG-02 class 3.
--
-- WHY THE BAYS ARE ZONE 'BULK', NOT A NEW ZONE. Dangerous goods are good,
-- sellable stock: picking must find them, and it allocates from PICK and BULK.
-- What makes these bays special is what they ACCEPT, so that is its own column
-- - and a dangerous-goods pick face, if there is ever one, is a PICK location
-- with dg_class set, with no change here. (QC, returns and quarantine are the
-- opposite case - stock that must NOT be picked - and still wait for stock
-- status.)
--
-- UN NUMBER, THEN CLASS. hazard_class holds the UN number (UN3480), which says
-- what the goods are; the class (9) says what they may stand beside. The table
-- below maps one to the other. A SKU whose UN number is not listed is refused
-- everywhere but the lanes: unknown is not the same as safe.
--
-- ONLY INCREASES ARE CHECKED, as in 003 and 004: goods already in the wrong
-- place can always be moved out, and nothing can be added to them. This
-- migration moves no stock. Rows here cannot move a pallet - an operator does
-- that, and the ledger records it. The Portal lists what needs moving.
--
-- THE REFUSAL. SQLSTATE 23514, constraint dangerous_goods, DETAIL JSON for
-- Core's 409: location, sku, un, sku_class, bay_class, and the bays that would
-- accept it, so a scanner can say where to go instead of just "no".

CREATE TABLE un_numbers (
    un       text PRIMARY KEY CHECK (un ~ '^UN[0-9]{4}$'),
    dg_class text NOT NULL CHECK (dg_class ~ '^[1-9](\.[1-6])?$'),
    name     text NOT NULL
);

INSERT INTO un_numbers VALUES
  ('UN3480', '9', 'Lithium ion batteries'),
  ('UN1268', '3', 'Petroleum products, n.o.s.');

ALTER TABLE locations
    ADD COLUMN dg_class text CHECK (dg_class ~ '^[1-9](\.[1-6])?$');
COMMENT ON COLUMN locations.dg_class IS
    'The one dangerous goods class this bay accepts; NULL = ordinary stock only';

INSERT INTO locations (code, zone, capacity, full_code, warehouse, area, location_type, dg_class)
SELECT v.code, 'BULK', t.capacity_units, v.code, 'WH01', 'DG', t.code, v.dg_class
FROM (VALUES ('WH01-DG-01', '9'), ('WH01-DG-02', '3')) AS v(code, dg_class)
JOIN location_types t ON t.code = 'DG_BAY';

UPDATE areas SET restrictions = 'segregated; one class per bay' WHERE code = 'DG';
UPDATE location_types SET notes = 'segregated; one dangerous goods class per bay' WHERE code = 'DG_BAY';

CREATE FUNCTION enforce_dangerous_goods() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    added     integer := NEW.qty - CASE WHEN TG_OP = 'UPDATE' AND OLD.location = NEW.location AND OLD.sku = NEW.sku
                                        THEN OLD.qty ELSE 0 END;
    loc_zone  text;
    bay_class text;
    un_no     text;
    sku_class text;
    msg       text;
BEGIN
    IF added <= 0 THEN
        RETURN NEW;
    END IF;
    SELECT zone, dg_class INTO loc_zone, bay_class FROM locations WHERE code = NEW.location;
    IF loc_zone IN ('RECV', 'DISP') THEN
        RETURN NEW;
    END IF;
    SELECT s.hazard_class, u.dg_class INTO un_no, sku_class
      FROM skus s LEFT JOIN un_numbers u ON u.un = s.hazard_class WHERE s.sku = NEW.sku;
    IF un_no IS NULL AND bay_class IS NULL THEN
        RETURN NEW;                                       -- ordinary goods, ordinary bay
    END IF;
    IF un_no IS NOT NULL AND sku_class = bay_class THEN
        RETURN NEW;                                       -- right class, right bay
    END IF;
    msg := CASE
        WHEN un_no IS NULL THEN format('%s takes class %s dangerous goods only', NEW.location, bay_class)
        WHEN sku_class IS NULL THEN format('%s is dangerous goods (%s) with no class on file', NEW.sku, un_no)
        WHEN bay_class IS NULL THEN format('%s is class %s dangerous goods; %s is an ordinary bay', NEW.sku, sku_class, NEW.location)
        ELSE format('%s is class %s; %s takes class %s only', NEW.sku, sku_class, NEW.location, bay_class) END;
    RAISE EXCEPTION '%', msg
        USING ERRCODE = 'check_violation',
              CONSTRAINT = 'dangerous_goods',
              DETAIL = json_build_object(
                  'location', NEW.location, 'sku', NEW.sku, 'un', un_no,
                  'sku_class', sku_class, 'bay_class', bay_class, 'message', msg,
                  'accepts', (SELECT coalesce(json_agg(code ORDER BY code), '[]'::json)
                                FROM locations WHERE dg_class = sku_class))::text;
END
$$;

CREATE TRIGGER stock_dangerous_goods
    AFTER INSERT OR UPDATE OF qty, location, sku ON stock
    FOR EACH ROW EXECUTE FUNCTION enforce_dangerous_goods();
