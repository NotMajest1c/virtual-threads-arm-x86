"""Analysis for the v2 cloud experiments. Usage: python analyze_v2.py <dir with arm_v2.csv and x86_v2.csv>"""
import sys
import numpy as np, pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

D = Path(sys.argv[1])
arm = pd.read_csv(D / "arm_v2.csv"); arm["arch"] = "ARM64"
x86 = pd.read_csv(D / "x86_v2.csv"); x86["arch"] = "x86-64"
df = pd.concat([arm, x86], ignore_index=True)
df.to_csv(D / "all_v2.csv", index=False)
rng = np.random.default_rng(11)
B = 10000
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 500)

def mean_ci(x):
    x = np.asarray(x, float); n = len(x)
    return x.mean(), (stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan)

def boot(f, *arrs):
    out = np.empty(B)
    for i in range(B):
        out[i] = f(*[rng.choice(a, len(a)) for a in arrs])
    return np.percentile(out, [2.5, 97.5])

def ratio_row(v, p):
    v, p = np.asarray(v, float), np.asarray(p, float)
    r = v.mean() / p.mean()
    lo, hi = boot(lambda a, b: a.mean() / b.mean(), v, p)
    return r, lo, hi

def inter(va, pa, vx, px):
    est = (va.mean() / pa.mean()) / (vx.mean() / px.mean())
    lo, hi = boot(lambda a, b, c, d: (a.mean() / b.mean()) / (c.mean() / d.mean()), va, pa, vx, px)
    return est, lo, hi

closed = df[df["mode"] == "closed"]

# ---------- A. threading effect: virtual / platform per workload & GC (core + http_closed)
rows = []
sets = [("core", wl, gc) for wl in ("io", "cpu", "pin") for gc in ("G1", "ZGC")] + [("http_closed", "http", gc) for gc in ("G1", "ZGC")]
for exp, wl, gc in sets:
    d = closed[(closed.experiment == exp) & (closed.workload == wl) & (closed.gc == gc)]
    if d.empty: continue
    rec = dict(workload=wl, gc=gc)
    vals = {}
    for arch in ("ARM64", "x86-64"):
        a = d[d.arch == arch]
        p, v = a[a.model == "platform"], a[a.model == "virtual"]
        if p.empty or v.empty: continue
        pm, pc = mean_ci(p.throughput); vm, vc = mean_ci(v.throughput)
        r, lo, hi = ratio_row(v.throughput, p.throughput)
        rec.update({f"{arch}_n": len(p), f"{arch}_plat": pm, f"{arch}_plat_ci": pc, f"{arch}_virt": vm, f"{arch}_virt_ci": vc,
                    f"{arch}_ratio": r, f"{arch}_lo": lo, f"{arch}_hi": hi,
                    f"{arch}_p99_ratio": v.p99_ms.mean() / p.p99_ms.mean(), f"{arch}_gcms_plat": p.gc_ms.mean(), f"{arch}_gcms_virt": v.gc_ms.mean()})
        vals[arch] = (v.throughput.values, p.throughput.values)
    if len(vals) == 2:
        e, lo, hi = inter(vals["ARM64"][0], vals["ARM64"][1], vals["x86-64"][0], vals["x86-64"][1])
        rec.update(inter=e, inter_lo=lo, inter_hi=hi)
    rows.append(rec)
A = pd.DataFrame(rows); A.to_csv(D / "v2_threading_effect.csv", index=False)
print("=== A. threading effect (virtual/platform throughput) ==="); print(A.round(3).to_string())

# ---------- B. pool-size sweep (platform) vs virtual reference (core io G1)
ps = closed[closed.experiment == "poolsweep"]
rowsB = []
for arch in ("ARM64", "x86-64"):
    ref = closed[(closed.experiment == "core") & (closed.workload == "io") & (closed.gc == "G1") & (closed.arch == arch) & (closed.model == "virtual")].throughput
    vm = ref.mean() if len(ref) else np.nan
    for pool, g in ps[ps.arch == arch].groupby("pool_req"):
        m, c = mean_ci(g.throughput)
        rowsB.append(dict(arch=arch, pool=pool, platform=m, ci=c, virtual_ref=vm, virt_over_plat=vm / m))
B_ = pd.DataFrame(rowsB); B_.to_csv(D / "v2_poolsweep.csv", index=False)
print("\n=== B. pool-size sweep ==="); print(B_.round(2).to_string())

# ---------- C. fixed-rate (open loop) latency
op = df[(df["mode"] == "open")]
if not op.empty:
    C = (op.groupby(["arch", "rate", "model"]).agg(n=("rep", "count"), thr=("throughput", "mean"), p50=("p50_ms", "mean"), p95=("p95_ms", "mean"),
                                                  p99=("p99_ms", "mean"), p99_sd=("p99_ms", "std"), err=("errors", "sum"), incomplete=("incomplete", "sum")).reset_index())
    C.to_csv(D / "v2_open.csv", index=False)
    print("\n=== C. fixed-rate latency (G1, http) ==="); print(C.round(1).to_string())

# ---------- D. cpu cores / GC context
print("\n=== D. mean CPU cores and GC ms by config (G1, closed) ===")
print(closed[(closed.gc == "G1") & (closed.experiment != "poolsweep")].groupby(["arch", "workload", "model"])[["throughput", "cpu_cores", "gc_ms", "p99_ms"]].mean().round(1).to_string())

# ---------- Figures
fig, ax = plt.subplots(1, 4, figsize=(11, 3.3))
for k, (wl, ttl) in enumerate((("io", "I/O (sleep)"), ("cpu", "CPU-bound"), ("pin", "Pinning"), ("http", "Loopback HTTP"))):
    s = A[(A.workload == wl) & (A.gc == "G1")]
    if s.empty: continue
    r = s.iloc[0]
    vals = [r.get("ARM64_ratio", np.nan), r.get("x86-64_ratio", np.nan)]
    lo = [vals[0] - r.get("ARM64_lo", np.nan), vals[1] - r.get("x86-64_lo", np.nan)]
    hi = [r.get("ARM64_hi", np.nan) - vals[0], r.get("x86-64_hi", np.nan) - vals[1]]
    ax[k].bar([0, 1], vals, yerr=[lo, hi], capsize=4, color=["#4C72B0", "#DD8452"], width=0.55)
    ax[k].axhline(1, color="k", lw=0.8, ls="--"); ax[k].set_yscale("log")
    ax[k].set_xticks([0, 1]); ax[k].set_xticklabels(["ARM64", "x86-64"], fontsize=9); ax[k].set_title(ttl, fontsize=10)
ax[0].set_ylabel("virtual / platform throughput (log)", fontsize=9)
plt.tight_layout(); plt.savefig(D / "fig_threading.png", dpi=200); plt.close()

if not B_.empty:
    fig, ax = plt.subplots(figsize=(5.2, 3.4))
    for arch, c in (("ARM64", "#4C72B0"), ("x86-64", "#DD8452")):
        s = B_[B_.arch == arch].sort_values("pool")
        ax.errorbar(s.pool, s.platform, yerr=s.ci, marker="o", color=c, label=f"{arch} platform pool", capsize=3)
        if len(s): ax.axhline(s.virtual_ref.iloc[0], color=c, ls="--", lw=1, label=f"{arch} virtual threads")
    ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlabel("platform pool size (threads)"); ax.set_ylabel("throughput (ops/s)")
    ax.legend(fontsize=7); plt.tight_layout(); plt.savefig(D / "fig_pool.png", dpi=200); plt.close()

if not op.empty:
    fig, ax = plt.subplots(1, 2, figsize=(8.5, 3.3), sharey=True)
    for k, arch in enumerate(("ARM64", "x86-64")):
        for m, c in (("platform", "#4C72B0"), ("virtual", "#C44E52")):
            s = C[(C.arch == arch) & (C.model == m)].sort_values("rate")
            ax[k].plot(s.rate, s.p99, marker="o", color=c, label=f"{m} p99"); ax[k].plot(s.rate, s.p50, marker="s", ls="--", color=c, label=f"{m} p50")
        ax[k].set_yscale("log"); ax[k].set_xlabel("offered rate (requests/s)"); ax[k].set_title(arch, fontsize=10)
    ax[0].set_ylabel("latency (ms)"); ax[0].legend(fontsize=7)
    plt.tight_layout(); plt.savefig(D / "fig_open.png", dpi=200); plt.close()
print("\nfigures written to", D)
