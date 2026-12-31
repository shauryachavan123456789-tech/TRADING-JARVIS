"""Data layer for the XAUUSD strategy lab.

Loads M1 bars (Dukascopy download or an MT5 export), builds M5 / M15 / H1 /
daily frames, and adds session levels and indicators. Timestamps are UTC;
sessions are computed in New York time so daylight saving is handled.
A trading day ("tday") runs 17:00 to 17:00 New York time, like the gold market.
"""
import glob
import os

import numpy as np
import pandas as pd

NY = "America/New_York"
MIN_NS = 60 * 1_000_000_000


# ---------------------------------------------------------------- loading

def _finish(df):
    df.index = pd.DatetimeIndex(df.index).as_unit("ns")
    df = df[~df.index.duplicated()].sort_index()
    return df[["open", "high", "low", "close", "volume"]].astype("float64")


def load_dukascopy(data_dir, tf="M1"):
    files = sorted(glob.glob(os.path.join(data_dir, f"XAUUSD_{tf}_*.csv.gz")))
    if not files:
        return None
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    df.index = pd.to_datetime(df.pop("ts"), unit="s", utc=True)
    return _finish(df)


def load_mt5(path, server_minus_ny=7):
    """MT5 'Export Bars' file (tab-separated). Most gold brokers run server time = New York + 7h."""
    df = pd.read_csv(path, sep="\t")
    df.columns = [c.strip("<>").lower() for c in df.columns]
    local = pd.to_datetime(df["date"] + " " + df["time"])
    ny = (local - pd.Timedelta(hours=server_minus_ny)).dt.tz_localize(NY, ambiguous="NaT", nonexistent="NaT")
    df["volume"] = df["tickvol"] if "tickvol" in df else 1.0
    df.index = pd.DatetimeIndex(ny).tz_convert("UTC")
    return _finish(df[df.index.notna()])


def resample(m1, rule):
    out = m1.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return out.dropna(subset=["open"])


# ---------------------------------------------------------------- indicators

def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rma(s, n):
    return s.ewm(alpha=1.0 / n, adjust=False).mean()


def true_range(f):
    pc = f["close"].shift()
    return pd.concat([f["high"] - f["low"], (f["high"] - pc).abs(), (f["low"] - pc).abs()], axis=1).max(axis=1)


def rsi(c, n):
    d = c.diff()
    up, dn = rma(d.clip(lower=0), n), rma((-d).clip(lower=0), n)
    return 100 - 100 / (1 + up / dn)


def adx(f, n=14):
    up, dn = f["high"].diff(), -f["low"].diff()
    pdm = up.where((up > dn) & (up > 0), 0.0)
    mdm = dn.where((dn > up) & (dn > 0), 0.0)
    atr_ = rma(true_range(f), n)
    pdi, mdi = 100 * rma(pdm, n) / atr_, 100 * rma(mdm, n) / atr_
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi)
    return rma(dx, n), pdi, mdi


def supertrend(f, n=10, mult=3.0):
    h, l, c = f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy()
    atr_ = rma(true_range(f), n).to_numpy()
    hl2 = (h + l) / 2
    ub, lb = hl2 + mult * atr_, hl2 - mult * atr_
    fub, flb = ub.copy(), lb.copy()
    d = np.ones(len(c))
    for i in range(1, len(c)):
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or c[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or c[i - 1] < flb[i - 1]) else flb[i - 1]
        if d[i - 1] == 1 and c[i] < flb[i]:
            d[i] = -1
        elif d[i - 1] == -1 and c[i] > fub[i]:
            d[i] = 1
        else:
            d[i] = d[i - 1]
    return d, np.where(d == 1, flb, fub)


def add_indicators(f, minutes, with_supertrend=False):
    c = f["close"]
    f["atr"] = rma(true_range(f), 14)
    for n in (5, 9, 21, 50, 200):
        f[f"ema{n}"] = ema(c, n)
    f["rsi2"], f["rsi14"] = rsi(c, 2), rsi(c, 14)
    f["sma20"] = c.rolling(20).mean()
    f["sd20"] = c.rolling(20).std(ddof=0)
    f["bb_up"], f["bb_lo"] = f["sma20"] + 2 * f["sd20"], f["sma20"] - 2 * f["sd20"]
    kc_mid, kc_atr = ema(c, 20), rma(true_range(f), 20)
    f["kc_up"], f["kc_lo"] = kc_mid + 1.5 * kc_atr, kc_mid - 1.5 * kc_atr
    f["adx"], f["pdi"], f["mdi"] = adx(f)
    macd = ema(c, 12) - ema(c, 26)
    f["macd"], f["macd_sig"] = macd, ema(macd, 9)
    f["don_hi"] = f["high"].rolling(20).max().shift()
    f["don_lo"] = f["low"].rolling(20).min().shift()
    bars_60d = 60 * 23 * 60 // minutes
    f["atr_rel"] = f["atr"] / f["atr"].rolling(bars_60d, min_periods=bars_60d // 10).median()
    tp = (f["high"] + f["low"] + c) / 3
    v = f["volume"].where(f["volume"] > 0, 1e-6)
    f["vwap"] = (tp * v).groupby(f["tday"]).cumsum() / v.groupby(f["tday"]).cumsum()
    if with_supertrend:
        f["st_dir"], f["st_line"] = supertrend(f)
    return f


# ---------------------------------------------------------------- sessions

def ny_parts(index):
    ny = index.tz_convert(NY)
    hours = (ny.hour + ny.minute / 60.0).to_numpy(dtype="float64")
    tday = (ny.tz_localize(None) + pd.Timedelta(hours=7)).normalize()
    return ny, hours, tday


def daily_frames(m1, min_bars=300):
    _, _, tday = ny_parts(m1.index)
    d = m1.groupby(tday).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                             close=("close", "last"), n=("close", "size"))
    d = d[(d["n"] >= min_bars) | (d.index == d.index[-1])]   # drop holiday stubs, keep the day in progress
    tr = pd.concat([d["high"] - d["low"], (d["high"] - d["close"].shift()).abs(),
                    (d["low"] - d["close"].shift()).abs()], axis=1).max(axis=1)
    prev = pd.DataFrame({
        "pdh": d["high"].shift(), "pdl": d["low"].shift(), "pdo": d["open"].shift(), "pdc": d["close"].shift(),
        "d1_atr": rma(tr, 14).shift(), "d1_ema20": ema(d["close"], 20).shift()}, index=d.index)
    return d, prev


def session_levels(m1):
    _, h, tday = ny_parts(m1.index)
    g = pd.DataFrame({"tday": tday, "h": h, "open": m1["open"].to_numpy(),
                      "high": m1["high"].to_numpy(), "low": m1["low"].to_numpy()})

    def window(a, b, name):
        w = g[(g["h"] >= a) & (g["h"] < b)].groupby("tday").agg(hi=("high", "max"), lo=("low", "min"))
        return w.rename(columns={"hi": name + "_hi", "lo": name + "_lo"})

    mid = g[g["h"] < 17].groupby("tday")["open"].first().rename("mid_open")
    return pd.concat([window(20, 24, "asia"), window(2, 5, "lon"), window(8.5, 9, "nyor"), mid], axis=1)


def add_context(f, step_min, prev, levels):
    ny, h, tday = ny_parts(f.index)
    f["ny_h"], f["tday"], f["wd"] = h, tday, ny.dayofweek.to_numpy()
    f["ct_ns"] = f.index.asi8 + step_min * MIN_NS
    j = prev.join(levels, how="outer").reindex(tday)
    after_mid = h < 17
    for col in ("pdh", "pdl", "pdo", "pdc", "d1_atr", "d1_ema20"):
        f[col] = j[col].to_numpy()
    for col, ok in (("asia_hi", after_mid), ("asia_lo", after_mid), ("mid_open", after_mid),
                    ("lon_hi", after_mid & (h >= 5)), ("lon_lo", after_mid & (h >= 5)),
                    ("nyor_hi", after_mid & (h >= 9)), ("nyor_lo", after_mid & (h >= 9))):
        f[col] = np.where(ok, j[col].to_numpy(), np.nan)
    f["hi_since_mid"] = f["high"].where(after_mid).groupby(tday).cummax().to_numpy()
    f["lo_since_mid"] = f["low"].where(after_mid).groupby(tday).cummin().to_numpy()
    f["day_hi"] = f["high"].groupby(tday).cummax().to_numpy()
    f["day_lo"] = f["low"].groupby(tday).cummin().to_numpy()
    return f


def attach_h1(f, h1):
    hc = h1["close"]
    h = pd.DataFrame({"ct": h1.index + pd.Timedelta(hours=1)})
    h["h1_close"], h["h1_ema50"], h["h1_ema200"] = hc.to_numpy(), ema(hc, 50).to_numpy(), ema(hc, 200).to_numpy()
    h["h1_slope"] = h["h1_ema50"].diff(5)
    left = pd.DataFrame({"ct": pd.to_datetime(f["ct_ns"].to_numpy(), utc=True).as_unit("ns")})
    h["ct"] = h["ct"].dt.as_unit("ns")
    m = pd.merge_asof(left, h, on="ct", direction="backward")
    for col in ("h1_close", "h1_ema50", "h1_ema200", "h1_slope"):
        f[col] = m[col].to_numpy()
    return f


def build(m1, base_minutes=1):
    """Return dict with the base bars, m5 (when the base allows), m15, h1 and daily frames."""
    daily, prev = daily_frames(m1, 300 // base_minutes)
    levels = session_levels(m1)
    h1 = resample(m1, "1h")
    out = {"m1": m1, "h1": h1, "daily": daily}
    for name, rule, minutes in (("m5", "5min", 5), ("m15", "15min", 15)):
        if minutes < base_minutes:
            continue
        f = resample(m1, rule)
        f = add_context(f, minutes, prev, levels)
        f = add_indicators(f, minutes, with_supertrend=(name == "m15"))
        out[name] = attach_h1(f, h1)
    return out
