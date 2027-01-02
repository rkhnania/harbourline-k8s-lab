"""The figures. The AI repeats these, so they have to be right."""
import inspect

import pytest

import lookups
from conftest import MANAGER, OPERATOR, SUPERVISOR, Warehouse


def facts(name, r=None, roles=MANAGER, **args):
    return lookups.run(name, args, r or Warehouse(), roles)["facts"]


def test_pick_faces_counts_low_empty_and_refillable():
    f = facts("pick_faces")
    assert [x["location"] for x in f["faces"]] == ["B-01-03", "B-01-01", "B-02-01", "B-01-02"]  # emptiest first; B-02-02 never used
    assert (f["face_count"], f["empty_count"], f["quarter_full_or_less_count"], f["of_those_refillable_from_bulk_count"]) == (4, 1, 3, 2)
    assert f["faces"][1] == {"location": "B-01-01", "sku": "HL-PAL-0001", "held": 36, "capacity": 200, "percent_full": 18, "available_in_bulk": 240, "also_in_receiving_or_despatch": []}


def test_stock_left_in_despatch_is_pointed_out():
    w = Warehouse()
    w.extra = [{"sku": "HL-STR-0005", "location": "DISP-01", "zone": "DISP", "qty": 90}]
    face = next(x for x in facts("pick_faces", w)["faces"] if x["location"] == "B-02-01")
    assert (face["available_in_bulk"], face["also_in_receiving_or_despatch"]) == (0, [{"location": "DISP-01", "units": 90}])


def test_item_stock_takes_open_orders_into_account():
    f = facts("item_stock", sku="HL-CRT-0002")
    assert (f["on_hand"], f["location_count"], f["needed_by_open_orders"], f["left_after_open_orders"]) == (720, 2, 80, 640)
    assert f["open_orders_needing_it"] == [{"order": "ORD-7001", "customer": "Austral Distribution", "units": 80}]


def test_order_says_where_it_runs_short():
    lines = {x["sku"]: x for x in facts("order", order_id="ORD-7001")["lines"]}
    assert (lines["HL-PAL-0001"]["short_on_pick_faces_by"], lines["HL-PAL-0001"]["short_in_total_by"]) == (12, 0)
    assert lines["HL-CRT-0002"]["short_on_pick_faces_by"] == 0


def test_the_rest_of_the_figures():
    assert facts("open_orders")["open_count"] == 1 and facts("open_orders")["open_orders"][0]["created"] == "3 hours ago"
    assert (facts("loads")["due_count"], facts("loads")["units_outstanding_total"]) == (1, 260)
    pick = next(z for z in facts("space")["zones"] if z["zone"] == "PICK")
    assert (pick["locations"], pick["in_use"], pick["empty"], pick["units_held"]) == (5, 3, 2, 204)
    assert facts("location", code="B-01-01")["room"] == 164
    assert facts("find_item", text="pallet wrap")["items"][0]["on_hand"] == 276
    assert facts("activity", days=7)["totals"]["received"] == 70
    assert facts("stock_check")["in_balance"] is True


@pytest.mark.parametrize("when, said", [("Thu, 24 Dec 2026 04:00:00 GMT", "just now"), ("Thu, 24 Dec 2026 03:59:00 GMT", "1 minute ago"), ("Thu, 24 Dec 2026 02:30:00 GMT", "1 hour ago"),
                                        ("Fri, 18 Dec 2026 01:00:00 GMT", "6 days ago"), ("Thu, 24 Dec 2026 04:05:00 GMT", "just now")])
def test_how_long_ago_is_said_in_words(when, said):
    assert lookups._ago(when, Warehouse().now) == said


def test_unknown_things_are_not_found_rather_than_empty():
    assert facts("item_stock", sku="HL-XXX-9999")["found"] is False
    assert facts("location", code="Z-99")["found"] is False
    assert facts("order", order_id="ORD-1")["found"] is False


def test_a_long_list_says_it_is_cut(monkeypatch):
    monkeypatch.setattr(lookups, "MAX_ROWS", 2)
    f = facts("pick_faces")
    assert (len(f["faces"]), f["face_count"], f["rows_not_shown"]) == (2, 4, 2)


@pytest.mark.parametrize("roles, hidden", [(OPERATOR, {"activity", "stock_check", "work_by_person"}), (SUPERVISOR, {"work_by_person"}), (MANAGER, set())])
def test_a_lookup_above_the_role_is_not_offered_and_not_run(roles, hidden):
    assert set(lookups.LOOKUPS) - {t["name"] for t in lookups.tools_for(roles)} == hidden
    for name in hidden:
        with pytest.raises(lookups.NotAllowed):
            lookups.run(name, {}, Warehouse(), roles)


def test_insight_has_the_last_word_on_who_sees_people():
    with pytest.raises(lookups.NotAllowed):
        facts("work_by_person", Warehouse(manager=False))


@pytest.mark.parametrize("name, args", [
    ("nope", {}), ("item_stock", {}), ("item_stock", {"sku": 5}), ("item_stock", {"sku": "x" * 81}), ("item_stock", {"sku": ""}),
    ("item_stock", {"sku": "A", "extra": 1}), ("space", {"zone": "ROOF"}), ("activity", {"days": 5000}), ("activity", {"days": True}), ("pick_faces", "text")])
def test_arguments_from_the_ai_are_checked(name, args):
    with pytest.raises(lookups.LookupFailed):
        lookups.run(name, args, Warehouse(), MANAGER)


def test_nothing_here_can_write():
    """The only way out is Reader._get, which can only GET."""
    source = inspect.getsource(lookups)
    assert source.count("urlopen(") == 1 and "method=" not in source and "data=" not in source
    r = lookups.Reader("t", "http://core", "http://insight")
    assert [n for n, _ in inspect.getmembers(r, callable) if not n.startswith("__")] == ["_get", "core", "insight"]


def test_an_order_id_cannot_reach_another_address():
    r = Warehouse()
    facts("order", r, order_id="../skus?x=1")
    assert r.asked == ["/orders/..%2Fskus%3Fx%3D1"]


def test_dates_are_days_at_the_warehouse_and_late_is_worked_out_here():
    w = Warehouse()
    f = facts("open_orders", w)
    assert (f["late_count"], f["no_send_by_date_count"], f["open_orders"][0]["send_by"], f["open_orders"][0]["late"]) == (0, 1, "no date was entered", False)
    w.due_on, w.expected_on = "2026-12-22", "2026-12-29"
    late, load = facts("open_orders", w), facts("loads", w)["loads_not_fully_received"][0]
    assert (late["late_count"], late["open_orders"][0]["send_by"]) == (1, "Tuesday 22 December 2026, 2 days ago")
    assert facts("order", w, order_id="ORD-7001")["late"] is True
    assert lookups.run("open_orders", {}, w, MANAGER)["table"]["rows"][0][3] == "Tue 22 Dec"
    assert (load["expected_on"], load["overdue"]) == ("Tuesday 29 December 2026, in 5 days", False)


@pytest.mark.parametrize("due_on, late", [("2026-12-23", True), ("2026-12-24", False), ("2026-12-26", False)])
def test_late_means_the_day_is_over(due_on, late):
    w = Warehouse()
    w.due_on = w.expected_on = due_on
    assert facts("open_orders", w)["open_orders"][0]["late"] is late
    assert facts("order", w, order_id="ORD-7001")["late"] is late
    assert facts("loads", w)["loads_not_fully_received"][0]["overdue"] is False   # part received: it has arrived
    core = w.core
    w.core = lambda path, **q: [{**x, "received": 0} for x in core(path, **q)] if path == "/receipts" else core(path, **q)
    assert facts("loads", w)["loads_not_fully_received"][0]["overdue"] is late


@pytest.mark.parametrize("iso, said", [("2026-12-24", "today"), ("2026-12-25", "tomorrow"), ("2026-12-23", "1 day ago")])
def test_the_day_turns_over_at_midnight_in_sydney(iso, said):
    from datetime import datetime, timezone
    just_after = datetime(2026, 12, 23, 13, 30, tzinfo=timezone.utc)   # 00:30 on the 24th in Sydney
    assert lookups._day(iso, just_after)[0].endswith(said)


def test_a_cancelled_order_or_delivery_is_not_work():
    # ORD-7003 (500 units, long past its date) and RCV-5003 (900) were cancelled.
    assert facts("open_orders")["open_count"] == 1 and facts("open_orders")["late_count"] == 0
    assert facts("loads")["units_outstanding_total"] == 260
    assert facts("item_stock", sku="HL-CRT-0002")["needed_by_open_orders"] == 80
    o = facts("order", order_id="ORD-7003")
    assert (o["status"], o["late"], o["units_still_to_pick_total"]) == ("CANCELLED", False, 0)


def test_corrections_waiting_without_anyones_name():
    f = facts("corrections")
    assert f["waiting_count"] == 1
    assert f["waiting_for_approval"][0] == {"location": "B-02-01", "sku": "HL-STR-0005", "plimsoll_says": 48, "counted": 41, "difference": 7, "fewer_or_more": "fewer",
                                            "what_happened": "damaged", "reported": "2 hours ago", "needs_a_second_supervisor": False}
    assert "mlee" not in str(f)
