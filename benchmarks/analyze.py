import sys, json
import numpy as np, pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent
df = pd.read_csv(HERE / "results.csv")
metrics = ["throughput", "p50_ms", "p95_ms", "p99_ms", "cpu_cores_used", "gc_count", "gc_ms", "peak_threads", "heap_used_mb"]

def ci(x):
    x = np.asarray(x, float)
    n = len(x)
    h = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan
    return x.mean(), h

def ratio_ci(v, p, B=10000, seed=1):
    """Ratio of means virtual/platform with bootstrap 95% CI."""
    rng = np.random.default_rng(seed)
    v, p = np.asarray(v, float), np.asarray(p, float)
    r = [rng.choice(v, len(v)).mean() / rng.choice(p, len(p)).mean() for _ in range(B)]
    return v.mean() / p.mean(), np.percentile(r, 2.5), np.percentile(r, 97.5)

out = {"n_runs": len(df), "runs_per_config": df.groupby(["workload", "model"]).size().to_dict().__repr__()}
rows = []
for wl in ("io", "cpu"):
    d = df[df.workload == wl]
    for m in metrics:
        pl, vt = d[d.model == "platform"][m], d[d.model == "virtual"][m]
        pm, ph = ci(pl); vm, vh = ci(vt)
        r, lo, hi = ratio_ci(vt, pl)
        w = stats.ttest_ind(vt, pl, equal_var=False)
        mw = stats.mannwhitneyu(vt, pl, alternative="two-sided")
        cv_p, cv_v = pl.std(ddof=1) / pl.mean() * 100, vt.std(ddof=1) / vt.mean() * 100
        rows.append(dict(workload=wl, metric=m, platform_mean=pm, platform_ci=ph, virtual_mean=vm, virtual_ci=vh,
                         ratio=r, ratio_lo=lo, ratio_hi=hi, welch_p=w.pvalue, mwu_p=mw.pvalue, cv_platform=cv_p, cv_virtual=cv_v))
res = pd.DataFrame(rows)
res.to_csv(HERE / "summary.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(res.round(4).to_string())
print(df.groupby(["workload", "model"]).size())

# Figure 1: throughput and p99 ratios
fig, ax = plt.subplots(1, 2, figsize=(8, 3.6))
for k, (metric, title) in enumerate((("throughput", "Throughput ratio (virtual / platform)"), ("p99_ms", "p99 latency ratio (virtual / platform)"))):
    s = res[res.metric == metric].set_index("workload").loc[["io", "cpu"]]
    x = np.arange(2)
    ax[k].bar(x, s.ratio, yerr=[s.ratio - s.ratio_lo, s.ratio_hi - s.ratio], capsize=5, color=["#4C72B0", "#DD8452"], width=0.55)
    ax[k].axhline(1, color="k", lw=0.8, ls="--")
    ax[k].set_xticks(x); ax[k].set_xticklabels(["I/O-bound", "CPU-bound"])
    ax[k].set_title(title, fontsize=10)
    if s.ratio.max() / max(s.ratio.min(), 1e-9) > 20:
        ax[k].set_yscale("log")
    ax[k].tick_params(labelsize=9)
plt.tight_layout()
plt.savefig(HERE / "fig1.png", dpi=200)
