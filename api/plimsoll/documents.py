"""What New order and New delivery share, and the reason given for cancelling:
reading the request, and saying what is wrong with it in words a person at a
form can act on. No imports of our own: the Portal's tests load this file alone.

The database still has the last word (quantities above zero, products that
exist, dates that are dates). These checks buy a sentence instead of a
constraint name, and find every product that is unknown at once."""

from datetime import date

MAX_LINES = 50
MAX_QTY = 100_000


class Refused(Exception):
    def __init__(self, message, **detail):
        super().__init__(message)
        self.body = {"error": message, **detail}


def name(body, field, what):
    value = body.get(field)
    value = value.strip() if isinstance(value, str) else ""
    if not value or len(value) > 60 or not value.isprintable():
        raise Refused(f"{what} is needed, up to 60 characters", field=field)
    return value


def day(body, field):
    """An optional date, YYYY-MM-DD."""
    value = body.get(field)
    if value in (None, ""):
        return None
    try:
        found = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        found = None
    if found is None or not 2020 <= found.year <= 2099:
        raise Refused(f"{field} must be a date like 2027-01-31", field=field)
    return found


def lines(body, cur):
    """[(sku, qty)] in the order given, every product known and named once."""
    given = body.get("lines")
    if not isinstance(given, list) or not 1 <= len(given) <= MAX_LINES:
        raise Refused(f"lines must hold 1 to {MAX_LINES} products", field="lines")
    out = []
    for n, line in enumerate(given, 1):
        sku, qty = (line.get("sku"), line.get("qty")) if isinstance(line, dict) else (None, None)
        if not isinstance(sku, str) or not sku:
            raise Refused(f"line {n} needs a product", field="lines", line=n)
        # bool is an int in Python, and true is not a quantity.
        if not isinstance(qty, int) or isinstance(qty, bool) or not 1 <= qty <= MAX_QTY:
            raise Refused(f"line {n} ({sku}) needs a whole quantity from 1 to {MAX_QTY:,}", field="lines", line=n)
        if any(sku == known for known, _ in out):
            raise Refused(f"{sku} is on the list twice; put it on one line", field="lines", line=n)
        out.append((sku, qty))
    cur.execute("SELECT sku FROM skus WHERE sku = ANY(%s);", ([sku for sku, _ in out],))
    known = {row["sku"] for row in cur.fetchall()}
    unknown = [sku for sku, _ in out if sku not in known]
    if unknown:
        raise Refused(f"no such product: {', '.join(unknown)}", field="lines", unknown=unknown)
    return out


def optional_text(body, field, longest):
    value = body.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value.strip()) > longest or not value.strip().isprintable():
        raise Refused(f"{field} must be plain text, up to {longest} characters", field=field)
    return value.strip() or None
