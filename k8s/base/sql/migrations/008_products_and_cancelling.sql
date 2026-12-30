-- 008: products can be added and edited, and work nobody has started can be
-- cancelled (30 Dec 2026).
--
-- PRODUCTS. The five SKUs came from seed.sql. Core gains POST /skus and
-- POST /skus/<sku>. A code never changes: labels, orders and the ledger use it.
--
-- DANGEROUS GOODS ARE FIXED WHILE THERE IS STOCK. Migration 006 checks a bay
-- when goods are put into it. Marking a SKU as dangerous afterwards would leave
-- it standing in an ordinary bay with nothing having refused it. So the marking
-- can change only when none is in the building, lanes included.
--
-- CANCELLING. An order nobody has picked from, or a delivery nobody has
-- received from, can be cancelled. The row stays, with who, when and why: a
-- number that vanished would look like a fault. Once stock has moved, it can't
-- be cancelled, because the stock would be left with no order to belong to.
-- CANCELLED is final. These rules are here, not only in Core, so they hold for
-- whatever writes to the database.

ALTER TABLE skus
    ADD COLUMN created_at timestamptz,          -- empty for the seeded ones: nobody recorded it
    ADD COLUMN created_by text,
    ADD COLUMN updated_at timestamptz,
    ADD COLUMN updated_by text;
ALTER TABLE skus ALTER COLUMN created_at SET DEFAULT now();

CREATE FUNCTION fix_dangerous_goods_with_stock() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    held integer;
BEGIN
    SELECT coalesce(sum(qty), 0) INTO held FROM stock WHERE sku = NEW.sku;
    IF held > 0 THEN
        RAISE EXCEPTION '% units of % are in the warehouse; its dangerous goods marking can change only when there are none', held, NEW.sku
            USING ERRCODE = 'check_violation', CONSTRAINT = 'dangerous_goods_in_stock',
                  DETAIL = json_build_object('sku', NEW.sku, 'held', held)::text;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER skus_dangerous_goods_with_stock
    BEFORE UPDATE OF hazard_class ON skus
    FOR EACH ROW WHEN (OLD.hazard_class IS DISTINCT FROM NEW.hazard_class)
    EXECUTE FUNCTION fix_dangerous_goods_with_stock();

ALTER TABLE orders   DROP CONSTRAINT orders_status_check;
ALTER TABLE receipts DROP CONSTRAINT receipts_status_check;
ALTER TABLE orders
    ADD CONSTRAINT orders_status_check CHECK (status IN ('NEW', 'PICKING', 'PICKED', 'DISPATCHED', 'CANCELLED')),
    ADD COLUMN cancelled_at timestamptz,
    ADD COLUMN cancelled_by text,
    ADD COLUMN cancel_why   text,
    ADD CONSTRAINT orders_cancelled_has_a_name CHECK
        ((status = 'CANCELLED') = (cancelled_at IS NOT NULL) AND (status = 'CANCELLED') = (cancelled_by IS NOT NULL));
ALTER TABLE receipts
    ADD CONSTRAINT receipts_status_check CHECK (status IN ('EXPECTED', 'ARRIVED', 'CLOSED', 'CANCELLED')),
    ADD COLUMN cancelled_at timestamptz,
    ADD COLUMN cancelled_by text,
    ADD COLUMN cancel_why   text,
    ADD CONSTRAINT receipts_cancelled_has_a_name CHECK
        ((status = 'CANCELLED') = (cancelled_at IS NOT NULL) AND (status = 'CANCELLED') = (cancelled_by IS NOT NULL));

-- One function for both documents; the lines table and its column differ.
CREATE FUNCTION enforce_cancelling() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    started boolean;
BEGIN
    IF OLD.status = 'CANCELLED' THEN
        RAISE EXCEPTION '% was cancelled; that is final', OLD.id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'cancelled_is_final';
    END IF;
    IF TG_TABLE_NAME = 'orders' THEN
        SELECT EXISTS (SELECT 1 FROM order_lines WHERE order_id = OLD.id AND qty_picked > 0) INTO started;
    ELSE
        SELECT EXISTS (SELECT 1 FROM receipt_lines WHERE receipt_id = OLD.id AND qty_received > 0) INTO started;
    END IF;
    IF started THEN
        RAISE EXCEPTION '% has been started and cannot be cancelled', OLD.id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'cancel_only_unstarted';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER orders_cancelling BEFORE UPDATE OF status ON orders
    FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status AND 'CANCELLED' IN (OLD.status, NEW.status))
    EXECUTE FUNCTION enforce_cancelling();
CREATE TRIGGER receipts_cancelling BEFORE UPDATE OF status ON receipts
    FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status AND 'CANCELLED' IN (OLD.status, NEW.status))
    EXECUTE FUNCTION enforce_cancelling();

-- And nothing is picked for, or received against, a cancelled one. UPDATE only:
-- the seed runs on every sync, and its INSERT .. ON CONFLICT DO NOTHING would
-- fire an INSERT trigger for lines that already exist - and fail the sync if
-- someone had cancelled one of the seed's own documents.
CREATE FUNCTION no_work_on_cancelled() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    doc text;
BEGIN
    IF TG_TABLE_NAME = 'order_lines' THEN
        SELECT id INTO doc FROM orders WHERE id = NEW.order_id AND status = 'CANCELLED';
    ELSE
        SELECT id INTO doc FROM receipts WHERE id = NEW.receipt_id AND status = 'CANCELLED';
    END IF;
    IF doc IS NOT NULL THEN
        RAISE EXCEPTION '% was cancelled; that is final', doc
            USING ERRCODE = 'check_violation', CONSTRAINT = 'cancelled_is_final';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER order_lines_not_cancelled BEFORE UPDATE ON order_lines
    FOR EACH ROW EXECUTE FUNCTION no_work_on_cancelled();
CREATE TRIGGER receipt_lines_not_cancelled BEFORE UPDATE ON receipt_lines
    FOR EACH ROW EXECUTE FUNCTION no_work_on_cancelled();
