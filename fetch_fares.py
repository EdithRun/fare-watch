"""Daily fare check for the Claude Home Screen widget.

Runs `fli flights` per date (Google Flights) for each origin, keeps the cheapest one-way
fare per date, and appends today's cheapest to a short history.
Writes fares.json at the repo root. No API key needed.
"""
import json
import subprocess
import time
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ORIGINS = ["PNQ", "BOM"]
DEST = "BER"
FROM, TO = "2027-01-08", "2027-01-10"
OUT = Path(__file__).with_name("fares.json")
KEEP_DAYS = 30
RAW = {}  # raw fli output, kept in fares.json until the parser is confirmed


def walk(node):
    """Yield every dict in a JSON tree (fli's JSON schema is marked experimental)."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def number(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        for k in ("amount", "value", "total"):
            if k in v:
                return number(v[k])
    if isinstance(v, str):
        digits = "".join(c for c in v if c.isdigit() or c == ".")
        return float(digits) if digits else None
    return None


def days():
    d = date.fromisoformat(FROM)
    while d <= date.fromisoformat(TO):
        yield d.isoformat()
        d += timedelta(days=1)


def fli(args, tries=3):
    """Run fli; retry with a pause, since Google throttles some pages and a retry often clears it."""
    cmd = ["fli", *args, "--format", "json", "--currency", "EUR", "--country", "DE", "--language", "en-GB"]
    for i in range(tries):
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if run.returncode == 0:
            return run
        time.sleep(8 * (i + 1))
    return run


def cheapest(data):
    """Lowest priced flight dict in fli's JSON, with a few readable fields."""
    best = None
    for d in walk(data):
        price = next((number(d[k]) for k in ("price", "lowest_price", "total_price", "amount", "fare") if k in d and number(d[k])), None)
        if price and (best is None or price < best[0]):
            best = (price, d)
    if not best:
        return None
    price, d = best
    names = set()
    for x in walk(d):
        for k in ("airline", "airline_name", "name", "carrier"):
            if isinstance(x.get(k), str) and len(x[k]) < 40:
                names.add(x[k])
    stops = d.get("stops") if isinstance(d.get("stops"), int) else None
    return {"price": round(price), "airline": ", ".join(sorted(names))[:60], "stops": stops}


def search(origin):
    rows, errs = [], []
    for day in days():
        run = fli(["flights", origin, DEST, day])
        RAW.setdefault(origin, {})[day] = {"exit": run.returncode, "stdout": run.stdout[:3000], "stderr": run.stderr[-1500:]}
        try:
            data = json.loads(run.stdout)
        except json.JSONDecodeError:
            errs.append(f"{day}: no JSON"); continue
        if isinstance(data, dict) and data.get("success") is False:
            errs.append(f"{day}: " + str(data.get("error", {}).get("message", "failed"))[:120]); continue
        best = cheapest(data)
        if best:
            rows.append({"date": day, **best, "currency": "EUR"})
    err = None if rows else ("; ".join(errs) or "no flights found")
    return rows, err


def main():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    routes, errors = [], []
    for origin in ORIGINS:
        dates, err = search(origin)
        if err:
            errors.append(f"{origin}: {err}")
        best = min(dates, key=lambda x: x["price"]) if dates else None
        prev = next((r for r in old.get("routes", []) if r.get("from") == origin), {})
        history = [h for h in prev.get("history", []) if h.get("day") != now.date().isoformat()]
        if best:
            history.append({"day": now.date().isoformat(), "price": best["price"]})
        routes.append({"from": origin, "to": DEST, "dates": dates or prev.get("dates", []),
                       "best": best or prev.get("best"), "history": history[-KEEP_DAYS:]})
    out = {"at": now.isoformat().replace("+00:00", "Z"), "window": [FROM, TO],
           "oneWay": True, "routes": routes, "errors": errors, "raw": RAW}
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    if len(errors) == len(ORIGINS):
        sys.exit(1)


if __name__ == "__main__":
    main()
