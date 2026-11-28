"""Analyze wrk/wrk2_results.csv: medians, bootstrap CIs for capacity ratios and interaction, figure."""
import csv, random, statistics as st
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

D = Path(__file__).parent / "wrk"
rows = list(csv.DictReader(open(D / "wrk2_results.csv", newline="")))
def vals(phase, arch, model, rate, col):
    return [float(r[col]) for r in rows if (r["phase"], r["arch"], r["model"], int(r["rate"])) == (phase, arch, model, rate)]

ARCH, MOD = ("ARM64", "x86-64"), ("platform", "virtual")
rng = random.Random(7)
def boot(sample_fn, n=10000):
    d = sorted(sample_fn() for _ in range(n))
    return d[int(.025 * n)], d[int(.975 * n)]
def rs(x): return st.median(rng.choices(x, k=len(x)))

cap = {(a, m): vals("capacity", a, m, 200000, "achieved") for a in ARCH for m in MOD}
out = [("metric", "value", "ci_lo", "ci_hi")]
for a in ARCH:
    p, v = cap[a, "platform"], cap[a, "virtual"]
    out.append((f"capacity virtual/platform {a}", st.median(v) / st.median(p), *boot(lambda: rs(v) / rs(p))))
def inter(f):
    return (f(cap["ARM64", "virtual"]) / f(cap["ARM64", "platform"])) / (f(cap["x86-64", "virtual"]) / f(cap["x86-64", "platform"]))
out.append(("capacity interaction ARM/x86", inter(st.median), *boot(lambda: inter(rs))))
for rate in (4000, 8000, 16000):
    for a in ARCH:
        for col in ("p50_ms", "p99_ms"):
            p, v = vals("rates", a, "platform", rate, col), vals("rates", a, "virtual", rate, col)
            out.append((f"{col} platform/virtual {a} R={rate}", st.median(p) / st.median(v), *boot(lambda: rs(p) / rs(v))))
with open(D / "wrk2_effects.csv", "w", newline="") as f:
    csv.writer(f).writerows(out)
for r in out[1:]:
    print(f"{r[0]}: {r[1]:.3f} [{r[2]:.3f}, {r[3]:.3f}]")

fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
col = {"platform": "#7f8c9b", "virtual": "#2563eb"}
for i, m in enumerate(MOD):
    ys = [st.median(cap[a, m]) / 1000 for a in ARCH]
    b = ax[0].bar([j + (i - .5) * .38 for j in range(2)], ys, .38, label=m, color=col[m])
    ax[0].bar_label(b, fmt="%.1f", fontsize=8)
ax[0].set_xticks(range(2), ARCH); ax[0].set_ylabel("thousand requests/s"); ax[0].set_title("Maximum throughput (3 runs, median)")
ax[0].set_ylim(0, 85); ax[0].legend(frameon=False)
for a, mk, ls in (("ARM64", "o", "-"), ("x86-64", "s", "--")):
    for m in MOD:
        x = (4000, 8000, 16000)
        ax[1].plot(x, [st.median(vals("rates", a, m, r, "p99_ms")) for r in x], marker=mk, ls=ls, color=col[m], label=f"{a} {m}")
ax[1].set_xticks((4000, 8000, 16000)); ax[1].set_ylim(0, 26); ax[1].set_xlabel("offered rate (requests/s)")
ax[1].set_ylabel("p99 latency (ms)"); ax[1].set_title("p99 at fixed rates (5 runs, median)")
ax[1].legend(frameon=False, fontsize=8)
for x in ax: x.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig(D / "fig_wrk2.png", dpi=200)
