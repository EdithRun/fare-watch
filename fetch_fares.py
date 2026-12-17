"""Daily fare check for the Claude Home Screen widget.

Runs `fli dates` (Google Flights) for each origin, keeps the cheapest one-way
fare per date, and appends today's cheapest to a short history.
Writes fares.json at the repo root. No API key needed.
"""
import json
import subprocess
import sys
from datetime import datetime, timezone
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


def search(origin):
    cmd = ["fli", "dates", origin, DEST, "--from", FROM, "--to", TO,
           "--sort", "--format", "json", "--currency", "EUR"]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if run.returncode != 0 and "--currency" in run.stderr:
        cmd.remove("--currency"); cmd.remove("EUR")
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    RAW[origin] = {"exit": run.returncode, "stdout": run.stdout[:6000], "stderr": run.stderr[-3000:]}
    try:
        data = json.loads(run.stdout)
    except json.JSONDecodeError:
        print(run.stdout, run.stderr, file=sys.stderr)
        return [], "no JSON from fli"
    if isinstance(data, dict) and data.get("success") is False:
        return [], str(data.get("error", {}).get("message", "search failed"))[:200]
    rows = {}
    for d in walk(data):
        date = next((d[k] for k in ("date", "departure_date", "departure", "day", "outbound_date") if isinstance(d.get(k), str)), None)
        price = next((number(d[k]) for k in ("price", "lowest_price", "total_price", "amount", "fare") if k in d and number(d[k])), None)
        if isinstance(date, str) and price:
            date = date[:10]
            rows[date] = min(price, rows.get(date, price))
    currency = next((d.get("currency") for d in walk(data) if isinstance(d.get("currency"), str)), "EUR")
    return [{"date": k, "price": round(v), "currency": currency} for k, v in sorted(rows.items())], None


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
    if not any(r["dates"] for r in routes) and not errors:
        errors.append("fli ran but no date/price pairs were parsed; see raw")
    if len(errors) == len(ORIGINS):
        sys.exit(1)


if __name__ == "__main__":
    main()
