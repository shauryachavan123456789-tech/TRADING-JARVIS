"""What JARVIS knows: market model reads, forward test results and the gold playbook.

Reads come from the forward-test monitor's journal, so this adds no load and
always reflects the frozen models. Every number spoken must come from here.
"""
import csv
import json
import math
import re
import time

from config import APP, ROOT

FORWARD = ROOT / "lab" / "forward"
PLAYBOOKS = sorted((APP / "playbook").glob("*.md"))


def _last_row(path):
    best = None
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if best is None or int(row["close_ns"]) > int(best["close_ns"]):
                best = row
    return best


def _lean(edge):
    size = abs(edge)
    side = "up" if edge > 0 else "down"
    if size < 0.05:
        return "No real lean"
    if size < 0.15:
        return f"Slight lean {side}"
    if size < 0.25:
        return f"Leaning {side}"
    return f"Strong lean {side}"


def _read(name, hours):
    path = FORWARD / name
    if not path.exists():
        return None
    r = _last_row(path)
    if r is None:
        return None
    up, down, flat = float(r["p_up"]), float(r["p_dn"]), float(r["p_flat"])
    age = (time.time() - int(r["close_ns"]) / 1e9) / 60
    return dict(up=round(up, 3), down=round(down, 3), neither=round(flat, 3), lean=_lean(up - down), edge=round(up - down, 3),
                trend=round(float(r["p_trend"]), 3), range_usd=round(math.exp(float(r["rng"])) * float(r["atr"]), 1),
                atr=round(float(r["atr"]), 2), horizon_hours=hours, age_minutes=round(age), stale=age > 90)


def market_read():
    """The latest reads. A small statistical lean, not a trade signal."""
    return dict(m15=_read("reads_m15.csv", 4), h1=_read("reads_h1.csv", 8))


def forward_test():
    p = FORWARD / "status.json"
    if not p.exists():
        return None
    s = json.loads(p.read_text(encoding="utf-8"))
    rows = []
    t = FORWARD / "trades.csv"
    if t.exists():
        with open(t, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    rows = [r for r in rows if r["variant"].endswith("+H1") or r["variant"] == "S14"]
    return dict(started=s["started"], months=s["elapsed_months"], last_candle=s["last_candle"], variants=s["variants"],
                baseline=s["baseline"], models=s["models"], trades=rows[-40:][::-1])


def explain_forward_test():
    """The forward test in plain terms: what it is, how far along, and what each trade did."""
    f = forward_test()
    if not f:
        return dict(error="The forward test hasn't started.")
    rows = []
    t = FORWARD / "trades.csv"
    if t.exists():
        with open(t, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    return dict(what_it_is="Six frozen rule sets run on live gold candles with no real money and no changes. It shows whether backtest results survive on new data.",
                started=f["started"], months_elapsed=f["months"], needed="At least 30 closed trades each and 3 months, then positive average R and profit factor of 1.05 or better.",
                strategies={k: dict(signals=v["signals"], closed=v["closed"], total_r=v["total"], average_r=v["exp"], backtest_average_r=f["baseline"].get(k, {}).get("exp"), backtest_trades_per_month=f["baseline"].get(k, {}).get("per_month"), verdict=v["verdict"]) for k, v in f["variants"].items()},
                all_trades=rows, how_to_read="S14 London breakout, S17 Bollinger reversion, S04 OTE retracement. +H1 means taken only when our H1 model agrees. A late trade was found after its candle, for example while MT5 was closed.")


def _sections():
    out = []
    for path in PLAYBOOKS:
        parts = re.split(r"(?m)^## ", path.read_text(encoding="utf-8"))
        out += ["## " + p.strip() for p in parts[1:]]
    return out


def lookup_playbook(query, limit=3):
    """Best matching playbook sections by shared words."""
    common = {"the", "and", "for", "what", "how", "was", "are", "our", "you", "with", "that", "this", "does", "did", "strategy",
              "strategies", "result", "results", "explain", "tell", "about", "work", "works"}
    words = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 1 and w not in common}
    scored = []
    for s in _sections():
        low = s.lower()
        hits = sum(len(re.findall(rf"\b{w}\b", low)) for w in words)
        title = set(re.findall(r"[a-z0-9]+", s.splitlines()[0].lower()))
        hits += 20 * len(words & title)
        if hits:
            scored.append((hits, s))
    scored.sort(key=lambda x: -x[0])
    return [s[:2500] for _, s in scored[:limit]] or ["Nothing in the playbook matches that."]


def lot_size(equity, risk_percent, entry, stop, contract_size=100.0, step=0.01):
    """Same sizing as the risk guard: lots round down, so risk never exceeds the budget."""
    distance = abs(entry - stop)
    if min(equity, risk_percent, distance, contract_size, step) <= 0:
        return dict(error="Equity, risk, stop distance and contract size must all be above zero.")
    budget = equity * risk_percent / 100
    lots = math.floor(budget / (distance * contract_size) / step + 1e-9) * step
    actual = lots * contract_size * distance
    return dict(lots=round(lots, 2), risk_budget=round(budget, 2), actual_risk=round(actual, 2), stop_distance=round(distance, 2),
                note=None if lots else "The stop is too wide for this budget even at the smallest lot.")
