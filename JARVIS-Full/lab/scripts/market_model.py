"""Market model: study every XAUUSD candle.

For each closed candle, using only what was known at its close, it learns:
  direction  which comes first within the horizon: +1.5 ATR, -1.5 ATR, or neither
  next bar   does the next candle close higher
  range      how far price will travel over the horizon
  trend      will that stretch trend or chop

Walk-forward: each test block is predicted by models trained only on earlier
candles, with the labels that overlap the test block purged. Trading thresholds
are picked from earlier out-of-sample predictions only.

    python lab/scripts/market_model.py --tf M15 --checks
    python lab/scripts/market_model.py --tf H1
"""
import argparse
import json
import os
import pickle
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import r2_score, roc_auc_score

import lab_data
from lab_data import ema, rma, rsi, true_range

RELATED = ["XAGUSD", "XPTUSD", "EURUSD", "USDJPY", "AUDUSD", "US500", "USTEC"]
CFG = {"M15": dict(minutes=15, H=16, first="2024-01-01", months=3, ctx=True, lookback=4),
       "H1": dict(minutes=60, H=8, first="2013-01-01", months=12, ctx=False, lookback=3)}
BARRIER = 1.5
DAY_NS = 86_400 * 1_000_000_000
T0 = time.time()


def log(msg):
    print(f"[{time.time() - T0:6.1f}s] {msg}", flush=True)


def load(path):
    d = pd.read_csv(path)
    d.index = pd.DatetimeIndex(pd.to_datetime(d.pop("ts"), unit="s", utc=True)).as_unit("ns")
    return d[~d.index.duplicated()].sort_index().astype("float64")


# ---------------------------------------------------------------- features

class Bag:
    def __init__(self):
        self.cols, self.groups = {}, {}

    def add(self, group, name, values):
        self.cols[name] = np.asarray(values, dtype=np.float32)
        self.groups.setdefault(group, []).append(name)


def tf_context(f, base, rule, hours):
    b = lab_data.resample(base, rule)
    x = pd.DataFrame({"ct": (b.index + pd.Timedelta(hours=hours)).as_unit("ns")})
    close = b["close"]
    x["c"], x["e20"], x["e50"] = close.to_numpy(), ema(close, 20).to_numpy(), ema(close, 50).to_numpy()
    x["rsi"], x["atr"] = rsi(close, 14).to_numpy(), rma(true_range(b), 14).to_numpy()
    left = pd.DataFrame({"ct": pd.to_datetime(f["ct_ns"].to_numpy(), utc=True).as_unit("ns")})
    return pd.merge_asof(left, x, on="ct", direction="backward")


def structure(f, k=3):
    """SMC state per bar: swings, last break of structure, and open fair value gaps."""
    H, L, C = f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy()
    n, w = len(H), 2 * k + 1
    is_sh, is_sl = np.zeros(n, bool), np.zeros(n, bool)
    is_sh[k:n - k] = H[k:n - k] >= sliding_window_view(H, w).max(axis=1)
    is_sl[k:n - k] = L[k:n - k] <= sliding_window_view(L, w).min(axis=1)
    out = {c: np.full(n, np.nan) for c in ("sh_d", "sl_d", "sh_bars", "sl_bars", "bos_dir", "bos_bars",
                                           "fvg_up_d", "fvg_dn_d", "fvg_up_n", "fvg_dn_n", "swing_pos")}
    sh, sl, sh_i, sl_i, unbroken_hi, unbroken_lo = np.nan, np.nan, -1, -1, np.nan, np.nan
    bos, bos_i, bull, bear = 0.0, -1, [], []
    for i in range(2, n):
        j = i - k
        if j >= 0 and is_sh[j]:
            sh, sh_i, unbroken_hi = H[j], j, H[j]
        if j >= 0 and is_sl[j]:
            sl, sl_i, unbroken_lo = L[j], j, L[j]
        if C[i] > unbroken_hi:
            bos, bos_i, unbroken_hi = 1.0, i, np.nan
        if C[i] < unbroken_lo:
            bos, bos_i, unbroken_lo = -1.0, i, np.nan
        bull = [z for z in bull if L[i] > z[0]][-30:]        # a gap closes once fully traded through
        bear = [z for z in bear if H[i] < z[1]][-30:]
        if L[i] > H[i - 2]:
            bull.append((H[i - 2], L[i]))
        if H[i] < L[i - 2]:
            bear.append((H[i], L[i - 2]))
        out["sh_d"][i], out["sl_d"][i] = sh - C[i], C[i] - sl
        out["sh_bars"][i], out["sl_bars"][i] = i - sh_i, i - sl_i
        out["bos_dir"][i], out["bos_bars"][i] = bos, (i - bos_i if bos_i >= 0 else np.nan)
        if sh > sl:
            out["swing_pos"][i] = (C[i] - sl) / (sh - sl)
        below = [C[i] - z[1] for z in bull if z[1] <= C[i]]
        above = [z[0] - C[i] for z in bear if z[0] >= C[i]]
        out["fvg_up_d"][i], out["fvg_dn_d"][i] = (min(below) if below else np.nan), (min(above) if above else np.nan)
        out["fvg_up_n"][i], out["fvg_dn_n"][i] = len(bull), len(bear)
    return out


def build_features(base, minutes, ctx_dir=None):
    daily, prev = lab_data.daily_frames(base, 300 // minutes)
    f = base[["open", "high", "low", "close", "volume"]].copy()
    f = lab_data.add_context(f, minutes, prev, lab_data.session_levels(base))
    f = lab_data.add_indicators(f, minutes, with_supertrend=True)
    f = lab_data.attach_h1(f, lab_data.resample(base, "1h"))
    B, per_day = Bag(), int(23 * 60 / minutes)
    o, h, l, c, v, a = f["open"], f["high"], f["low"], f["close"], f["volume"], f["atr"]
    rng, body = h - l, c - o
    top, bot = np.maximum(o, c), np.minimum(o, c)
    ret = c.diff()

    for k in range(4):
        B.add("Candle shape", f"body_{k}", (body / a).shift(k))
        B.add("Candle shape", f"range_{k}", (rng / a).shift(k))
        B.add("Candle shape", f"upwick_{k}", ((h - top) / a).shift(k))
        B.add("Candle shape", f"lowwick_{k}", ((bot - l) / a).shift(k))
        B.add("Candle shape", f"closepos_{k}", ((c - l) / rng.where(rng > 0)).shift(k))

    for k in range(12):
        B.add("Recent path", f"ret_{k}", (ret / a).shift(k))
    B.add("Recent path", "gap", (o - c.shift()) / a)
    sgn = np.sign(body)
    B.add("Recent path", "streak", sgn * (sgn.groupby((sgn != sgn.shift()).cumsum()).cumcount() + 1))
    for w in (8, 32):
        B.add("Recent path", f"upshare_{w}", (body > 0).astype(float).rolling(w).mean())

    for k in (2, 4, 8, 16, 32, 64, 96, 192, 480, 960):
        B.add("Momentum", f"mom_{k}", (c - c.shift(k)) / a)
    for w in (20, 96, 480, 1920):
        lo, hi = l.rolling(w).min(), h.rolling(w).max()
        B.add("Momentum", f"pos_{w}", (c - lo) / (hi - lo))

    sq = (f["bb_up"] < f["kc_up"]) & (f["bb_lo"] > f["kc_lo"])
    B.add("Volatility", "atr_rel", f["atr_rel"])
    B.add("Volatility", "atr_bp", a / c * 1e4)
    B.add("Volatility", "tr5_atr", rma(true_range(f), 5) / a)
    for w in (8, 32, 96):
        B.add("Volatility", f"rv_{w}", ret.rolling(w).std() / a)
    B.add("Volatility", "bb_width", 4 * f["sd20"] / a)
    B.add("Volatility", "squeeze", sq.astype(float))
    B.add("Volatility", "squeeze_run", sq.astype(float).groupby((~sq).cumsum()).cumsum())
    B.add("Volatility", "range_mean4", (rng / a).rolling(4).mean())
    B.add("Volatility", "day_range", (f["day_hi"] - f["day_lo"]) / f["d1_atr"])
    B.add("Volatility", "prev_range", (f["pdh"] - f["pdl"]) / f["d1_atr"])

    B.add("Indicators", "rsi2", f["rsi2"])
    B.add("Indicators", "rsi14", f["rsi14"])
    B.add("Indicators", "rsi14_chg", f["rsi14"].diff(4))
    B.add("Indicators", "macd", f["macd"] / a)
    B.add("Indicators", "macd_hist", (f["macd"] - f["macd_sig"]) / a)
    B.add("Indicators", "adx", f["adx"])
    B.add("Indicators", "di_diff", f["pdi"] - f["mdi"])
    stack = 0
    for n_ in (9, 21, 50, 200):
        B.add("Indicators", f"ema{n_}_d", (c - f[f"ema{n_}"]) / a)
        stack = stack + np.sign(c - f[f"ema{n_}"])
    B.add("Indicators", "ema_stack", stack)
    B.add("Indicators", "ema21_slope", f["ema21"].diff(4) / a)
    B.add("Indicators", "ema50_slope", f["ema50"].diff(10) / a)
    B.add("Indicators", "ema200_slope", f["ema200"].diff(20) / a)
    B.add("Indicators", "st_dir", f["st_dir"])
    B.add("Indicators", "st_d", (c - f["st_line"]) / a)
    B.add("Indicators", "bb_z", (c - f["sma20"]) / f["sd20"])

    B.add("Higher timeframes", "h1_e50_d", (c - f["h1_ema50"]) / a)
    B.add("Higher timeframes", "h1_e200_d", (c - f["h1_ema200"]) / a)
    B.add("Higher timeframes", "h1_slope", f["h1_slope"] / a)
    h4 = tf_context(f, base, "4h", 4)
    B.add("Higher timeframes", "h4_e20_d", (c.to_numpy() - h4["e20"].to_numpy()) / h4["atr"].to_numpy())
    B.add("Higher timeframes", "h4_e50_d", (c.to_numpy() - h4["e50"].to_numpy()) / h4["atr"].to_numpy())
    B.add("Higher timeframes", "h4_rsi", h4["rsi"])
    B.add("Higher timeframes", "d1_e20_d", (c - f["d1_ema20"]) / f["d1_atr"])
    B.add("Higher timeframes", "d1_chg", (c - f["pdc"]) / f["d1_atr"])
    B.add("Higher timeframes", "prev_day_dir", (f["pdc"] - f["pdo"]) / f["d1_atr"])
    wk = pd.DataFrame({"hi": daily["high"].rolling(5).max().shift(), "lo": daily["low"].rolling(5).min().shift()}).reindex(f["tday"])
    B.add("Higher timeframes", "week_pos", (c.to_numpy() - wk["lo"].to_numpy()) / (wk["hi"].to_numpy() - wk["lo"].to_numpy()))

    for name in ("pdh", "pdl", "pdc", "asia_hi", "asia_lo", "lon_hi", "lon_lo", "mid_open", "vwap", "nyor_hi", "nyor_lo"):
        B.add("ICT levels", f"d_{name}", (c - f[name]) / a)
    B.add("ICT levels", "prev_day_pos", (c - f["pdl"]) / (f["pdh"] - f["pdl"]))
    for name, swept in (("pdh", f["hi_since_mid"] > f["pdh"]), ("pdl", f["lo_since_mid"] < f["pdl"]),
                        ("asia_hi", f["hi_since_mid"] > f["asia_hi"]), ("asia_lo", f["lo_since_mid"] < f["asia_lo"]),
                        ("lon_hi", f["hi_since_mid"] > f["lon_hi"]), ("lon_lo", f["lo_since_mid"] < f["lon_lo"])):
        B.add("ICT levels", f"swept_{name}", swept.astype(float))
    for step in (10, 50):
        B.add("ICT levels", f"round_{step}", (c - (c / step).round() * step) / a)

    st = structure(f)
    for name, div in (("sh_d", True), ("sl_d", True), ("fvg_up_d", True), ("fvg_dn_d", True), ("sh_bars", False),
                      ("sl_bars", False), ("bos_dir", False), ("bos_bars", False), ("fvg_up_n", False),
                      ("fvg_dn_n", False), ("swing_pos", False)):
        B.add("SMC structure", name, st[name] / a.to_numpy() if div else st[name])

    hr = f["ny_h"]
    B.add("Session and time", "hour_sin", np.sin(2 * np.pi * hr / 24))
    B.add("Session and time", "hour_cos", np.cos(2 * np.pi * hr / 24))
    B.add("Session and time", "weekday", f["wd"])
    B.add("Session and time", "session", np.select([(hr >= 2) & (hr < 7), (hr >= 7) & (hr < 12), (hr >= 12) & (hr < 17)], [1, 2, 3], 0))
    B.add("Session and time", "killzone", ((hr >= 2) & (hr < 5)) | ((hr >= 7) & (hr < 10)))
    dom = f["tday"].dt.day
    B.add("Session and time", "first_friday", (f["wd"] == 4) & (dom <= 7))
    B.add("Session and time", "month_end", dom >= 27)

    win = 20 * per_day
    B.add("Volume and spread", "vol_rel", v / v.rolling(win, min_periods=per_day).median())
    same = v.groupby(hr).transform(lambda s: s.rolling(20, min_periods=5).median().shift(1))
    B.add("Volume and spread", "vol_hour", v / same)
    B.add("Volume and spread", "vol_trend", v.rolling(4).mean() / v.rolling(32).mean())
    B.add("Volume and spread", "effort", (rng / a) / (v / same))
    sp = base["spread"] * 0.01
    B.add("Volume and spread", "spread_a", sp / a)
    B.add("Volume and spread", "spread_rel", sp / sp.rolling(win, min_periods=per_day).median())

    if ctx_dir:
        lg, closes = np.log(c), {}
        for sym in RELATED:
            d = ctx_dir[sym] if isinstance(ctx_dir, dict) else load(os.path.join(ctx_dir, f"{sym}_M15.csv.gz"))
            cl = np.log(d["close"]).reindex(f.index, method="ffill", tolerance=pd.Timedelta("60min"))
            closes[sym] = cl
            sd = cl.diff().rolling(40 * per_day, min_periods=per_day).std()
            for k in (1, 4, 16, 96):
                B.add("Related markets", f"{sym}_r{k}", cl.diff(k) / (sd * np.sqrt(k)))
        usd = (closes["USDJPY"] - closes["EURUSD"] - closes["AUDUSD"]) / 3     # dollar proxy
        sd = usd.diff().rolling(40 * per_day, min_periods=per_day).std()
        for k in (1, 4, 16, 96):
            B.add("Related markets", f"usd_r{k}", usd.diff(k) / (sd * np.sqrt(k)))
        B.add("Related markets", "usd_corr", lg.diff().rolling(96).corr(usd.diff()))
        ratio = lg - closes["XAGUSD"]
        B.add("Related markets", "gold_silver_z", (ratio - ratio.rolling(40 * per_day, min_periods=per_day).mean())
              / ratio.rolling(40 * per_day, min_periods=per_day).std())

    X = pd.DataFrame(B.cols, index=f.index).replace([np.inf, -np.inf], np.nan)
    return X, f, B.groups


# ---------------------------------------------------------------- labels

def make_labels(f, H, b, cost_bp, spread_usd=None):
    h, l, c, a = (f[k].to_numpy(np.float64) for k in ("high", "low", "close", "atr"))
    n, m = len(c), len(c) - H
    wh, wl = sliding_window_view(h[1:], H), sliding_window_view(l[1:], H)
    up, dn = c[:m] + b * a[:m], c[:m] - b * a[:m]
    hu, hd = wh >= up[:, None], wl <= dn[:, None]
    fu = np.where(hu.any(1), hu.argmax(1), H + 9)
    fd = np.where(hd.any(1), hd.argmax(1), H + 9)
    y = np.full(n, np.nan)
    y[:m] = 1.0
    y[:m][fu < fd], y[:m][fd < fu] = 2.0, 0.0
    y[:m][(fu == fd) & (fu <= H)] = np.nan                  # both inside one bar: order unknown
    span = wh.max(1) - wl.min(1)
    end = c[H:]
    rng, trend, nxt = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    rng[:m] = np.log(np.maximum(span, 1e-6) / a[:m])
    trend[:m] = (np.abs(end - c[:m]) / np.maximum(span, 1e-6) >= 0.5).astype(float)
    nxt[:n - 1] = (c[1:] > c[:-1]).astype(float)

    # what a trade entered at this close would have made, stop first on ties
    cost_usd = cost_bp * 1e-4 * c
    if spread_usd is not None:                              # real spread + commission when that is higher
        cost_usd = np.maximum(cost_usd, spread_usd + 0.07)
    cost = cost_usd / (b * a)
    timed = (end - c[:m]) / (b * a[:m])
    r_long, r_short = np.full(n, np.nan), np.full(n, np.nan)
    x_long, x_short = np.full(n, n), np.full(n, n)
    r_long[:m] = np.where(fd <= fu, -1.0, 1.0)
    r_long[:m] = np.where((fu > H) & (fd > H), timed, r_long[:m])
    r_short[:m] = np.where(fu <= fd, -1.0, 1.0)
    r_short[:m] = np.where((fu > H) & (fd > H), -timed, r_short[:m])
    x_long[:m] = np.arange(m) + 1 + np.minimum(np.minimum(fu, fd), H - 1)
    x_short[:m] = x_long[:m]
    return dict(y=y, rng=rng, trend=trend, nxt=nxt, r_long=r_long - cost, r_short=r_short - cost, x_long=x_long, x_short=x_short)


# ---------------------------------------------------------------- models

def clf(iters):
    return HistGradientBoostingClassifier(max_iter=iters, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=300,
                                          l2_regularization=10.0, max_bins=63, max_features=0.4, early_stopping=False,
                                          random_state=7)


def reg(iters):
    return HistGradientBoostingRegressor(max_iter=iters, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=300,
                                         l2_regularization=10.0, max_bins=63, max_features=0.4, early_stopping=False,
                                         random_state=7)


def fit_all(X, L, mask, iters):
    def on(name):
        return mask & np.isfinite(L[name])
    m = {}
    a = on("y");     m["dir"] = clf(iters).fit(X[a], L["y"][a].astype(int))
    a = on("nxt");   m["nxt"] = clf(iters).fit(X[a], L["nxt"][a].astype(int))
    a = on("trend"); m["trend"] = clf(iters).fit(X[a], L["trend"][a].astype(int))
    a = on("rng");   m["rng"] = reg(iters).fit(X[a], L["rng"][a])
    return m


def walk_forward(X, L, t, cfg, iters, max_folds):
    n = len(t)
    P = {k: np.full(n, np.nan) for k in ("p_dn", "p_flat", "p_up", "p_next", "p_trend", "rng", "fold")}
    bar = cfg["minutes"] * 60 * 1_000_000_000
    last = pd.Timestamp(t[-1], tz="UTC")
    starts = list(pd.date_range(pd.Timestamp(cfg["first"], tz="UTC"), last, freq=f"{cfg['months']}MS"))
    if max_folds:
        starts = starts[:max_folds]
    warm = np.arange(n) >= 2000
    model = None
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else last + pd.Timedelta(days=1)
        train = warm & (t < s.value - cfg["H"] * bar - DAY_NS)        # purge overlapping labels, 1-day embargo
        test = (t >= s.value) & (t < e.value)
        if not test.any():
            continue
        t1 = time.time()
        model = fit_all(X, L, train, iters)
        Xt = X[test]
        p = model["dir"].predict_proba(Xt)
        P["p_dn"][test], P["p_flat"][test], P["p_up"][test] = p[:, 0], p[:, 1], p[:, 2]
        P["p_next"][test] = model["nxt"].predict_proba(Xt)[:, 1]
        P["p_trend"][test] = model["trend"].predict_proba(Xt)[:, 1]
        P["rng"][test] = model["rng"].predict(Xt)
        P["fold"][test] = k
        log(f"fold {k + 1}/{len(starts)} {s:%Y-%m}: train {int(train.sum()):,}, test {int(test.sum()):,}, {time.time() - t1:.0f}s")
    return P, model, test


# ---------------------------------------------------------------- scoring

def auc(y, s):
    ok = np.isfinite(y) & np.isfinite(s)
    return float(roc_auc_score(y[ok], s[ok])) if ok.sum() > 50 and 0 < y[ok].mean() < 1 else None


def scorecard(P, L, years):
    tested = np.isfinite(P["p_up"])
    edge = P["p_up"] - P["p_dn"]
    res = (L["y"] == 0) | (L["y"] == 2)
    d = tested & res
    is_up = (L["y"] == 2).astype(float)
    out = dict(candles=int(tested.sum()))
    out["direction_auc"] = auc(is_up[d], edge[d])
    out["direction_acc"] = float(((edge[d] > 0) == (is_up[d] == 1)).mean())
    out["up_share"] = float(is_up[d].mean())
    out["always_up_acc"] = max(out["up_share"], 1 - out["up_share"])
    out["next_auc"] = auc(L["nxt"][tested], P["p_next"][tested])
    nxt_ok = tested & np.isfinite(L["nxt"])
    out["next_acc"] = float(((P["p_next"][nxt_ok] > 0.5) == (L["nxt"][nxt_ok] == 1)).mean())
    out["next_up_share"] = float(L["nxt"][nxt_ok].mean())
    out["trend_auc"] = auc(L["trend"][tested], P["p_trend"][tested])
    rok = tested & np.isfinite(L["rng"])
    out["range_r2"] = float(r2_score(L["rng"][rok], P["rng"][rok]))
    out["range_corr"] = float(np.corrcoef(L["rng"][rok], P["rng"][rok])[0, 1])
    q = np.quantile(edge[d], np.linspace(0, 1, 11))
    bins = np.clip(np.searchsorted(q, edge[d], side="right") - 1, 0, 9)
    out["calibration"] = [dict(edge=round(float(edge[d][bins == i].mean()), 4), up=round(float(is_up[d][bins == i].mean()), 4),
                               n=int((bins == i).sum())) for i in range(10)]
    out["by_year"] = {}
    for y in np.unique(years[tested]):
        m = d & (years == y)
        out["by_year"][int(y)] = dict(auc=auc(is_up[m], edge[m]), up_share=round(float(is_up[m].mean()), 4), n=int(m.sum()))
    return out


def run_trades(edge, tau, L, allowed):
    idx = np.flatnonzero(allowed & (np.abs(edge) >= tau))
    rows, free = [], -1
    for i in idx:
        if i < free:
            continue
        long_ = edge[i] > 0
        r = L["r_long"][i] if long_ else L["r_short"][i]
        if not np.isfinite(r):
            continue
        rows.append((i, 1 if long_ else -1, r))
        free = (L["x_long"] if long_ else L["x_short"])[i] + 1
    return rows


def backtest(P, L, t, f, cfg):
    """Each fold trades at the threshold that scored best over the few folds before it."""
    edge, hr = P["p_up"] - P["p_dn"], f["ny_h"].to_numpy()
    session = (hr >= 1) & (hr < 15.5)
    folds = sorted(int(k) for k in np.unique(P["fold"][np.isfinite(P["fold"])]))
    grid, trades, used = np.arange(0.05, 0.6, 0.025), [], []
    for k in folds[1:]:
        past = session & (P["fold"] < k) & (P["fold"] >= k - cfg["lookback"])
        best, score = None, 0.0
        for tau in grid:
            r = np.array([x[2] for x in run_trades(edge, tau, L, past)])
            if len(r) >= 60 and r.mean() > 0 and r.mean() * np.sqrt(len(r)) > score:
                best, score = float(tau), r.mean() * np.sqrt(len(r))
        used.append(dict(fold=k, threshold=best))
        if best is not None:
            trades += run_trades(edge, best, L, session & (P["fold"] == k))
    if not trades:
        return dict(n=0, thresholds=used)
    i = np.array([x[0] for x in trades])
    side = np.array([x[1] for x in trades])
    r = np.array([x[2] for x in trades])
    # drift control: what the same side averaged over all session candles in that fold
    base = np.zeros(len(r))
    for k in np.unique(P["fold"][i]):
        m = session & (P["fold"] == k)
        for s_, key in ((1, "r_long"), (-1, "r_short")):
            base[(P["fold"][i] == k) & (side == s_)] = np.nanmean(L[key][m])
    eq = np.cumsum(r)
    pos, neg = r[r > 0], r[r <= 0]
    when = pd.to_datetime(t[i], utc=True)
    monthly = pd.Series(r, index=when).resample("ME").sum().cumsum()
    return dict(n=len(r), wr=float((r > 0).mean()), exp=float(r.mean()), pf=float(pos.sum() / -neg.sum()),
                total=float(r.sum()), maxdd=float(np.max(np.maximum.accumulate(np.r_[0, eq])[1:] - eq)),
                drift_adj=float((r - base).mean()), t_stat=float((r - base).mean() / ((r - base).std() / np.sqrt(len(r)))),
                long_n=int((side == 1).sum()), long_exp=float(r[side == 1].mean()) if (side == 1).any() else None,
                short_n=int((side == -1).sum()), short_exp=float(r[side == -1].mean()) if (side == -1).any() else None,
                by_year={int(y): dict(n=int((when.year == y).sum()), exp=round(float(r[when.year == y].mean()), 4))
                         for y in np.unique(when.year)},
                equity=[[d.strftime("%Y-%m"), round(float(x), 2)] for d, x in monthly.items()], thresholds=used)


def sensitivity(P, L, f, eras):
    """Fixed thresholds, nothing chosen: is the result broad, or one lucky setting?"""
    edge, hr, years = P["p_up"] - P["p_dn"], f["ny_h"].to_numpy(), f.index.year.to_numpy()
    allowed = (hr >= 1) & (hr < 15.5) & np.isfinite(edge)
    out = []
    for tau in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30):
        rows = run_trades(edge, tau, L, allowed)
        row = dict(threshold=tau)
        for name, a_, b_ in eras:
            r = np.array([x[2] for x in rows if a_ <= years[x[0]] <= b_])
            row[name] = dict(n=len(r), exp=round(float(r.mean()), 4) if len(r) else None,
                             wr=round(float((r > 0).mean()), 3) if len(r) else None,
                             t=round(float(r.mean() / (r.std() / np.sqrt(len(r)))), 2) if len(r) > 2 else None)
        out.append(row)
    return out


def group_importance(model, X, L, groups, mask, seed=7):
    """AUC / R2 lost when a whole family of features is scrambled, on the last test block."""
    rng_ = np.random.default_rng(seed)
    Xt = X[mask]
    res = (L["y"][mask] == 0) | (L["y"][mask] == 2)
    is_up = (L["y"][mask] == 2).astype(float)
    ok_r = np.isfinite(L["rng"][mask])

    def score(frame):
        p = model["dir"].predict_proba(frame)
        return auc(is_up[res], (p[:, 2] - p[:, 0])[res]), r2_score(L["rng"][mask][ok_r], model["rng"].predict(frame)[ok_r])

    a0, r0 = score(Xt)
    out = []
    for g, cols in groups.items():
        Xs = Xt.copy()
        perm = rng_.permutation(len(Xs))
        Xs[cols] = Xs[cols].to_numpy()[perm]
        a1, r1 = score(Xs)
        out.append(dict(group=g, features=len(cols), direction=round(a0 - a1, 4), range=round(r0 - r1, 4)))
    return sorted(out, key=lambda d: -d["range"])


def hourly_profile(f):
    d = pd.DataFrame({"h": f["ny_h"].to_numpy().astype(int), "rng": ((f["high"] - f["low"]) / f["close"] * 1e4).to_numpy(),
                      "up": (f["close"] > f["open"]).to_numpy(float)})
    g = d.groupby("h").agg(range_bp=("rng", "mean"), up=("up", "mean"))
    return [dict(hour=int(h), range_bp=round(float(r["range_bp"]), 2), up=round(float(r["up"]), 4)) for h, r in g.iterrows()]


def leak_check(base, minutes, ctx_dir):
    """Features at a candle must not change when later candles are removed."""
    X, _, _ = build_features(base, minutes, ctx_dir)
    cut = len(base) - 3000
    Y, _, _ = build_features(base.iloc[:cut], minutes, ctx_dir)
    stop = cut - 200
    a, b = X.iloc[stop - 6000:stop].to_numpy(), Y.iloc[stop - 6000:stop].to_numpy()
    same = ((np.abs(a - b) <= 1e-3 * (1 + np.abs(a))) | (np.isnan(a) & np.isnan(b)))
    bad = {c: int((~same[:, i]).sum()) for i, c in enumerate(X.columns) if (~same[:, i]).any()}
    return dict(features=X.shape[1], candles=stop - (stop - 6000), changed=bad)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tf", default="M15", choices=list(CFG))
    ap.add_argument("--data", default="lab/data_ctx")
    ap.add_argument("--out", default="lab/results")
    ap.add_argument("--iters", type=int, default=150)
    ap.add_argument("--cost-bp", type=float, default=1.0)
    ap.add_argument("--max-folds", type=int, default=0)
    ap.add_argument("--checks", action="store_true")
    a = ap.parse_args()
    cfg = CFG[a.tf]
    os.makedirs(a.out, exist_ok=True)
    os.makedirs("lab/models", exist_ok=True)

    base = load(os.path.join(a.data, f"XAUUSD_{a.tf}.csv.gz"))
    ctx = a.data if cfg["ctx"] else None
    X, f, groups = build_features(base, cfg["minutes"], ctx)
    t = f.index.asi8
    years = f.index.year.to_numpy()
    first_train = (t < pd.Timestamp(cfg["first"], tz="UTC").value) & (np.arange(len(t)) >= 2000)
    empty = [c for c in X.columns if X.loc[first_train, c].notna().sum() < 500]     # e.g. 08:30 levels on H1
    X = X.drop(columns=empty)
    groups = {g: [c for c in cols if c not in empty] for g, cols in groups.items()}
    log(f"{a.tf}: {len(X):,} candles, {X.shape[1]} features in {len(groups)} families, "
        f"{f.index[0]:%Y-%m-%d} to {f.index[-1]:%Y-%m-%d}")
    L = make_labels(f, cfg["H"], BARRIER, a.cost_bp, (base["spread"] * 0.01).reindex(f.index).to_numpy())
    y = L["y"][np.isfinite(L["y"])]
    log(f"labels: up first {np.mean(y == 2):.1%}, down first {np.mean(y == 0):.1%}, neither {np.mean(y == 1):.1%}")

    checks = {}
    if a.checks:
        checks["lookahead"] = leak_check(base, cfg["minutes"], ctx)
        log(f"lookahead test: {checks['lookahead']['features']} features, changed: {checks['lookahead']['changed'] or 'none'}")

    P, last_model, last_test = walk_forward(X, L, t, cfg, a.iters, a.max_folds)
    card = scorecard(P, L, years)
    log(f"direction AUC {card['direction_auc']:.4f} acc {card['direction_acc']:.3f} (always-up {card['always_up_acc']:.3f}) | "
        f"next bar AUC {card['next_auc']:.4f} | trend AUC {card['trend_auc']:.4f} | range R2 {card['range_r2']:.3f}")
    bt = backtest(P, L, t, f, cfg)
    if bt["n"]:
        log(f"trading: {bt['n']} trades, win {bt['wr']:.1%}, {bt['exp']:+.3f}R/trade, PF {bt['pf']:.2f}, "
            f"drift-adjusted {bt['drift_adj']:+.3f}R (t={bt['t_stat']:.2f}), longs {bt['long_exp']}, shorts {bt['short_exp']}")
    else:
        log("trading: no fold had a threshold that worked on earlier data")
    eras = ([("2013-18", 2013, 2018), ("2019-22", 2019, 2022), ("2023-26", 2023, 2026)] if a.tf == "H1"
            else [("2024", 2024, 2024), ("2025", 2025, 2025), ("2026", 2026, 2026)])
    sens = sensitivity(P, L, f, eras)
    for row in sens:
        log(f"fixed threshold {row['threshold']:.2f}: " + " | ".join(
            f"{n}: {row[n]['exp']} ({row[n]['n']}, t={row[n]['t']})" for n, _, _ in eras))
    imp = group_importance(last_model, X, L, groups, last_test)
    tested = np.isfinite(P["p_up"])
    bar_ns = cfg["minutes"] * 60 * 1_000_000_000
    pd.DataFrame({"close_ns": t[tested] + bar_ns, "p_dn": P["p_dn"][tested], "p_flat": P["p_flat"][tested], "p_up": P["p_up"][tested],
                  "p_next": P["p_next"][tested], "p_trend": P["p_trend"][tested], "rng": P["rng"][tested], "fold": P["fold"][tested]}
                 ).to_csv(os.path.join(a.out, f"market_preds_{a.tf}.csv.gz"), index=False)

    if a.checks:
        shift = len(t) // 3
        L2 = dict(L)
        for key in ("y", "nxt", "trend", "rng"):
            L2[key] = np.roll(L[key], shift)
        cfg2 = dict(cfg)
        P2, _, _ = walk_forward(X, L2, t, cfg2, max(40, a.iters // 3), 2)
        tested = np.isfinite(P2["p_up"])
        res = tested & ((L2["y"] == 0) | (L2["y"] == 2))
        checks["shuffled_labels_auc"] = auc((L2["y"][res] == 2).astype(float), (P2["p_up"] - P2["p_dn"])[res])
        log(f"shuffled-label AUC {checks['shuffled_labels_auc']:.4f} (should be about 0.5)")

    full = np.arange(len(t)) >= 2000
    final = fit_all(X, L, full, a.iters)
    with open(f"lab/models/market_{a.tf}.pkl", "wb") as fh:
        pickle.dump(dict(models=final, features=list(X.columns), tf=a.tf, horizon=cfg["H"], barrier=BARRIER), fh)
    now = X.iloc[[-1]]
    p = final["dir"].predict_proba(now)[0]
    atr_now = float(f["atr"].iloc[-1])
    read = dict(time=f"{f.index[-1] + pd.Timedelta(minutes=cfg['minutes']):%Y-%m-%d %H:%M} UTC", close=float(f["close"].iloc[-1]),
                atr=round(atr_now, 2), p_up=round(float(p[2]), 3), p_flat=round(float(p[1]), 3), p_down=round(float(p[0]), 3),
                p_trend=round(float(final["trend"].predict_proba(now)[0, 1]), 3),
                expected_range_usd=round(float(np.exp(final["rng"].predict(now)[0]) * atr_now), 2))
    log(f"latest read: {read}")

    out = dict(tf=a.tf, generated=pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"), candles=len(X), features=X.shape[1],
               families={g: len(c) for g, c in groups.items()}, start=f"{f.index[0]:%Y-%m-%d}", end=f"{f.index[-1]:%Y-%m-%d}",
               horizon_bars=cfg["H"], barrier_atr=BARRIER, first_test=cfg["first"], retrain_months=cfg["months"], cost_bp=a.cost_bp,
               scorecard=card, trading=bt, sensitivity=sens, importance=imp, hourly=hourly_profile(f), checks=checks, read=read)
    with open(os.path.join(a.out, f"market_{a.tf}.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=lambda o: None)
    log(f"wrote {a.out}/market_{a.tf}.json and lab/models/market_{a.tf}.pkl")


if __name__ == "__main__":
    main()
