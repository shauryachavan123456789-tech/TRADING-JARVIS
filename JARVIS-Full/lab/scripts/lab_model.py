"""Meta-labeling model: given a setup the rules already fired, predict whether
it ends in profit. Trained walk-forward by calendar year, so every prediction
comes from a model that only saw earlier trades.

Uses LightGBM when installed, otherwise scikit-learn's HistGradientBoosting
(the same histogram gradient-boosting idea).
"""
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score

try:
    import lightgbm as lgb
except ImportError:
    lgb = None
from sklearn.ensemble import HistGradientBoostingClassifier

DAY_NS = 86_400 * 1_000_000_000
FEATURES = ["strat", "hour", "wd", "atr_rel", "rsi_s", "ema200_s", "ema50_slope_s", "h1_s", "bbz_s", "ret16_s",
            "adx", "room_s", "back_s", "day_rng", "asia_rng", "risk_atr", "rr", "limit", "m5"]


def make_model():
    if lgb is not None:
        return lgb.LGBMClassifier(n_estimators=250, learning_rate=0.04, num_leaves=15, min_child_samples=40,
                                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
                                  random_state=7, verbose=-1)
    return HistGradientBoostingClassifier(max_iter=250, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=40,
                                          l2_regularization=1.0, categorical_features=[0], random_state=7)


def features(trades, m15, strat_ids):
    """Features known at decision time, signed by trade side so 'with the trend' looks the same both ways."""
    ct = m15["ct_ns"].to_numpy(np.int64)
    q = np.clip(np.searchsorted(ct, trades["t"].to_numpy(np.int64), "right") - 1, 16, len(ct) - 1)
    col = {c: m15[c].to_numpy(np.float64) for c in
           ("ny_h", "wd", "atr", "atr_rel", "rsi14", "close", "ema200", "ema50", "h1_close", "h1_ema50", "sma20",
            "sd20", "adx", "pdh", "pdl", "day_hi", "day_lo", "d1_atr", "asia_hi", "asia_lo")}
    s = trades["side"].to_numpy(np.float64)
    atr, close = col["atr"][q], col["close"][q]
    risk = np.abs(trades["price"].to_numpy() - trades["sl"].to_numpy())
    reward = np.abs(trades["tp"].to_numpy() - trades["price"].to_numpy())
    room = np.where(s > 0, col["pdh"][q] - close, close - col["pdl"][q]) / atr
    back = np.where(s > 0, close - col["pdl"][q], col["pdh"][q] - close) / atr
    return pd.DataFrame({
        "strat": trades["strat"].map({k: i for i, k in enumerate(strat_ids)}).to_numpy(),
        "hour": col["ny_h"][q] + 0.25,
        "wd": col["wd"][q],
        "atr_rel": col["atr_rel"][q],
        "rsi_s": s * (col["rsi14"][q] - 50),
        "ema200_s": s * (close - col["ema200"][q]) / atr,
        "ema50_slope_s": s * (col["ema50"][q] - col["ema50"][q - 10]) / atr,
        "h1_s": s * (col["h1_close"][q] - col["h1_ema50"][q]) / atr,
        "bbz_s": s * (close - col["sma20"][q]) / col["sd20"][q],
        "ret16_s": s * (close - col["close"][q - 16]) / atr,
        "adx": col["adx"][q],
        "room_s": room,
        "back_s": back,
        "day_rng": (col["day_hi"][q] - col["day_lo"][q]) / col["d1_atr"][q],
        "asia_rng": (col["asia_hi"][q] - col["asia_lo"][q]) / atr,
        "risk_atr": risk / atr,
        "rr": np.minimum(reward / risk, 10.0),
        "limit": (trades["kind"] == "limit").to_numpy(float),
        "m5": (trades["tf"] == "M5").to_numpy(float),
    })[FEATURES]


def _year_ns(y):
    return pd.Timestamp(f"{y}-01-01", tz="UTC").value


def _pick_threshold(p, r):
    """Probability cut that maximises mean R x sqrt(trades) on a validation year."""
    base = r.mean() * np.sqrt(len(r))
    best_tau, best = 0.0, base
    for tau in np.arange(0.30, 0.66, 0.025):
        keep = p >= tau
        if keep.sum() >= max(40, 0.2 * len(r)):
            score = r[keep].mean() * np.sqrt(keep.sum())
            if score > best:
                best_tau, best = float(tau), score
    return best_tau


def walk_forward(trades, X, first_year, last_year):
    y = (trades["r"] > 0).to_numpy(int)
    r = trades["r"].to_numpy(float)
    t, xt = trades["t"].to_numpy(np.int64), trades["exit_t"].to_numpy(np.int64)
    p_all, keep = np.full(len(trades), np.nan), np.zeros(len(trades), bool)
    log, last = [], None
    for Y in range(first_year, last_year + 1):
        tY, tN, tV = _year_ns(Y), _year_ns(Y + 1), _year_ns(Y - 1)
        train = xt < tY - 2 * DAY_NS                       # purge trades still open at the cut, 2-day embargo
        test = (t >= tY) & (t < tN)
        if train.sum() < 300 or test.sum() == 0:
            continue
        inner, val = xt < tV - 2 * DAY_NS, (t >= tV) & (t < tY)
        tau = 0.0
        if inner.sum() >= 300 and val.sum() >= 100:
            mi = make_model().fit(X[inner], y[inner])
            tau = _pick_threshold(mi.predict_proba(X[val])[:, 1], r[val])
        m = make_model().fit(X[train], y[train])
        p = m.predict_proba(X[test])[:, 1]
        p_all[test], keep[test] = p, p >= tau
        auc = roc_auc_score(y[test], p) if 0 < y[test].sum() < test.sum() else None
        log.append(dict(year=Y, train=int(train.sum()), test=int(test.sum()), threshold=round(tau, 3),
                        auc=None if auc is None else round(float(auc), 3),
                        kept=round(float(keep[test].mean()), 3),
                        base_exp=round(float(r[test].mean()), 4),
                        ml_exp=round(float(r[test][keep[test]].mean()), 4) if keep[test].any() else None))
        last = (m, test)
    importance = []
    if last is not None:
        m, test = last
        if 0 < y[test].sum() < test.sum():
            pi = permutation_importance(m, X[test], y[test], scoring="roc_auc", n_repeats=5, random_state=7)
            importance = sorted(([f, round(float(v), 4)] for f, v in zip(X.columns, pi.importances_mean)),
                                key=lambda x: -x[1])
    return p_all, keep, log, importance
