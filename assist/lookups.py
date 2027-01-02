"""What the Assistant can look up. A fixed list; there is no free query.

Each lookup calls Core or Insight over HTTP WITH THE PERSON'S OWN TOKEN, so it
can never show anything they could not open themselves, and does its counting
here in code. The AI gets finished figures and explains them. It never adds,
divides or estimates: a number it would have to work out is a missing lookup.

A lookup returns facts (what the AI reads), and often a table (what the person
sees). The table is drawn from the facts by the Portal, not retyped by the AI.
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

MAX_ROWS = 40


class LookupFailed(Exception):
    """Core or Insight did not answer. The message is safe to show."""


class NotAllowed(LookupFailed):
    pass


class Reader:
    """GETs from Core and Insight as the signed-in person. Nothing here can
    send anything but a GET."""

    def __init__(self, token, core, insight, now=None):
        self._token, self._core, self._insight = token, core.rstrip("/"), insight.rstrip("/")
        self.now = now or datetime.now(timezone.utc)
        self._seen = {}

    def _get(self, base, path, **params):
        params = {k: v for k, v in params.items() if v is not None}
        url = f"{base}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
        if url not in self._seen:  # one question, one picture: never two answers for one URL
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token}"})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 - fixed in-cluster hosts
                    self._seen[url] = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    self._seen[url] = None
                elif e.code in (401, 403):
                    raise NotAllowed("Plimsoll did not allow this for your sign-in.") from e
                else:
                    raise LookupFailed("Plimsoll could not answer that lookup.") from e
            except (OSError, ValueError) as e:
                raise LookupFailed("Plimsoll could not be reached for that lookup.") from e
        return self._seen[url]

    def core(self, path, **params):
        return self._get(self._core, path, **params)

    def insight(self, path, **params):
        return self._get(self._insight, path, **params)


# ---------------------------------------------------------------- helpers
def _percent(part, whole):
    return round(part / whole * 100) if whole else 0


def _capped(rows):
    """Never let a long list be mistaken for all of it."""
    return rows[:MAX_ROWS], {"rows_total": len(rows), "rows_not_shown": max(0, len(rows) - MAX_ROWS)}


def _ago(rfc1123, now):
    """In words, worked out here: the AI would have to divide 151 hours by 24."""
    minutes = max(0, int((now - parsedate_to_datetime(rfc1123)).total_seconds() // 60))
    for size, unit in ((1440, "day"), (60, "hour"), (1, "minute")):
        if minutes >= size:
            n = minutes // size
            return f"{n} {unit}{'' if n == 1 else 's'} ago"
    return "just now"


SITE = ZoneInfo("Australia/Sydney")  # a date on an order is a day at the warehouse


def _day(iso, now):
    """A send-by or expected date in words, and how many days past it we are.
    (None, None) when nobody entered one."""
    if not iso:
        return None, None
    day = date.fromisoformat(iso)
    past = (now.astimezone(SITE).date() - day).days
    n = abs(past)
    when = "today" if not past else ("tomorrow" if past == -1 else f"in {n} days") if past < 0 else f"{n} day{'' if n == 1 else 's'} ago"
    return f"{day:%A} {day.day} {day:%B %Y}, {when}", past


def _short_day(iso):
    """For the table, where there is room for "Tue 29 Dec" and not for more."""
    return f"{date.fromisoformat(iso):%a} {date.fromisoformat(iso).day} {date.fromisoformat(iso):%b}" if iso else ""


def _held(lines):
    held = {}
    for x in lines:
        if x["qty"] > 0:
            held.setdefault(x["location"], []).append(x)
    return held


def _open_orders(r):
    return [o for o in r.core("/orders") if o["status"] not in ("DISPATCHED", "CANCELLED")]


def _still_to_pick(r):
    """Units each open order still needs, by item."""
    need = {}
    for o in _open_orders(r):
        for line in (r.core(f"/orders/{urllib.parse.quote(o['id'])}") or {}).get("lines", []):
            left = line["qty"] - line["qty_picked"]
            if left > 0:
                need.setdefault(line["sku"], []).append({"order": o["id"], "customer": o["customer"], "units": left})
    return need


def _table(columns, rows):
    return {"columns": columns, "rows": rows}


# ---------------------------------------------------------------- lookups
def find_item(r, text):
    words = text.lower().split()
    on_hand = {}
    for x in r.core("/stock")["lines"]:
        on_hand[x["sku"]] = on_hand.get(x["sku"], 0) + x["qty"]
    rows = [{"sku": s["sku"], "description": s["description"], "on_hand": on_hand.get(s["sku"], 0),
             "dangerous_goods_class": s["dg_class"]}
            for s in r.core("/skus")
            if all(w in f"{s['sku']} {s['description']}".lower() for w in words)]
    rows, more = _capped(rows)
    return {"items": rows, **more}, _table(["Item", "Description", "On hand"],
                                          [[x["sku"], x["description"], x["on_hand"]] for x in rows])


def item_stock(r, sku):
    item = next((s for s in r.core("/skus") if s["sku"] == sku), None)
    if item is None:
        return {"found": False, "sku": sku, "note": "No such item code. Use find_item."}, None
    lines = [x for x in r.core("/stock", sku=sku)["lines"] if x["qty"] > 0]
    need = _still_to_pick(r).get(sku, [])
    total, wanted = sum(x["qty"] for x in lines), sum(n["units"] for n in need)
    rows, more = _capped([{"location": x["location"], "zone": x["zone"], "units": x["qty"]} for x in lines])
    return ({"found": True, "sku": sku, "description": item["description"], "on_hand": total,
             "locations": rows, "location_count": len(lines), "needed_by_open_orders": wanted,
             "left_after_open_orders": total - wanted, "open_orders_needing_it": need, **more},
            _table(["Location", "Zone", "Units"], [[x["location"], x["zone"], x["units"]] for x in rows]))


def location(r, code):
    loc = next((x for x in r.core("/locations") if x["code"] == code), None)
    if loc is None:
        return {"found": False, "code": code, "note": "No such location code."}, None
    lines = [x for x in r.core("/stock", location=code)["lines"] if x["qty"] > 0]
    held = sum(x["qty"] for x in lines)
    return ({"found": True, "code": code, "zone": loc["zone"], "capacity": loc["capacity"], "held": held,
             "room": loc["capacity"] - held, "percent_full": _percent(held, loc["capacity"]),
             "dangerous_goods_class_accepted": loc["dg_class"],
             "items": [{"sku": x["sku"], "units": x["qty"]} for x in lines]}, None)


def pick_faces(r):
    lines = r.core("/stock")["lines"]
    rows = []
    for loc in (x for x in r.core("/locations") if x["zone"] == "PICK"):
        here = sorted((x for x in lines if x["location"] == loc["code"]), key=lambda x: -x["qty"])
        if not here:
            continue  # never used: free space, not a face
        sku, held = here[0]["sku"], sum(x["qty"] for x in here)
        rows.append({"location": loc["code"], "sku": sku, "held": held, "capacity": loc["capacity"],
                     "percent_full": _percent(held, loc["capacity"]),
                     "available_in_bulk": sum(x["qty"] for x in lines if x["sku"] == sku and x["zone"] == "BULK"),
                     # Not refill stock by Plimsoll's rules, and easy to forget (200 of a short item, 26 Dec).
                     "also_in_receiving_or_despatch": [{"location": x["location"], "units": x["qty"]} for x in lines
                                                       if x["sku"] == sku and x["zone"] in ("RECV", "DISP") and x["qty"] > 0]})
    rows.sort(key=lambda x: x["held"] / x["capacity"])
    low = [x for x in rows if x["held"] / x["capacity"] <= 0.25]
    shown, more = _capped(rows)
    return ({"faces": shown, "face_count": len(rows), "empty_count": sum(not x["held"] for x in rows),
             "quarter_full_or_less_count": len(low),
             "of_those_refillable_from_bulk_count": sum(x["available_in_bulk"] > 0 for x in low), **more},
            _table(["Pick face", "Item", "Holds", "Capacity", "In bulk"],
                   [[x["location"], x["sku"], x["held"], x["capacity"], x["available_in_bulk"]] for x in shown]))


def space(r, zone=None):
    held = _held(r.core("/stock")["lines"])
    zones, room = {}, []
    for loc in r.core("/locations"):
        units = sum(x["qty"] for x in held.get(loc["code"], []))
        z = zones.setdefault(loc["zone"], {"zone": loc["zone"], "locations": 0, "in_use": 0, "empty": 0, "full": 0,
                                           "units_held": 0, "units_capacity": 0})
        z["locations"] += 1
        z["in_use" if units else "empty"] += 1
        z["full"] += units >= loc["capacity"]
        z["units_held"] += units
        z["units_capacity"] += loc["capacity"]
        if units and loc["capacity"] > units and zone in (None, loc["zone"]):
            room.append({"location": loc["code"], "zone": loc["zone"], "room": loc["capacity"] - units,
                         "items": [x["sku"] for x in held[loc["code"]]],
                         "dangerous_goods_class_accepted": loc["dg_class"]})
    for z in zones.values():
        z["percent_of_locations_in_use"] = _percent(z["in_use"], z["locations"])
    rows = [z for z in zones.values() if zone in (None, z["zone"])]
    room.sort(key=lambda x: -x["room"])
    return ({"zones": rows, "part_used_locations_with_most_room": room[:10]},
            _table(["Zone", "In use", "Empty", "Full", "Units held"],
                   [[z["zone"], z["in_use"], z["empty"], z["full"], z["units_held"]] for z in rows]))


def open_orders(r):
    rows, days = [], {o["id"]: _short_day(o.get("due_on")) for o in _open_orders(r)}
    for o in sorted(_open_orders(r), key=lambda o: (o.get("due_on") or "9999", parsedate_to_datetime(o["created_at"]))):
        send_by, past = _day(o.get("due_on"), r.now)
        rows.append({"order": o["id"], "customer": o["customer"], "status": o["status"], "units_ordered": o["ordered"],
                     "units_still_to_pick": o["ordered"] - o["picked"], "created": _ago(o["created_at"], r.now),
                     "send_by": send_by or "no date was entered", "late": bool(past and past > 0)})
    shown, more = _capped(rows)
    return ({"open_orders": shown, "open_count": len(rows),
             "units_still_to_pick_total": sum(x["units_still_to_pick"] for x in rows),
             "picked_waiting_for_dispatch_count": sum(x["status"] == "PICKED" for x in rows),
             "late_count": sum(x["late"] for x in rows), "no_send_by_date_count": sum(x["send_by"] == "no date was entered" for x in rows), **more},
            _table(["Order", "Customer", "Status", "Send by", "Still to pick"],
                   [[x["order"], x["customer"], x["status"], days[x["order"]], x["units_still_to_pick"]] for x in shown]))


def order(r, order_id):
    o = r.core(f"/orders/{urllib.parse.quote(order_id, safe='')}")
    if o is None:
        return {"found": False, "order": order_id, "note": "No such order."}, None
    lines, rows = r.core("/stock")["lines"], []
    for x in o["lines"]:
        mine, left = [s for s in lines if s["sku"] == x["sku"]], 0 if o["status"] == "CANCELLED" else x["qty"] - x["qty_picked"]
        on_faces = sum(s["qty"] for s in mine if s["zone"] == "PICK")
        pickable = on_faces + sum(s["qty"] for s in mine if s["zone"] == "BULK")
        rows.append({"sku": x["sku"], "ordered": x["qty"], "picked": x["qty_picked"], "still_to_pick": left,
                     "on_pick_faces": on_faces, "pickable_stock": pickable,
                     "short_on_pick_faces_by": max(0, left - on_faces), "short_in_total_by": max(0, left - pickable)})
    send_by, past = _day(o.get("due_on"), r.now)
    return ({"found": True, "order": o["id"], "customer": o["customer"], "status": o["status"],
             "send_by": send_by or "no date was entered", "late": bool(past and past > 0 and o["status"] not in ("DISPATCHED", "CANCELLED")),
             "created": _ago(o["created_at"], r.now), "lines": rows, "line_count": len(rows),
             "units_still_to_pick_total": sum(x["still_to_pick"] for x in rows)},
            _table(["Item", "Still to pick", "On pick faces", "In all"],
                   [[x["sku"], x["still_to_pick"], x["on_pick_faces"], x["pickable_stock"]] for x in rows]))


def loads(r):
    rows, days = [], {x["id"]: _short_day(x.get("expected_on")) for x in r.core("/receipts")}
    for x in sorted((x for x in r.core("/receipts") if x["status"] != "CANCELLED"), key=lambda x: x.get("expected_on") or "9999"):
        expected_on, past = _day(x.get("expected_on"), r.now)
        rows.append({"load": x["id"], "carrier": x["carrier"], "status": x["status"], "units_expected": x["expected"],
                     "units_received": x["received"], "units_outstanding": x["expected"] - x["received"],
                     "expected_on": expected_on or "no date was entered", "overdue": bool(past and past > 0 and not x["received"])})
    due, more = _capped([x for x in rows if x["units_outstanding"] > 0])
    return ({"loads_not_fully_received": due, "due_count": more["rows_total"], "all_loads_count": len(rows),
             "units_outstanding_total": sum(x["units_outstanding"] for x in rows if x["units_outstanding"] > 0), **more},
            _table(["Load", "Carrier", "Expected on", "Units", "Outstanding"],
                   [[x["load"], x["carrier"], days[x["load"]], x["units_expected"], x["units_outstanding"]] for x in due]))


def what_next(r):
    found = r.insight("/reports/suggestions")["suggestions"]
    return {"suggestions": found[:MAX_ROWS], "suggestion_count": len(found)}, None


def movements(r, sku=None, location=None, reason=None):
    got = r.core("/movements", sku=sku, location=location, reason=reason, limit=20)
    rows = [{"id": m["id"], "when": _ago(m["occurred_at"], r.now), "type": m["reason"], "sku": m["sku"],
             "units": m["qty"], "from": m["from_location"], "to": m["to_location"], "by": m["actor"]} for m in got]
    return ({"latest_movements": rows, "shown_count": len(rows), "note": "The newest 20 at most, not the whole history."},
            _table(["Type", "When", "Item", "Units", "From", "To"],
                   [[x["type"], x["when"], x["sku"], x["units"], x["from"] or "", x["to"] or ""] for x in rows]))


WHAT_HAPPENED = {"DAMAGED": "damaged", "MISSING": "missing", "FOUND": "found more", "MISCOUNT": "counted wrong before", "OTHER": "something else"}


def corrections(r):
    """Without names: who reported and who approved is on the Corrections tab."""
    rows = [{"location": c["location"], "sku": c["sku"], "plimsoll_says": c["said"], "counted": c["counted"],
             "difference": abs(c["diff"]), "fewer_or_more": "fewer" if c["diff"] < 0 else "more", "what_happened": WHAT_HAPPENED[c["reason"]],
             "reported": _ago(c["reported_at"], r.now), "needs_a_second_supervisor": c["needs_second"]}
            for c in r.core("/corrections") if c["status"] == "WAITING"]
    shown, more = _capped(rows)
    return ({"waiting_for_approval": shown, "waiting_count": len(rows), "note": "The stock figure changes only when a supervisor approves.", **more},
            _table(["Location", "Item", "Plimsoll says", "Counted", "What happened"],
                   [[x["location"], x["sku"], x["plimsoll_says"], x["counted"], x["what_happened"]] for x in shown]))


def activity(r, days=7):
    rows = r.insight("/reports/daily", days=days)["days"]
    keys = ("received", "put_away", "picked", "dispatched", "movements")
    return ({"days": days, "totals": {k: sum(x[k] for x in rows) for k in keys}, "by_day": rows,
             "on_hand_first_day": rows[0]["on_hand"], "on_hand_last_day": rows[-1]["on_hand"]},
            _table(["Day", "Received", "Picked", "Dispatched", "On hand"],
                   [[x["date"], x["received"], x["picked"], x["dispatched"], x["on_hand"]] for x in rows]))


def stock_check(r):
    d = r.insight("/reports/reconciliation")
    rows, more = _capped(d["discrepancies"])
    return ({"in_balance": d["balanced"], "discrepancies": rows, "discrepancy_count": d["discrepancy_count"],
             "note": "Compares the stock table with the movement ledger. It is not a physical count.", **more},
            _table(["Item", "Location", "Balance", "Ledger", "Difference"],
                   [[x["sku"], x["location"], x["balance"], x["ledger"], x["difference"]] for x in rows]) if rows else None)


def work_by_person(r):
    d = r.insight("/reports/throughput")
    if "by_actor" not in d:  # Insight's own rule; ROLES below is only the first gate
        raise NotAllowed("How much each person moved is for managers.")
    rows = [{"by": k, "movements": v["movements"], "units": v["units"]} for k, v in d["by_actor"].items()]
    return ({"people": rows, "people_count": len(rows),
             "note": "All time. Hours worked are not recorded, so this is not a rate."},
            _table(["Who", "Movements", "Units"], [[x["by"], x["movements"], x["units"]] for x in rows]))


# ------------------------------------------------- what the AI is told exists
def _params(**props):
    return {"type": "object", "properties": props, "required": [], "additionalProperties": False}


_ZONE = {"type": "string", "enum": ["RECV", "BULK", "PICK", "DISP"], "description": "Receiving, bulk storage, pick faces or despatch"}
_SKU = {"type": "string", "description": "Exact item code, such as HL-CRT-0002"}
_LOC = {"type": "string", "description": "Location code exactly as the person gave it. Short ones (B-01-03) and long ones (WH01-A01-R01-B01-L03) are both complete codes"}

# name: (function, source shown to the person, lowest role, description, parameters, required)
LOOKUPS = {
    "find_item": (find_item, "stock", "operator", "Find items by part of their code or description. Use it when the person names a product in words.",
                  _params(text={"type": "string", "description": "A word or two from the code or description"}), ["text"]),
    "item_stock": (item_stock, "stock and open orders", "operator", "Where one item is, how much is on hand, how much open orders still need, and what is left after them.",
                   _params(sku=_SKU), ["sku"]),
    "location": (location, "stock and locations", "operator", "What one location holds, its capacity and the room left.", _params(code=_LOC), ["code"]),
    "pick_faces": (pick_faces, "stock and locations", "operator", "Every pick face in use, emptiest first, with how much of its item bulk holds. Use it for low stock on pick faces and refills.",
                   _params(), []),
    "space": (space, "stock and locations", "operator", "How full each zone is, how many locations are empty or full, and part-used locations with the most room.",
              _params(zone=_ZONE), []),
    "open_orders": (open_orders, "open orders", "operator", "Every order not yet dispatched, the one to send first on top: status, units still to pick, the send-by date if one was entered and whether it is late, how long ago each was created.", _params(), []),
    "order": (order, "orders and stock", "operator", "One order's lines, and whether pick faces and bulk can cover them.",
              _params(order_id={"type": "string", "description": "Such as ORD-7001"}), ["order_id"]),
    "loads": (loads, "inbound loads", "operator", "Inbound loads not fully received, the one expected first on top: units expected, received and outstanding, and the expected date if one was entered.", _params(), []),
    "what_next": (what_next, "Plimsoll's suggestions", "operator", "Plimsoll's own list of what to do next, most important first.", _params(), []),
    "movements": (movements, "the ledger", "operator", "The newest stock movements, optionally for one item, location or type.",
                  _params(sku=_SKU, location=_LOC, reason={"type": "string", "enum": ["RECEIPT", "PUTAWAY", "PICK", "DISPATCH", "ADJUST"]}), []),
    "corrections": (corrections, "stock corrections", "operator", "Stock corrections waiting for a supervisor: the bay, what Plimsoll says, what was counted and what happened.", _params(), []),
    "activity": (activity, "the ledger, by day", "supervisor", "Units received, put away, picked and dispatched per day, and stock on hand at each day's end.",
                 _params(days={"type": "integer", "enum": [7, 14, 30, 90]}), []),
    "stock_check": (stock_check, "the stock check", "supervisor", "Whether the stock table agrees with the movement ledger, and where it does not.", _params(), []),
    "work_by_person": (work_by_person, "the ledger, by person", "manager", "Movements and units per person, all time.", _params(), []),
}


def tools_for(roles):
    """The lookups this person may use, as tool definitions for the AI. A
    lookup above their role is not offered at all, so it cannot be asked for."""
    out = []
    for name, (_, _, role, text, params, required) in LOOKUPS.items():
        if role in roles:
            out.append({"name": name, "description": text, "input_schema": {**params, "required": required}})
    return out


def run(name, args, reader, roles):
    """Run one lookup the AI asked for. Everything about the request is checked
    again here: the name, the role and the arguments all came from the AI."""
    if name not in LOOKUPS or LOOKUPS[name][2] not in roles:
        raise NotAllowed("There is no such lookup.")
    fn, source, _, _, params, required = LOOKUPS[name]
    props = params["properties"]
    if not isinstance(args, dict) or set(args) - set(props) or set(required) - set(args):
        raise LookupFailed(f"{name} takes: {', '.join(props) or 'nothing'}.")
    for key, value in args.items():
        spec = props[key]
        kind = {"string": str, "integer": int}[spec["type"]]
        if not isinstance(value, kind) or isinstance(value, bool) or ("enum" in spec and value not in spec["enum"]) \
                or (kind is str and not 0 < len(value) <= 80):
            raise LookupFailed(f"{key} is not a value {name} accepts.")
    facts, table = fn(reader, **args)
    if table:
        table["total"] = facts.get("rows_total", len(table["rows"]))
    return {"facts": facts, "table": table, "source": source}
