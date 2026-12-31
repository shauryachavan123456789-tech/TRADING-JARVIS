"""Write the forward test's current status into the roadmap page.

    python lab/scripts/publish_forward.py
"""
import html
import json
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PAGE = "jarvis-xauusd-roadmap.html"
S = json.load(open("lab/forward/status.json", encoding="utf-8"))
R = json.load(open("lab/results/results.json", encoding="utf-8"))
names = {s["id"]: s["name"] for s in R["strategies"]}
rules = S["rules"]
e = html.escape


def sg(x, d=3):
    return "–" if x is None else f"{x:+.{d}f}".replace("-", "−")


def label(v):
    return e(names[v[:3]]) + (" + H1 filter" if v.endswith("+H1") else "")


rows, pooled_rate = [], 0.0
order = sorted([v for v in S["baseline"] if v.endswith("+H1")], key=lambda v: -S["baseline"][v]["per_month"])
order += [v for v in ("S14",) if v in S["baseline"]]
for v in order:
    b, s = S["baseline"][v], S["variants"][v]
    pooled_rate += b["per_month"] if v.endswith("+H1") else 0
    rows.append(f'<tr><td><b>{label(v)}</b><span class="famtag">{e(v)}</span></td><td class="num">{sg(b["exp"])}</td><td class="num">{b["n"]}</td>'
                f'<td class="num">{b["per_month"]:.1f}</td><td class="num">{rules["min_trades"] / b["per_month"]:.0f} months</td>'
                f'<td class="num">{s["signals"]}</td><td class="num">{s["closed"]}</td><td class="num">{sg(s["exp"])}</td><td>{e(s["verdict"])}</td></tr>')
p = S["variants"]["All +H1"]
rows.append(f'<tr><td><b>All three, pooled</b><span class="famtag">with H1 filter</span></td><td class="num">–</td><td class="num">–</td>'
            f'<td class="num">{pooled_rate:.1f}</td><td class="num">{rules["min_trades"] / pooled_rate:.1f} months</td><td class="num">{p["signals"]}</td>'
            f'<td class="num">{p["closed"]}</td><td class="num">{sg(p["exp"])}</td><td>{e(p["verdict"])}</td></tr>')
m15, h1 = S["models"]["M15"], S["models"]["H1"]


def skill(d):
    return f"{d['candles']:,} candles logged, {d.get('resolved', 0):,} with known outcomes" + (
        f", direction AUC {d['direction_auc']:.3f}" if d.get("direction_auc") else "") + (
        f", range R² {d['range_r2']:.2f}" if d.get("range_r2") is not None else "")


block = f"""<!-- forward:start -->
<section class="mod" id="forward">
  <div class="wrap">
    <div class="mod-head">
      <p class="eyebrow">Forward test</p>
      <h2>Live on your demo, read-only</h2>
      <p class="lede">Backtests can flatter. This watches gold live, logs every signal from the candidates as it happens, and follows each one as a virtual trade. It can't place orders: MT5's order functions are disabled when it starts. Started {e(S['started'])}; status as of the {e(S['last_candle'])} candle.</p>
    </div>
    <div class="results">
      <div class="tbl scrollx mm">
        <table>
          <thead><tr><th>Candidate</th><th>Backtest 2025–26 R/trade</th><th>Backtest trades</th><th>Expected per month</th><th>Time to {rules['min_trades']} trades</th><th>Live signals</th><th>Live closed</th><th>Live R/trade</th><th>Status</th></tr></thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
      <p class="note">Plain London breakout is tracked too, as a control for the filter. These trade counts matter: the 3-month check gives a read on the pooled group, but the individual candidates need much longer to prove anything alone.</p>

      <div class="grid2 after">
        <div class="labbox">
          <h3>Rules fixed before any live data</h3>
          <ul class="ticks">
            <li><span><b>Candidates are locked.</b> OTE retracement, Bollinger reversion (Asia) and London breakout, each with and without the H1 filter.</span></li>
            <li><span><b>Pass.</b> At least {rules['min_trades']} closed trades and {rules['review_months']} months, a positive result after costs, and profit factor ≥ {rules['min_pf']}.</span></li>
            <li><span><b>Flag.</b> Any variant that falls {rules['flag_drawdown_r']:.0f}R below its peak.</span></li>
            <li><span><b>Frozen models.</b> The market models can't change during the test; the monitor stops if their files do.</span></li>
            <li><span><b>Append-only log.</b> Each signal is saved when it appears and never rewritten. Signals found after a gap are flagged late.</span></li>
          </ul>
        </div>
        <div class="labbox">
          <h3>Checks before going live</h3>
          <ul class="ticks">
            <li><span><b>Replay test.</b> Stepping through 6 weeks of candles as if live, all 57 signals and all 32 virtual trades matched the backtest exactly.</span></li>
            <li><span><b>Orders blocked.</b> Calling the order function raises an error, confirmed in a test.</span></li>
            <li><span><b>Back-dated trial.</b> Late flags, H1 agreement, trade outcomes and repeated candles all behaved, in a separate folder that was then deleted.</span></li>
          </ul>
          <p class="note">Market models live: M15: {skill(m15)}. H1: {skill(h1)}.</p>
        </div>
      </div>

      <div class="codebox">
        <div class="codebar"><span>PowerShell, from the folder that holds lab. MT5 must be open and logged in.</span><button class="btn" type="button" data-copy="code-fw">Copy</button></div>
<pre id="code-fw"><span class="c"># See results so far</span>
python lab\\scripts\\forward_test.py --report

<span class="c"># Restart the monitor (or double-click lab\\start_forward_test.bat)</span>
python -u lab\\scripts\\forward_test.py

<span class="c"># Refresh this page section, then ask Claude to publish it</span>
python lab\\scripts\\publish_forward.py</pre>
      </div>
    </div>
  </div>
</section>
<!-- forward:end -->

"""

page = open(PAGE, encoding="utf-8").read()
if "<!-- forward:start -->" in page:
    page = re.sub(r"<!-- forward:start -->.*?<!-- forward:end -->\n\n", lambda m: block, page, flags=re.S)
else:
    m = '<section class="mod" id="filters">'
    assert page.count(m) == 1
    page = page.replace(m, block + m)
    n = '<a href="#market">Model</a>'
    assert page.count(n) == 1
    page = page.replace(n, n + '\n      <a href="#forward">Forward</a>')
open(PAGE, "w", encoding="utf-8").write(page)
print(f"forward section written, page {len(page.encode()):,} bytes")
