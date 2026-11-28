"""Figures drawn from the measured CSV files."""
import csv, statistics as st
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

H = Path(__file__).parent
P = H.parent / "benchmarks"
O = H / "figs"; O.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "Times New Roman", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 220})
GREY, BLUE, ARM, X86 = "#8a94a3", "#2563eb", "#d97706", "#0f766e"
def rd(f): return list(csv.DictReader(open(P / f, newline="")))
def save(fig, name): fig.tight_layout(); fig.savefig(O / name); plt.close(fig)

# 1. progression of the study
fig, ax = plt.subplots(figsize=(6.5, 2.5)); ax.axis("off"); ax.set_xlim(0, 4); ax.set_ylim(0, 2)
steps = ["1. Laptop pilot\n(validate harness)", "2. Cloud pilot\n3 runs per setting", "3. First full round\nx86: 2 cores + SMT", "4. Matched 4 cores\nand SMT-on variant",
         "8. Targeted\ndiagnostics", "7. HTTP rerun\nwith corrected\nserver settings", "6. External load\ngenerator (wrk2)", "5. Probes, mixed,\nencoding, matrix"]
pos = [(i, 1.2) for i in range(4)] + [(i, 0.15) for i in range(4)]
for (x, y), t in zip(pos, steps):
    ax.add_patch(FancyBboxPatch((x + .07, y), .84, .62, boxstyle="round,pad=0.02", fc="#eef2f8", ec="#334155", lw=.8))
    ax.text(x + .49, y + .31, t, ha="center", va="center", fontsize=8.5)
arrow = dict(arrowstyle="->", color="#334155", lw=1)
for x in range(3): ax.annotate("", (x + 1.06, 1.51), (x + .93, 1.51), arrowprops=arrow)
ax.annotate("", (3.49, .8), (3.49, 1.18), arrowprops=arrow)
for x in (3, 2, 1): ax.annotate("", (x - .07, .46), (x + .06, .46), arrowprops=arrow)
save(fig, "f1_progress.png")

# 2. matched 4-core threading effect
t = {(r["workload"], r["gc"]): r for r in rd("final4/v2_threading_effect.csv")}
fig, axs = plt.subplots(1, 3, figsize=(6.5, 2.5))
for ax, wl, title in zip(axs, ("io", "cpu", "pin"), ("I/O-bound", "CPU-bound (SHA-256)", "Pinning")):
    for i, (a, c) in enumerate((("ARM64", ARM), ("x86-64", X86))):
        for j, gc in enumerate(("G1", "ZGC")):
            r = t[wl, gc]; v = float(r[a + "_ratio"])
            x = j + (i - .5) * .36
            ax.bar(x, v, .34, color=c, label=a if j == 0 else None,
                   yerr=[[v - float(r[a + "_lo"])], [float(r[a + "_hi"]) - v]], capsize=2)
            ax.text(x, v * 1.04, f"{v:.3f}" if v < .1 else f"{v:.2f}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks([0, 1], ["G1", "ZGC"]); ax.set_title(title, fontsize=10)
    ax.set_ylim(0, {"io": 18, "cpu": 1.45, "pin": .026}[wl])
    if wl != "pin": ax.axhline(1, color="#666", lw=.7, ls="--")
axs[0].set_ylabel("virtual / platform throughput"); axs[0].legend(fontsize=8)
save(fig, "f2_matched.png")

# 3. pool sweep
ps = rd("final4/v2_poolsweep.csv")
fig, ax = plt.subplots(figsize=(6.0, 2.6))
for a, c, m in (("ARM64", ARM, "o"), ("x86-64", X86, "s")):
    s = [r for r in ps if r["arch"] == a]
    ax.plot([int(r["pool"]) for r in s], [float(r["platform"]) / 1000 for r in s], marker=m, color=c, label=f"{a} platform pool")
    ax.axhline(float(s[0]["virtual_ref"]) / 1000, color=c, ls="--", lw=1, label=f"{a} virtual threads")
ax.set_xscale("log"); ax.set_xticks([100, 200, 1000, 10000], ["100", "200", "1,000", "10,000"]); ax.minorticks_off()
ax.set_xlabel("platform pool size (threads)"); ax.set_ylabel("thousand operations/s"); ax.legend(fontsize=8, ncol=2); ax.set_ylim(0, 265)
save(fig, "f3_pool.png")

# 4. mixed, encoding, matrix
e = {(r["wl"], r["gc"]): r for r in rd("extra/extra_effect.csv")}
names = [("mixed10", "mixed\n10 rounds"), ("mixed50", "mixed\n50 rounds"), ("mixed200", "mixed\n200 rounds"), ("enc", "encoding"), ("matrix", "matrix")]
fig, ax = plt.subplots(figsize=(6.3, 2.6))
for i, (k, c, lab) in enumerate((("ARM_ratio", ARM, "ARM64"), ("x86_ratio", X86, "x86-64"))):
    vals = [float(e[n, "G1"][k]) for n, _ in names]
    b = ax.bar([j + (i - .5) * .38 for j in range(len(names))], vals, .36, color=c, label=lab)
    ax.bar_label(b, fmt="%.2f", fontsize=8)
ax.set_xticks(range(len(names)), [l for _, l in names]); ax.axhline(1, color="#666", lw=.7, ls="--")
ax.set_ylabel("virtual / platform (G1)"); ax.legend(fontsize=8); ax.set_ylim(0, 5.8)
save(fig, "f4_mixed.png")

# 5. wrk2
w = rd("wrk/wrk2_results.csv")
def wv(ph, a, m, rate, col): return st.median(float(r[col]) for r in w if (r["phase"], r["arch"], r["model"], int(r["rate"])) == (ph, a, m, rate))
fig, axs = plt.subplots(1, 2, figsize=(6.5, 2.8))
for i, (m, c) in enumerate((("platform", GREY), ("virtual", BLUE))):
    b = axs[0].bar([j + (i - .5) * .38 for j in range(2)], [wv("capacity", a, m, 200000, "achieved") / 1000 for a in ("ARM64", "x86-64")], .36, color=c, label=m)
    axs[0].bar_label(b, fmt="%.1f", fontsize=8)
axs[0].set_xticks([0, 1], ["ARM64", "x86-64"]); axs[0].set_ylim(0, 85); axs[0].set_ylabel("thousand requests/s"); axs[0].set_title("Maximum throughput", fontsize=10); axs[0].legend(fontsize=8)
for a, mk, ls in (("ARM64", "o", "-"), ("x86-64", "s", "--")):
    for m, c in (("platform", GREY), ("virtual", BLUE)):
        x = (4000, 8000, 16000)
        axs[1].plot(x, [wv("rates", a, m, r, "p99_ms") for r in x], marker=mk, ls=ls, color=c, label=f"{a} {m}")
axs[1].set_xticks([4000, 8000, 16000], ["4,000", "8,000", "16,000"]); axs[1].set_ylim(0, 31); axs[1].set_xlabel("offered rate (requests/s)")
axs[1].set_ylabel("p99 latency (ms)"); axs[1].set_title("Tail latency at fixed rates", fontsize=10); axs[1].legend(fontsize=7, ncol=2)
save(fig, "f5_wrk2.png")

# 6. HTTP old vs new server settings
def hv(f, m, col):
    return st.median(float(r[col]) for r in rd(f) if r["experiment"] == "http_closed" and r["gc"] == "G1" and r["model"] == m)
fig, axs = plt.subplots(1, 2, figsize=(6.5, 2.5), sharey=True)
for ax, title, files in zip(axs, ("Default server settings", "Corrected server settings"),
                            (("final4/arm_v2.csv", "final4/x86_v2.csv"), ("http_newsettings/arm_http_nd.csv", "http_newsettings/x86_http_nd.csv"))):
    for i, (m, c) in enumerate((("platform", GREY), ("virtual", BLUE))):
        b = ax.bar([j + (i - .5) * .38 for j in range(2)], [hv(f, m, "throughput") / 1000 for f in files], .36, color=c, label=m)
        ax.bar_label(b, fmt="%.1f", fontsize=8)
    ax.set_xticks([0, 1], ["ARM64", "x86-64"]); ax.set_title(title, fontsize=10); ax.set_ylim(0, 36)
axs[0].set_ylabel("thousand requests/s"); axs[0].legend(fontsize=8)
save(fig, "f6_http.png")
print("figures written")
