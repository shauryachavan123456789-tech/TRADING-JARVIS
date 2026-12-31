"""Write the market model results into the roadmap page.

Replaces the block between <!-- market:start --> and <!-- market:end -->, or
adds it before the Filters section on first run.

    python lab/scripts/publish_market.py
"""
import html
import json
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PAGE = "jarvis-xauusd-roadmap.html"


def jl(name):
    return json.load(open(f"lab/results/{name}.json", encoding="utf-8"))


M, H, C, A, R = jl("market_M15"), jl("market_H1"), jl("combined"), jl("audit_H1"), jl("results")
e = html.escape
names = {s["id"]: s["name"] for s in R["strategies"]}
mc, hc, ht = M["scorecard"], H["scorecard"], H["trading"]


def sg(x, d=3):
    return "–" if x is None else f"{x:+.{d}f}".replace("-", "−")


def n(x):
    return f"{x:,}"


years_up = sum(1 for v in hc["by_year"].values() if v["auc"] and v["auc"] > 0.5)
years_all = len(hc["by_year"])
look_ok = not M["checks"]["lookahead"]["changed"] and not A["lookahead"]["changed"]
chance = C["chance"]
passed = C["passed"]

rows_score = "".join(
    f'<tr><td><b>{name}</b><span class="famtag">{e(note)}</span></td><td class="num">{n(d["candles"])}</td><td class="num">{d["features"]}</td>'
    f'<td class="num">{d["scorecard"]["direction_auc"]:.3f}</td><td class="num">{d["scorecard"]["next_auc"]:.3f}</td>'
    f'<td class="num">{d["scorecard"]["trend_auc"]:.3f}</td><td class="num">{d["scorecard"]["range_r2"]:.2f}</td></tr>'
    for name, note, d in (("M15 model", f"gold + 7 related markets, tested {M['first_test'][:4]}–{M['end'][:4]}", M),
                          ("H1 model", f"gold only, tested {H['first_test'][:4]}–{H['end'][:4]}", H)))

imp_m = {d["group"]: d for d in M["importance"]}
imp_h = {d["group"]: d for d in H["importance"]}
fam = sorted(imp_m, key=lambda g: -imp_m[g]["range"])
scale = max(max(d["range"] for d in M["importance"]), max(d["range"] for d in H["importance"])) or 1


def bar(v):
    w = max(v, 0) / scale * 100
    return f'<span class="ibar"><i style="width:{w:.0f}%"></i></span><span class="num">{sg(v)}</span>'


rows_imp = "".join(
    f'<tr><td><b>{e(g)}</b></td><td class="num">{imp_m[g]["features"]}</td><td class="barcell">{bar(imp_m[g]["range"])}</td>'
    f'<td class="num">{sg(imp_m[g]["direction"])}</td>'
    f'<td class="barcell">{bar(imp_h[g]["range"]) if g in imp_h else "–"}</td>'
    f'<td class="num">{sg(imp_h[g]["direction"]) if g in imp_h else "–"}</td></tr>' for g in fam)

eras = ["2013-18", "2019-22", "2023-26"]


def era_cell(c):
    if not c["n"]:
        return "–"
    return f'<span class="num">{sg(c["exp"])}R</span><span class="famtag">{n(c["n"])} trades · t {sg(c["t"], 1)}</span>'


rows_tau = "".join(f'<tr><td class="num">{r["threshold"]:.2f}</td>' + "".join(f"<td>{era_cell(r[x])}</td>" for x in eras) + "</tr>"
                   for r in H["sensitivity"])

by_id = {s["id"]: s for s in C["strategies"]}
show = passed + [x for x in ("S14",) if x not in passed]


def cmb(sid):
    s = by_id[sid]
    a, g = s["all"], s["agree"]
    tag = '<span class="st watch">Passes with filter</span>' if s["passes_agree"] else '<span class="st">Fails 2022–24</span>'
    return (f'<tr><td class="sid">{sid}</td><td><b>{e(names[sid])}</b></td><td class="num">{sg(a["is_"]["exp"])}</td><td class="num">{sg(g["is_"]["exp"])}</td>'
            f'<td class="num">{sg(a["oos"]["exp"])}</td><td class="num">{sg(g["oos"]["exp"])}</td><td class="num">{g["oos"]["n"]}</td><td>{tag}</td></tr>')


pool = C["pool"]
rows_cmb = "".join(cmb(s) for s in show) + (
    f'<tr><td class="sid">All</td><td><b>All 21, pooled</b></td><td class="num">{sg(pool["all"]["is_"]["exp"])}</td><td class="num">{sg(pool["agree"]["is_"]["exp"])}</td>'
    f'<td class="num">{sg(pool["all"]["oos"]["exp"])}</td><td class="num">{sg(pool["agree"]["oos"]["exp"])}</td><td class="num">{n(pool["agree"]["oos"]["n"])}</td><td></td></tr>')
passed_names = " and ".join(e(names[x]) for x in passed) or "none"

read = dict(M15=M["read"], H1=H["read"])
chart = dict(auc=[[int(y), round(v["auc"], 3)] for y, v in sorted(hc["by_year"].items(), key=lambda kv: int(kv[0]))],
             hours=[[d["hour"], d["range_bp"]] for d in M["hourly"]])
peak = max(M["hourly"], key=lambda d: d["range_bp"])
last_years = " · ".join(f'{y}: {sg(ht["by_year"][y]["exp"], 2)}R ({ht["by_year"][y]["n"]})' for y in ("2023", "2024", "2025", "2026") if y in ht["by_year"])
top = hc["calibration"][-1]["up"]
bottom = hc["calibration"][0]["up"]

block = f"""<!-- market:start -->
<section class="mod" id="market">
  <div class="wrap">
    <div class="mod-head">
      <p class="eyebrow">Market model</p>
      <h2>A model that studies every candle</h2>
      <p class="lede">The strategy lab only looked at trade setups. This model reads every closed gold candle, {n(M['candles'] + H['candles'])} in all: M15 since {M['start'][:4]} and H1 since {H['start'][:4]}. Each candle gets up to {M['features']} measurements, then the model learns what happened next. Every score below comes from candles the model hadn't seen when it was trained.</p>
    </div>

    <div class="results">
      <div class="verdict">
        <p class="eyebrow">Result</p>
        <h3>It learned how far gold moves much better than which way</h3>
        <p>Predicting the size of the next move works well. Predicting direction is weak, but the H1 edge showed up in every test year. On its own that edge is too thin to trade yet, and it needs confirming on live demo data. Trading the M15 model directly lost money: {n(M['trading']['n'])} trades at {sg(M['trading']['exp'])}R per trade.</p>
        <div class="vstats">
          <div><b>{hc['range_r2']:.2f}</b><span>H1 range R²; {mc['range_r2']:.2f} on M15. Clear skill at sizing the next move</span></div>
          <div><b>{hc['direction_auc']:.3f}</b><span>H1 direction AUC; {mc['direction_auc']:.3f} on M15. A coin flip is 0.500</span></div>
          <div><b>{years_up} of {years_all}</b><span>test years with H1 direction AUC above 0.50</span></div>
          <div><b>{sg(ht['exp'])}R</b><span>H1 trading after real costs, {n(ht['n'])} trades, profit factor {ht['pf']:.2f}</span></div>
        </div>
      </div>

      <div class="tbl scrollx mm">
        <table>
          <thead><tr><th>Model</th><th>Candles</th><th>Features</th><th>Direction AUC</th><th>Next candle AUC</th><th>Trend or chop AUC</th><th>Range R²</th></tr></thead>
          <tbody>{rows_score}</tbody>
        </table>
      </div>
      <p class="note">AUC: 0.50 is a coin flip, 1.00 is perfect. R²: 0 means no better than guessing the average move, 1 is perfect. Direction means which comes first within the next {M['horizon_bars']} M15 or {H['horizon_bars']} H1 candles: {M['barrier_atr']} ATR up, {M['barrier_atr']} ATR down, or neither.</p>

      <div class="charts">
        <figure class="chart-card">
          <figcaption><b>H1 direction skill by year</b><span>Bars rise from 0.50, a coin flip. Each year was tested on a model trained only on earlier years.</span></figcaption>
          <div class="scrollx"><svg id="ch-auc" class="chart" viewBox="0 0 560 280" role="img" aria-label="H1 direction AUC by year from {chart['auc'][0][0]} to {chart['auc'][-1][0]}, above 0.50 in {years_up} of {years_all} years"></svg></div>
        </figure>
        <figure class="chart-card">
          <figcaption><b>Average M15 candle by New York hour</b><span>Size in basis points of price. What the model learned about gold's day: most of the range comes around {peak['hour']:02d}:00.</span></figcaption>
          <div class="scrollx"><svg id="ch-hours" class="chart" viewBox="0 0 560 280" role="img" aria-label="Average M15 candle size by New York hour, largest at {peak['hour']:02d}:00 with {peak['range_bp']:.0f} basis points"></svg></div>
        </figure>
      </div>
      <div class="tip" id="mm-tip" role="status" hidden></div>

      <div class="grid2 after">
        <div class="labbox">
          <h3>Why these numbers can be trusted</h3>
          <ul class="ticks">
            <li><span><b>No future data.</b> Every feature was recomputed with later candles removed. {'None changed' if look_ok else 'Some changed'} on M15 or H1.</span></li>
            <li><span><b>Shuffled labels.</b> With answers scrambled, direction AUC falls to {M['checks']['shuffled_labels_auc']:.3f} on M15 and {A['shuffled_auc']:.3f} on H1, about a coin flip.</span></li>
            <li><span><b>Walk-forward.</b> M15 retrained every {M['retrain_months']} months, H1 every {H['retrain_months']} months. Overlapping answers are removed from training, with a 1-day gap.</span></li>
            <li><span><b>Real costs.</b> Each trade pays this demo's spread plus $0.07, or 1 bp of price if that's higher.</span></li>
          </ul>
        </div>
        <div class="labbox">
          <h3>Confidence matters</h3>
          <p>On H1, when the model leaned hardest up, price went up first {top:.0%} of the time. When it leaned hardest down, only {bottom:.0%}. Results below use fixed confidence levels, nothing chosen after the fact.</p>
          <div class="tbl scrollx inner">
            <table>
              <thead><tr><th>Confidence</th><th>2013–18</th><th>2019–22</th><th>2023–26</th></tr></thead>
              <tbody>{rows_tau}</tbody>
            </table>
          </div>
          <p class="note">Result per trade after costs, H1. Sample sizes shrink quickly at high confidence, and t below 2 is not conclusive. Trading at a threshold picked from the prior 3 years: {last_years} (trades in brackets).</p>
        </div>
      </div>

      <div class="labbox">
        <h3>Does it improve the strategies?</h3>
        <p>One rule, fixed in advance: take a strategy's M15 trade only when the H1 model agrees on direction. {len(passed)} of 21 then pass both periods: {passed_names}. Pooled results barely move, and only {C['improved']} of 21 improved in {C['split'][:4]}–26, so this is no general fix. As a chance check, a coin-flip filter reached {len(passed)} or more passes in {chance['share_at_least']:.1%} of {n(chance['sims'])} runs. That's encouraging, but not proof.</p>
        <div class="tbl scrollx inner lead">
          <table>
            <thead><tr><th>ID</th><th>Strategy</th><th>2022–24 all</th><th>With filter</th><th>2025–26 all</th><th>With filter</th><th>Trades</th><th>Status</th></tr></thead>
            <tbody>{rows_cmb}</tbody>
          </table>
        </div>
        <p class="note">R per trade after costs. Trades = 2025–26 trades with the filter. Small samples: treat these as candidates for a demo forward-test, not proven strategies.</p>
      </div>

      <div class="tbl scrollx mm">
        <table>
          <thead><tr><th>Feature family</th><th>Features</th><th>M15: range</th><th>M15: direction</th><th>H1: range</th><th>H1: direction</th></tr></thead>
          <tbody>{rows_imp}</tbody>
        </table>
      </div>
      <p class="note">Skill lost when a whole family is scrambled on the latest test block: R² for range, AUC for direction. Bigger means it matters more. Volatility, time of day and ICT levels drive the M15 range forecast. Single-block direction values are noisy, and negative values mean no measurable help. Candle shape adds little once the rest is known.</p>

      <div class="grid2 after">
        <div class="codebox">
          <div class="codebar"><span>Sample get_market_read, not a trade signal</span><button class="btn" type="button" data-copy="code-read">Copy</button></div>
<pre id="code-read">{e(json.dumps(read, indent=1))}</pre>
        </div>
        <div class="codebox">
          <div class="codebar"><span>Reproduce: PowerShell, MT5 open and logged in</span><button class="btn" type="button" data-copy="code-mm-run">Copy</button></div>
<pre id="code-mm-run"><span class="c"># 1. Pull gold + related markets (read-only)</span>
python lab\\scripts\\fetch_context.py --out lab\\data_ctx

<span class="c"># 2. Train and test both models</span>
python lab\\scripts\\market_model.py --tf M15 --checks
python lab\\scripts\\market_model.py --tf H1
python lab\\scripts\\audit_h1.py

<span class="c"># 3. Test the filter on the strategies, refresh this page</span>
python lab\\scripts\\combine_model.py --split 2025-01-01
python lab\\scripts\\publish_market.py</pre>
        </div>
      </div>
      <script type="application/json" id="market-json">{json.dumps(chart, separators=(",", ":"))}</script>
    </div>
  </div>
</section>
<!-- market:end -->

"""

page = open(PAGE, encoding="utf-8").read()
if "<!-- market:start -->" in page:
    page = re.sub(r"<!-- market:start -->.*?<!-- market:end -->\n\n", lambda m: block, page, flags=re.S)
else:
    m = '<section class="mod" id="filters">'
    assert page.count(m) == 1
    page = page.replace(m, block + m)
open(PAGE, "w", encoding="utf-8").write(page)
print(f"market section written, page {len(page.encode()):,} bytes")
