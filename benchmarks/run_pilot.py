"""Run controller: randomized block order, one fresh JVM per run, results appended to results.csv."""
import csv, random, subprocess, sys, time, os, platform, uuid
from pathlib import Path

HERE = Path(__file__).parent
JAVA = sys.argv[1]
REPS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
WARM, MEAS = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (10, 30)
OUT = HERE / "results.csv"
random.seed(2026)

configs = [(w, m) for w in ("io", "cpu") for m in ("platform", "virtual")]
new = not OUT.exists()
f = open(OUT, "a", newline="")
wr = csv.writer(f)
if new:
    wr.writerow(["run_id", "block", "workload", "model", "ops", "throughput", "p50_ms", "p95_ms", "p99_ms",
                 "cpu_cores_used", "gc_count", "gc_ms", "peak_threads", "heap_used_mb", "wall_s"])
for block in range(1, REPS + 1):
    order = configs[:]
    random.shuffle(order)
    for wl, model in order:
        rid = uuid.uuid4().hex[:8]
        t = time.time()
        p = subprocess.run([JAVA, "-XX:+UseG1GC", "-Xms2g", "-Xmx2g", str(HERE / "Bench.java"), wl, model, str(WARM), str(MEAS)],
                           capture_output=True, text=True)
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT,")]
        if p.returncode != 0 or not line:
            print("FAILED", wl, model, p.stderr[-300:], flush=True)
            continue
        vals = line[0].split(",")[3:]
        wr.writerow([rid, block, wl, model] + vals + [round(time.time() - t, 1)])
        f.flush()
        print(f"block {block} {wl}/{model}: {vals[1]} ops/s, p99 {vals[4]} ms", flush=True)
f.close()
