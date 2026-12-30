"""What to do next in the warehouse: Plimsoll's own rules, no AI.

Moved here from the Portal's Overview (web/js/views/overview.js) on 24 Dec 2026,
unchanged, so that the Assistant and the page read the same list and can never
give two answers. It returns FACTS, not sentences: which rule, which item, how
many, from where, to where. Whoever shows them writes the words.

suggest() is a plain function over plain rows. It does not touch the database,
so the Portal's test server runs this same file instead of a copy of the rules.

In the order they matter:
  dangerous_goods  stock in a bay that is not for its class, and the bay that is
  refill           a pick face at a quarter full or less, from the bulk location
                   holding the most of its item, up to the face's load line
  dispatch         an order fully picked and waiting
  pick             open orders, the first two
  receive          loads not fully received, the first two
"""

LOW_PERCENT = 25


def dg_problem(sku, location):
    """True if this item may not be stored here (migration 006's rule).
    Receiving and despatch take anything: goods pass through them."""
    if location is None or location["zone"] in ("RECV", "DISP"):
        return False
    un = sku and sku["hazard_class"]
    if not un:
        return bool(location["dg_class"])
    return not sku["dg_class"] or sku["dg_class"] != location["dg_class"]


def _most(lines):
    """The line with the largest quantity; the first of equals."""
    return max(lines, key=lambda x: x["qty"], default=None)


def _misplaced(stock, skus, locations):
    by_code = {loc["code"]: loc for loc in locations}
    for line in stock:
        sku = skus.get(line["sku"])
        if line["qty"] <= 0 or not dg_problem(sku, by_code.get(line["location"])):
            continue
        bays = [loc for loc in locations if loc["dg_class"] and sku and loc["dg_class"] == sku["dg_class"]]
        if bays:  # no bay for its class: nothing useful to suggest
            to = max(bays, key=lambda loc: loc["capacity"])
            yield {"kind": "dangerous_goods", "sku": line["sku"], "qty": line["qty"],
                   "from": line["location"], "to": to["code"]}


def _refills(stock, skus, locations):
    faces = []
    for loc in (x for x in locations if x["zone"] == "PICK"):
        here = [x for x in stock if x["location"] == loc["code"]]
        held = sorted((x for x in here if x["qty"] > 0), key=lambda x: -x["qty"])
        # A face belongs to the item it holds most of, or last held. One that
        # never held anything is free space, not a face running low.
        item = (held or here or [None])[0]
        if item is None or len(held) > 1:  # two items on a face: move one out first
            continue
        qty = sum(x["qty"] for x in held)
        percent = qty / loc["capacity"] * 100
        if percent > LOW_PERCENT or dg_problem(skus.get(item["sku"]), loc):
            continue
        source = _most([x for x in stock if x["sku"] == item["sku"] and x["zone"] == "BULK" and x["qty"] > 0])
        if source:
            faces.append((percent, {
                "kind": "refill", "sku": item["sku"], "qty": min(loc["capacity"] - qty, source["qty"]),
                "from": source["location"], "to": loc["code"],
                "held": qty, "capacity": loc["capacity"], "available": source["qty"]}))
    return [f for _, f in sorted(faces, key=lambda x: x[0])]  # emptiest first


def suggest(stock, skus, locations, orders, receipts):
    """The list, most important first. Rows are as Core's API returns them:
    stock by sku then location, locations by code, orders newest first,
    receipts by id. Equal cases keep that order.

    Orders to pick: the one to send first leads, then those with no date, oldest
    first. Deliveries: the one expected first leads, then those with no date."""
    skus = {s["sku"]: s for s in skus}
    out = list(_misplaced(stock, skus, locations)) + _refills(stock, skus, locations)
    out += [{"kind": "dispatch", "order": o["id"], "customer": o["customer"]}
            for o in orders if o["status"] == "PICKED"]
    to_pick = [o for o in reversed(orders) if o["status"] not in ("PICKED", "DISPATCHED", "CANCELLED")]
    out += [{"kind": "pick", "order": o["id"], "customer": o["customer"], "qty": o["ordered"] - o["picked"],
             **({"due_on": o["due_on"]} if o.get("due_on") else {})}
            for o in sorted(to_pick, key=lambda o: o.get("due_on") or "9999")][:2]
    to_receive = [r for r in receipts if r["expected"] > r["received"] and r.get("status") != "CANCELLED"]
    out += [{"kind": "receive", "receipt": r["id"], "carrier": r["carrier"], "qty": r["expected"] - r["received"],
             **({"expected_on": r["expected_on"]} if r.get("expected_on") else {})}
            for r in sorted(to_receive, key=lambda r: r.get("expected_on") or "9999")][:2]
    return out
