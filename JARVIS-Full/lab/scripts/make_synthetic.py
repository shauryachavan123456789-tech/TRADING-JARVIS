"""Generate fake XAUUSD M1 bars in the downloader's format, to test the lab
end to end without market data. The numbers it produces mean nothing.

    python lab/scripts/make_synthetic.py --out lab/data_synthetic --years 2019 2023
"""
import argparse
import os

import numpy as np
import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="lab/data_synthetic")
    ap.add_argument("--years", nargs=2, type=int, default=[2019, 2023])
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(42)

    idx = pd.date_range(f"{a.years[0]}-01-01", f"{a.years[1]}-12-31 23:59", freq="1min", tz="UTC")
    ny = idx.tz_convert("America/New_York")
    h, wd = ny.hour.to_numpy(), ny.dayofweek.to_numpy()
    open_ = ~((wd == 5) | ((wd == 4) & (h >= 17)) | ((wd == 6) & (h < 18)) | (h == 17))
    idx, h = idx[open_], h[open_]

    mult = np.select([(h >= 2) & (h < 5), (h >= 8) & (h < 11), (h >= 18) | (h < 2)], [1.4, 1.7, 0.6], 1.0)
    sigma = 0.00028 * mult
    ret = rng.standard_normal(len(idx)) * sigma + 0.0000004
    close = 1300 * np.exp(np.cumsum(ret))
    open_px = np.r_[close[0], close[:-1]]
    wick = np.abs(rng.standard_normal((2, len(idx)))) * sigma * close * 0.6
    high = np.maximum(open_px, close) + wick[0]
    low = np.minimum(open_px, close) - wick[1]
    df = pd.DataFrame({"ts": idx.as_unit("s").asi8, "open": open_px.round(3), "high": high.round(3),
                       "low": low.round(3), "close": close.round(3),
                       "volume": rng.gamma(2.0, 0.5 * mult).round(4)})
    years = idx.year
    for y in np.unique(years):
        path = os.path.join(a.out, f"XAUUSD_M1_{y}.csv.gz")
        df[years == y].to_csv(path, index=False)
        print(f"{y}: {int((years == y).sum()):,} bars -> {path}")


if __name__ == "__main__":
    main()
