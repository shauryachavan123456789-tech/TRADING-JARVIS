"""Write lab results into the roadmap page (jarvis-xauusd-roadmap.html).

Replaces the block between <!-- lab-results:start --> and <!-- lab-results:end -->
(or the "waiting for data" block on first run) and fills the catalog's Result
column, so every number on the page comes from results.json / robustness.json.

    python lab/scripts/publish_results.py
"""
import html
import json
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PAGE = "jarvis-xauusd-roadmap.html"
R = json.load(open("lab/results/results.json", encoding="utf-8"))
ROB = json.load(open("lab/results/robustness.json", encoding="utf-8"))
META = json.load(open("lab/data_mt5/mt5_meta.json", encoding="utf-8"))
e = html.escape

STATUS = {"keep": ("Keep", "keep"), "watch": ("Watch", "watch"), "failed out-of-sample": ("Failed 2025–26", "fail"),
          "drop": ("Drop", "drop")}
rows = R["strategies"]
by_id = {s["id"]: s for s in rows}
rob = {r["id"]: r for r in ROB["rows"]}
split_year = R["settings"]["split"][:4]
is_label = f"{R['data']['start'][:4]}–{int(split_year) - 1 - 2000:02d}"
oos_label = f"{split_year}–{R['data']['end'][2:4]}"
TF = R["data"].get("fill_tf", "M15")
STATUS["failed out-of-sample"] = (f"Failed {oos_label}", "fail")


def fr(x, plus=True, d=3):
    if x is None:
        return "–"
    return (f"{x:+.{d}f}" if plus else f"{x:.{d}f}").replace("-", "−")


def pct(x):
    return "–" if x is None else f"{x * 100:.0f}%"


# ---------------------------------------------------------------- leaderboard rows
order = sorted(rows, key=lambda s: -(s["filtered"]["oos"]["exp"] if s["filtered"]["oos"]["n"] else -9))
scale = max(abs(s["filtered"]["oos"]["exp"] or 0) for s in rows) or 1
lead = []
for s in order:
    i, o, ml = s["filtered"]["is_"], s["filtered"]["oos"], s["ml_oos"]
    label, cls = STATUS[s["status"]]
    w = min(abs(o["exp"] or 0) / scale * 50, 50)
    side = "pos" if (o["exp"] or 0) >= 0 else "neg"
    lead.append(
        f'<tr><td class="sid">{s["id"]}</td><td><b>{e(s["name"])}</b><span class="famtag">{e(s["family"])}</span></td>'
        f'<td><span class="st {cls}">{label}</span></td>'
        f'<td class="num">{fr(i["exp"])}</td>'
        f'<td class="barcell"><span class="dbar" aria-hidden="true"><i class="{side}" style="width:{w:.1f}%"></i></span>'
        f'<span class="num">{fr(o["exp"])}</span></td>'
        f'<td class="num">{pct(o["wr"])}</td><td class="num">{fr(o["pf"], plus=False, d=2)}</td>'
        f'<td class="num">{o["n"]}</td><td class="num">{fr(ml["exp"]) if ml["n"] >= 15 else "–"}</td></tr>')

# ---------------------------------------------------------------- headline numbers
n_run = len(rows)
passed = [s for s in rows if s["status"] == "keep"]
best = order[0]
hw = max(rows, key=lambda s: s["filtered"]["oos"]["wr"] or 0)
wf = R["model"]["walk_forward"]
import pandas as pd
t = pd.read_csv("lab/results/trades.csv.gz", parse_dates=["time"])
oos_t = t[t["time"] >= R["settings"]["split"]]
pool_base, pool_ml = oos_t["r"].mean(), oos_t[oos_t["ml_keep"]]["r"].mean()
aucs = "–".join(sorted({f"{d['auc']:.2f}" for d in wf if d["auc"]}))
ties = max(r["chosen"]["tie_share"] for r in ROB["rows"])
low_gain = max(r["chosen"]["oos_low_cost"]["exp"] - r["chosen"]["oos"]["exp"] for r in ROB["rows"])
fail_is = [s for s in rows if s["status"] == "failed out-of-sample"]
losers = [s for s in rows if (s["filtered"]["is_"]["exp"] or 0) < -0.1 and (s["filtered"]["oos"]["exp"] or 0) < -0.1]
skipped = [x for x in R.get("skipped", [])]

verdict_h = ("None of the " + str(n_run) + " passed both periods") if not passed else \
    f"{len(passed)} of {n_run} passed both periods"
fail_txt = ""
if fail_is:
    f0 = fail_is[0]
    fail_txt = (f" Only {e(f0['name'])} passed the {is_label} selection test "
                f"({fr(f0['filtered']['is_']['exp'], d=2)}R per trade), then averaged "
                f"{fr(f0['filtered']['oos']['exp'], d=2)}R per trade in {oos_label}.")
summary = (f"{n_run} strategies ran on {R['data']['m15_bars']:,} M15 bars of {e(META['broker'])} demo data "
           f"({R['data']['start']} to {R['data']['end']}), with fills simulated on {TF} candles and "
           f"{R['settings']['cost_bp']:g} bp of price charged per trade.{fail_txt}"
           + (f" The {len(skipped)} M5 strategies were skipped: MT5 holds only about 17 months of M5, too short for this two-period test." if skipped else ""))

stats = [
    (f"{len(passed)} / {n_run}", "passed selection and out-of-sample"),
    (f"{fr(best['filtered']['oos']['exp'], d=2)}R", f"best {oos_label} result per trade: {e(best['name'])}, {best['filtered']['oos']['n']} trades"),
    (pct(hw["filtered"]["oos"]["wr"]), f"highest win rate ({e(hw['name'])}), still {fr(hw['filtered']['oos']['exp'], d=2)}R per trade"),
    (aucs, f"model AUC; pooled {oos_label} result {fr(pool_base, d=3)}R → {fr(pool_ml, d=3)}R with the filter"),
]
stats_html = "".join(f"<div><b>{v}</b><span>{k}</span></div>" for v, k in stats)

yrs = sorted(best["by_year"].items(), key=lambda kv: int(kv[0]))
yr = " · ".join(f"{y}: {fr(v, d=2)}R" for y, v in yrs)
rises = 0
for (_, prev_v), (_, next_v) in zip(reversed(yrs[:-1]), reversed(yrs[1:])):
    if prev_v is None or next_v is None or next_v <= prev_v:
        break
    rises += 1
rise_txt = f" Its yearly result has risen {rises} times in a row." if rises >= 2 else ""
best_oos = t[(t["strat"] == best["id"]) & (t["time"] >= R["settings"]["split"])]
side_r = best_oos.groupby("side")["r"].mean()
both_txt = f" Longs and shorts both made money in {oos_label}." if len(side_r) == 2 and (side_r > 0).all() else ""


def passes(c, is_key="is_", oos_key="oos"):
    i, o = c[is_key], c[oos_key]
    return (i["n"] >= 40 and i["exp"] >= 0.05 and i["pf"] >= 1.10
            and o["n"] >= 25 and o["exp"] > 0 and o["pf"] >= 1.05)


pass_opt = [r["id"] for r in ROB["rows"] if passes(r["chosen"], "is_optimistic", "oos_optimistic")]
pass_low = [r["id"] for r in ROB["rows"] if passes(r["chosen"], "is_", "oos_low_cost")]
v1 = [r["variants"]["1.0"]["oos"] for r in ROB["rows"] if "1.0" in r["variants"] and r["variants"]["1.0"]["oos"]["n"]]
wr1, exp1 = sum(m["wr"] for m in v1) / len(v1), sum(m["exp"] for m in v1) / len(v1)
ml_verdict = "That isn't an edge." if pool_ml <= 0 else "Positive, but it needs confirming on later data."
worst = order[-1]
feature = []
for s_ in [best, hw] + fail_is + [order[1], worst]:
    if s_["id"] not in feature:
        feature.append(s_["id"])
feature = feature[:4]
losers_txt = ", ".join(e(s["name"]) for s in losers)

# ---------------------------------------------------------------- chart data
months = sorted({m for s in rows for m, _ in s["equity"]})
chart = dict(split=R["settings"]["split"][:7], months=months,
             pts=[dict(id=s["id"], name=s["name"], wr=s["filtered"]["oos"]["wr"], exp=s["filtered"]["oos"]["exp"],
                       n=s["filtered"]["oos"]["n"]) for s in rows if s["filtered"]["oos"]["n"]],
             eq={k: dict(name=by_id[k]["name"], is_=by_id[k]["filtered"]["is_"]["exp"],
                         oos=by_id[k]["filtered"]["oos"]["exp"], wr=by_id[k]["filtered"]["oos"]["wr"],
                         pts=by_id[k]["equity"]) for k in feature},
             highlight=best["id"], notes={best["id"]: "best", hw["id"]: "highest win rate", worst["id"]: "worst"})

history_step = ""
if False:
    history_step = ('            <li><b>Get longer history</b><span>Set MT5 Max bars in chart to Unlimited, then rerun with '
                    f'M1 fills and the {len(skipped)} M5 strategies.</span></li>\n')
block = f"""<!-- lab-results:start -->
    <div class="results" id="lab-results">
      <div class="verdict">
        <p class="eyebrow">Results · {e(META['broker'])} demo · XAUUSD {TF} · {R['data']['start']} to {R['data']['end']}</p>
        <h3>{verdict_h}</h3>
        <p>{summary}</p>
        <div class="vstats">{stats_html}</div>
      </div>

      <div class="charts">
        <figure class="chart-card">
          <figcaption><b>Win rate vs result per trade, {oos_label}</b><span>Each dot is one strategy. Above the line made money after costs.</span></figcaption>
          <div class="scrollx"><svg id="ch-scatter" class="chart" viewBox="0 0 560 330" role="img" aria-label="Scatter of {oos_label} win rate against expectancy for {n_run} strategies; the table below lists every value"></svg></div>
        </figure>
        <figure class="chart-card">
          <figcaption><b>Cumulative R, month by month</b><span>Shared scale. Left of the line: selection period. Right: out-of-sample.</span></figcaption>
          <div class="multiples" id="ch-multiples"></div>
        </figure>
      </div>
      <div class="tip" id="ch-tip" role="status" hidden></div>

      <div class="tbl scrollx lead">
        <table>
          <thead><tr><th>ID</th><th>Strategy</th><th>Status</th><th>{is_label} R/trade</th><th>{oos_label} R/trade</th>
          <th>{oos_label} win rate</th><th>Profit factor</th><th>Trades</th><th>With model</th></tr></thead>
          <tbody>
{chr(10).join('            ' + x for x in lead)}
          </tbody>
        </table>
      </div>
      <p class="note">R/trade is the average result per trade in units of risk, after costs. Win rate, profit factor and trades are for {oos_label}. "With model" is the {oos_label} result of the setups the walk-forward model kept (shown when it kept at least 15).</p>

      <div class="grid2 after">
        <div class="labbox">
          <h3>Is the verdict an artefact? Stress tests</h3>
          <ul class="ticks">
            <li><span><b>Tie rule.</b> At most {ties:.0%} of any strategy's trades had stop and target inside one {TF} bar. Scoring those as wins {'leaves none passing' if not pass_opt else 'lets ' + ', '.join(pass_opt) + ' pass'}.</span></li>
            <li><span><b>Lower cost.</b> At this demo's measured {META['suggested_cost_bp']:.2f} bp (${META['median_spread_usd']:.2f} spread + ${META['commission_usd']:.2f} commission), the best improvement is {fr(low_gain, d=2)}R per trade. {'Still none pass' if not pass_low else ', '.join(pass_low) + ' pass'}.</span></li>
            <li><span><b>Target size.</b> Choosing each strategy's target from 1R, 1.5R, 2R or 3R on {is_label} only: {('still none pass' if not ROB['passed'] else ', '.join(ROB['passed']) + ' pass')}. At 1R, strategies average {wr1:.0%} wins and {fr(exp1, d=2)}R per trade.</span></li>
            <li><span><b>Model filter.</b> AUC {aucs} in each test year. It keeps {min((d['kept'] for d in wf), default=0):.0%}–{max((d['kept'] for d in wf), default=0):.0%} of setups and moves the pooled {oos_label} result from {fr(pool_base, d=3)}R to {fr(pool_ml, d=3)}R. {ml_verdict}</span></li>
          </ul>
        </div>
        <div class="labbox">
          <h3>What to do with this</h3>
          <ol class="path">
            <li class="edge"><b>Forward-test {e(best['name'])} on demo</b><span>{yr}.{rise_txt}{both_txt} Run it for 3 months before trusting it.</span></li>
{history_step}            <li class="gate"><b>Retire the clear losers</b><span>{losers_txt} lost more than 0.1R per trade in both periods.</span></li>
            <li><b>Build new ideas from what held up</b><span>Test variants of {e(best['name'])} on {is_label} only, then score them once on {oos_label}.</span></li>
          </ol>
        </div>
      </div>

      <div class="codebox">
        <div class="codebar"><span>Reproduce: PowerShell, MT5 open and logged in</span><button class="btn" type="button" data-copy="code-lab-run">Copy</button></div>
<pre id="code-lab-run"><span class="c"># 1. Pull {TF} gold from MT5 (read-only)</span>
python lab\\scripts\\fetch_mt5.py --tf {TF} --out lab\\data_mt5

<span class="c"># 2. Backtest, model and picks, then the stress tests</span>
python lab\\scripts\\run_lab.py --data lab\\data_mt5 --tf {TF} --split {R['settings']['split']} --out lab\\results
python lab\\scripts\\robustness.py --data lab\\data_mt5 --tf {TF} --split {R['settings']['split']}

<span class="c"># 3. Refresh this page from the results</span>
python lab\\scripts\\publish_results.py</pre>
      </div>
      <script type="application/json" id="lab-json">{json.dumps(chart, ensure_ascii=False, separators=(",", ":"))}</script>
    </div>
<!-- lab-results:end -->"""

page = open(PAGE, encoding="utf-8").read()
if "<!-- lab-results:start -->" in page:
    page = re.sub(r"<!-- lab-results:start -->.*?<!-- lab-results:end -->", lambda m: block, page, flags=re.S)
else:
    a = page.index('    <div class="pending" id="lab-results">')
    b = page.index("  </div>\n</section>", a)
    page = page[:a] + block + "\n" + page[b:]

# run details in the "How a strategy earns a place" box
split_ts, end_ts = pd.Timestamp(R["settings"]["split"]), pd.Timestamp(R["data"]["end"])
sel_end = (split_ts - pd.Timedelta(days=1)).strftime("%b %Y")
sel_txt = f"This run: {pd.Timestamp(R['data']['start']).strftime('%b %Y')} – {sel_end}"
oos_txt = f"This run: {split_ts.strftime('%b %Y')} – {end_ts.day} {end_ts.strftime('%b %Y')}"
fill_txt = f"This run fills trades on {TF} bars from your MT5 demo."
page = re.sub(r"(profit factor ≥ 1\.10\. )This run: [^<]*", lambda m: m.group(1) + sel_txt, page)
page = re.sub(r"(profit factor ≥ 1\.05\. )This run: [^<]*", lambda m: m.group(1) + oos_txt, page)
page = re.sub(r"This run fills trades on [^.]*\.", lambda m: fill_txt, page)

# catalog result cells
for s in rows:
    label, cls = STATUS[s["status"]]
    o = s["filtered"]["oos"]
    cell = f'<span class="st {cls}">{label}</span><span class="cres">{fr(o["exp"], d=2)}R · {pct(o["wr"])} wins</span>'
    page, n = re.subn(rf'(<td class="sid">{s["id"]}</td>.*?<td>)(?:<span class="pill pend">Not run</span>|<span class="st .*?</span>(?:<span class="cres">.*?</span>)?)(</td></tr>)',
                      lambda m: m.group(1) + cell + m.group(2), page, count=1, flags=re.S)
    assert n == 1, s["id"]
for sid in skipped:
    page, n = re.subn(rf'(<td class="sid">{sid}</td>.*?<td>)(?:<span class="pill pend">Not run</span>|<span class="st .*?</span>(?:<span class="cres">.*?</span>)?)(</td></tr>)',
                      lambda m: m.group(1) + '<span class="st skip">Skipped</span><span class="cres">too little M5 history</span>' + m.group(2),
                      page, count=1, flags=re.S)
open(PAGE, "w", encoding="utf-8").write(page)
print(f"page updated: {n_run} strategies, picks {R['picks'] or 'none'}, {len(page.encode()):,} bytes")
