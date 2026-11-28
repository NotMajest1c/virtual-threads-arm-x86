"""Old (JDK default server settings) vs new (nodelay=true, maxIdleConnections=5000) in-JVM HTTP runs."""
import csv, random, statistics as st
from pathlib import Path
H = Path(__file__).parent
def load(p): return [r for r in csv.DictReader(open(H / p, newline="")) if r["workload"] == "http"]
old = {"ARM64": load("final4/arm_v2.csv"), "x86-64": load("final4/x86_v2.csv")}
old_open = {"ARM64": load("final4/arm_v2.csv"), "x86-64": load("final/x86_v2.csv")}   # x86 old open: 2 OCPU SMT VM
new = {"ARM64": load("http_newsettings/arm_http_nd.csv"), "x86-64": load("http_newsettings/x86_http_nd.csv")}
rng = random.Random(7)
def sel(rows, exp, gc, model, rate, col):
    return [float(r[col]) for r in rows if r["experiment"] == exp and r["gc"] == gc and r["model"] == model and int(r["rate"] or 0) == rate]
def ci(f, n=10000):
    d = sorted(f() for _ in range(n)); return d[int(.025 * n)], d[int(.975 * n)]
def rs(x): return st.median(rng.choices(x, k=len(x)))

print("CLOSED LOOP: median req/s")
for label, data in (("old", old), ("new", new)):
    for gc in ("G1", "ZGC"):
        x = {(a, m): sel(data[a], "http_closed", gc, m, 0, "throughput") for a in data for m in ("platform", "virtual")}
        for a in data:
            p, v = x[a, "platform"], x[a, "virtual"]
            lo, hi = ci(lambda: rs(v) / rs(p))
            print(f"{label} {gc} {a}: n={len(p)} platform {st.median(p):.0f} virtual {st.median(v):.0f} gain {st.median(v)/st.median(p):.3f} [{lo:.3f},{hi:.3f}] "
                  f"p99 plat {st.median(sel(data[a],'http_closed',gc,'platform',0,'p99_ms')):.1f} virt {st.median(sel(data[a],'http_closed',gc,'virtual',0,'p99_ms')):.1f}")
        f = lambda g: (g(x["ARM64", "virtual"]) / g(x["ARM64", "platform"])) / (g(x["x86-64", "virtual"]) / g(x["x86-64", "platform"]))
        lo, hi = ci(lambda: f(rs))
        print(f"{label} {gc} interaction {f(st.median):.3f} [{lo:.3f},{hi:.3f}]")

print("\nOPEN LOOP (in-JVM, G1): median p50 / p99 ms, achieved, total errors, total incomplete")
for label, data in (("old", old_open), ("new", new)):
    for rate in (2000, 3500, 6000):
        for a in data:
            for m in ("platform", "virtual"):
                g = lambda c: sel(data[a], "http_open", "G1", m, rate, c)
                if not g("p99_ms"): continue
                print(f"{label} {a} {m} R={rate}: n={len(g('p99_ms'))} p50 {st.median(g('p50_ms')):.1f} p99 {st.median(g('p99_ms')):.1f} "
                      f"ach {st.median(g('throughput')):.0f} err {sum(g('errors')):.0f} incomplete {sum(g('incomplete')):.0f}")

print("\nCPU PER REQUEST (probe http_split): us")
for label, files in (("old", ("probes/probe_arm.csv", "probes/probe_x86.csv")), ("new", ("http_newsettings/arm_probe_nd.csv", "http_newsettings/x86_probe_nd.csv"))):
    for a, f in zip(("ARM64", "x86-64"), files):
        for m in ("platform", "virtual"):
            v = []
            for r in csv.DictReader(open(H / f, newline="")):
                if r["test"] != "http_split_" + m: continue
                parts = r["raw"].split("|")
                res = next(p for p in parts if p.startswith("RESULT")).split(",")
                sp = next(p for p in parts if p.startswith("SPLIT")).split(",")
                thr, u, s = float(res[7]), float(sp[1]), float(sp[2])
                v.append((thr, u, s, u / thr * 1e6, s / thr * 1e6, thr / (u + s)))
            md = [st.median(c) for c in zip(*v)]
            print(f"{label} {a} {m}: n={len(v)} req/s {md[0]:.0f} cores user {md[1]:.2f} sys {md[2]:.2f} | us/req user {md[3]:.0f} sys {md[4]:.0f} | req per CPU-s {md[5]:.0f}")
