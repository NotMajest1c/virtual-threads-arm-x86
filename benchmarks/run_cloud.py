"""Resumable experiment controller for Bench2.java.

Examples:
  python3 run_cloud.py --java ~/jdk/bin/java --out results_v2.csv --only core,http_closed,poolsweep
  python3 run_cloud.py --java ~/jdk/bin/java --out results_v2.csv --only http_open --rates 3000,5000,7000
  python3 run_cloud.py --java ... --quick          # tiny smoke test (1 rep, 2 s warm-up, 4 s measure)

Runs are fully randomized (completely randomized design, fixed seed). Each finished run is appended to the
CSV immediately, so an interrupted session can be resumed: finished (experiment, config, rep) keys are skipped.
"""
import argparse, csv, random, subprocess, sys, time, platform, os
from pathlib import Path

try:
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(hard, 65536) if hard != resource.RLIM_INFINITY else 65536, hard))
except Exception:
    pass

ap = argparse.ArgumentParser()
ap.add_argument("--java", required=True)
ap.add_argument("--out", default="results_v2.csv")
ap.add_argument("--reps", type=int, default=5)
ap.add_argument("--warm", type=int, default=10)
ap.add_argument("--meas", type=int, default=30)
ap.add_argument("--only", default="core,http_closed,http_open,poolsweep")
ap.add_argument("--rates", default="")
ap.add_argument("--quick", action="store_true")
ap.add_argument("--seed", type=int, default=2026)
ap.add_argument("--cpus", default="", help="taskset CPU list, e.g. 0,2,4,6")
ap.add_argument("--jvm", default="", help="extra JVM flags, space separated")
args = ap.parse_args()
if args.quick:
    args.reps, args.warm, args.meas = 1, 2, 4

HERE = Path(__file__).parent
BENCH = str(HERE / "Bench2.java")
GC = {"G1": ["-XX:+UseG1GC"], "ZGC": ["-XX:+UseZGC"]}
only = set(args.only.split(","))
rates = [r for r in args.rates.split(",") if r]
models = ("platform", "virtual")

runs = []   # (experiment, workload, model, gc, mode, rate, pool, rep)
if "core" in only:
    for wl in ("io", "cpu", "pin"):
        for gc in ("G1", "ZGC"):
            nrep = 2 * args.reps if (gc == "G1" and wl in ("io", "cpu")) else args.reps
            for m in models:
                for rep in range(1, nrep + 1):
                    runs.append(("core", wl, m, gc, "closed", 0, 0, rep))
if "mixed" in only:
    for wl in ("mixed10", "mixed50", "mixed200"):
        for gc in ("G1", "ZGC"):
            for m in models:
                for rep in range(1, args.reps + 1):
                    runs.append(("mixed", wl, m, gc, "closed", 0, 0, rep))
if "cpuext" in only:
    for wl in ("enc", "matrix"):
        for gc in ("G1", "ZGC"):
            for m in models:
                for rep in range(1, args.reps + 1):
                    runs.append(("cpuext", wl, m, gc, "closed", 0, 0, rep))
if "http_closed" in only:
    for gc in ("G1", "ZGC"):
        for m in models:
            for rep in range(1, args.reps + 1):
                runs.append(("http_closed", "http", m, gc, "closed", 0, 0, rep))
if "http_open" in only:
    for rate in rates:
        for m in models:
            for rep in range(1, args.reps + 1):
                runs.append(("http_open", "http", m, "G1", "open", int(float(rate)), 0, rep))
if "poolsweep" in only:
    for pool in (100, 200, 1000, 10000):
        for rep in range(1, args.reps + 1):
            runs.append(("poolsweep", "io", "platform", "G1", "closed", 0, pool, rep))

out = Path(args.out)
COLS = ["order", "experiment", "workload", "model", "gc", "mode", "rate", "pool_req", "rep",
        "ops", "throughput", "p50_ms", "p95_ms", "p99_ms", "cpu_cores", "gc_count", "gc_ms",
        "peak_threads", "heap_mb", "errors", "incomplete", "pool", "wall_s", "host", "arch"]
done = set()
if out.exists():
    with open(out, newline="") as f:
        for r in csv.DictReader(f):
            done.add((r["experiment"], r["workload"], r["model"], r["gc"], r["mode"], int(r["rate"] or 0), int(r["pool_req"] or 0), int(r["rep"])))
todo = [r for r in runs if (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]) not in done]
random.Random(args.seed).shuffle(todo)
print(f"{len(runs)} planned, {len(runs) - len(todo)} already done, {len(todo)} to run", flush=True)

new = not out.exists()
f = open(out, "a", newline="")
wr = csv.writer(f)
if new:
    wr.writerow(COLS)
start_order = len(done)
failed = 0
for i, (exp, wl, m, gc, mode, rate, pool, rep) in enumerate(todo, 1):
    cmd = (["taskset", "-c", args.cpus] if args.cpus else []) + [args.java] + args.jvm.split() + GC[gc] + ["-Xms2g", "-Xmx2g", BENCH, wl, m, str(args.warm), str(args.meas), mode, str(rate)]
    if pool:
        cmd.append(str(pool))
    t = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.warm + args.meas + 90)
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT,")]
        ok = p.returncode == 0 and line
    except subprocess.TimeoutExpired:
        ok, line, p = False, [], None
    if not ok:
        failed += 1
        print(f"[{i}/{len(todo)}] FAILED {exp} {wl} {m} {gc} {mode} {rate} {pool}", flush=True)
        continue
    v = line[0].split(",")[1:]
    # v: wl, model, mode, rate, pool, ops, thr, p50, p95, p99, cpu, gc#, gcms, thr, heap, err, incomplete
    row = [start_order + i, exp, wl, m, gc, mode, rate, pool, rep,
           v[5], v[6], v[7], v[8], v[9], v[10], v[11], v[12], v[13], v[14], v[15], v[16], v[4],
           round(time.time() - t, 1), platform.node(), platform.machine()]
    wr.writerow(row); f.flush()
    print(f"[{i}/{len(todo)}] {exp} {wl}/{m}/{gc}/{mode}{'@'+str(rate) if rate else ''}{' pool='+str(pool) if pool else ''}: {v[6]} ops/s p99 {v[9]} ms err {v[15]}", flush=True)
f.close()
print(f"finished; failed={failed}", flush=True)
