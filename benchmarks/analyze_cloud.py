import numpy as np, pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

H = Path(__file__).parent / "cloud"
arm = pd.read_csv(H / "arm_results.csv"); arm["arch"] = "ARM64"
x86 = pd.read_csv(H / "x86_results.csv"); x86["arch"] = "x86-64"
df = pd.concat([arm, x86], ignore_index=True)
df.to_csv(H / "all_cloud.csv", index=False)
rng = np.random.default_rng(7)
B = 10000

def mean_ci(x):
    x = np.asarray(x, float); n = len(x)
    return x.mean(), stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)

def boot_ratio(num, den):
    num, den = np.asarray(num, float), np.asarray(den, float)
    r = np.array([rng.choice(num, len(num)).mean() / rng.choice(den, len(den)).mean() for _ in range(B)])
    return num.mean() / den.mean(), *np.percentile(r, [2.5, 97.5])

rows = []; ratios = {}
for wl in ("io", "cpu"):
    for arch in ("ARM64", "x86-64"):
        d = df[(df.workload == wl) & (df.arch == arch)]
        p, v = d[d.model == "platform"], d[d.model == "virtual"]
        for m in ("throughput", "p50_ms", "p99_ms", "cpu_cores_used", "gc_ms", "gc_count"):
            pm, pc = mean_ci(p[m]); vm, vc = mean_ci(v[m])
            r, lo, hi = boot_ratio(v[m], p[m])
            rows.append(dict(workload=wl, arch=arch, metric=m, platform=pm, platform_ci=pc, virtual=vm, virtual_ci=vc, ratio=r, lo=lo, hi=hi,
                             cv_plat=p[m].std(ddof=1) / p[m].mean() * 100, cv_virt=v[m].std(ddof=1) / v[m].mean() * 100))
        ratios[(wl, arch)] = (v.throughput.values, p.throughput.values)
res = pd.DataFrame(rows); res.to_csv(H / "cloud_summary.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(res.round(3).to_string())

# Interaction: (virtual/platform on ARM) / (virtual/platform on x86), per workload, bootstrap
print("\nINTERACTION (ratio of ratios, throughput):")
inter = {}
for wl in ("io", "cpu"):
    va, pa = ratios[(wl, "ARM64")]; vx, px = ratios[(wl, "x86-64")]
    est = (va.mean() / pa.mean()) / (vx.mean() / px.mean())
    bs = [(rng.choice(va, len(va)).mean() / rng.choice(pa, len(pa)).mean()) / (rng.choice(vx, len(vx)).mean() / rng.choice(px, len(px)).mean()) for _ in range(B)]
    lo, hi = np.percentile(bs, [2.5, 97.5])
    inter[wl] = (est, lo, hi); print(wl, round(est, 3), [round(lo, 3), round(hi, 3)])

# Figure
fig, ax = plt.subplots(1, 2, figsize=(8, 3.6))
for k, wl in enumerate(("io", "cpu")):
    s = res[(res.workload == wl) & (res.metric == "throughput")].set_index("arch").loc[["ARM64", "x86-64"]]
    ax[k].bar([0, 1], s.ratio, yerr=[s.ratio - s.lo, s.hi - s.ratio], capsize=5, color=["#4C72B0", "#DD8452"], width=0.55)
    ax[k].axhline(1, color="k", lw=0.8, ls="--")
    ax[k].set_xticks([0, 1]); ax[k].set_xticklabels(["ARM64\n(Neoverse-N1)", "x86-64\n(EPYC 7742)"], fontsize=9)
    ax[k].set_title(("I/O-bound" if wl == "io" else "CPU-bound") + ": throughput ratio\n(virtual / platform)", fontsize=10)
plt.tight_layout(); plt.savefig(H / "fig_cloud.png", dpi=200)
