"""Clock / cycles / cache-miss / memory checks. Usage: python3 run_clock.py [--cpus 0,2,4,6]
perf counts the pinned CPUs system-wide for 20 s inside the 30 s window (counting mode per CPU, so no per-thread overhead).
Effective clock while busy = cycles / (cpu-clock x busy fraction of those CPUs). Resumable, randomized (seed 123)."""
import argparse, csv, os, random, subprocess, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--cpus", default="")
ap.add_argument("--reps", type=int, default=5)
a = ap.parse_args()
H = Path(__file__).parent
J = os.path.expanduser("~/jdk/bin/java")
HTTP = ["-Dsun.net.httpserver.nodelay=true", "-Dsun.net.httpserver.maxIdleConnections=5000"]
runs = [(w, m, r) for w in ("io", "cpu", "enc", "matrix", "http") for m in ("platform", "virtual") for r in range(1, a.reps + 1)]
COLS = ["workload", "model", "rep", "throughput", "cpu_cores", "task_clock_ms", "cycles", "instructions", "cache_misses",
        "ghz", "ipc", "peak_rss_mb", "steal_frac", "busy_frac"]
out = H / "clock.csv"
done = set()
if out.exists():
    done = {(r["workload"], r["model"], int(r["rep"])) for r in csv.DictReader(open(out, newline=""))}
todo = [r for r in runs if r not in done]
random.Random(123).shuffle(todo)
print(f"{len(todo)} to run", flush=True)
new = not out.exists()
f = open(out, "a", newline=""); w = csv.writer(f)
if new: w.writerow(COLS)

CPUS = a.cpus or "0,1,2,3"
NAMES = {"cpu" + c for c in CPUS.split(",")}

def stat():
    """steal, total and busy jiffies summed over the pinned CPUs"""
    st = tot = busy = 0
    for line in open("/proc/stat"):
        x = line.split()
        if x[0] in NAMES:
            v = list(map(int, x[1:9]))
            st += v[7]; tot += sum(v); busy += sum(v) - v[3] - v[4] - v[7]
    return st, tot, busy

failed = 0
for i, (wl, m, rep) in enumerate(todo, 1):
    cmd = (["taskset", "-c", a.cpus] if a.cpus else []) + [J] + (HTTP if wl == "http" else []) + [
        "-XX:+UseG1GC", "-Xms2g", "-Xmx2g", str(H.parent / "Bench2.java"), wl, m, "10", "30", "closed", "0"]
    p = None
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        time.sleep(16)
        s0, t0, b0 = stat()
        perf = subprocess.run(["sudo", "-n", "perf", "stat", "-x", ";", "-e", "cpu-clock,cycles,instructions,cache-misses",
                               "-a", "-C", CPUS, "--", "sleep", "20"], capture_output=True, text=True, timeout=60)
        s1, t1, b1 = stat()
        rss = next(int(l.split()[1]) for l in open(f"/proc/{p.pid}/status") if l.startswith("VmHWM")) // 1024
        text, _ = p.communicate(timeout=120)
        c = {}
        for line in perf.stderr.splitlines():
            x = line.split(";")
            if len(x) > 2 and x[0] and x[0][0].isdigit():
                c[x[2].split(":")[0]] = float(x[0])
        v = next(l for l in text.splitlines() if l.startswith("RESULT,")).split(",")[1:]
        tc, cy, ins, cm = c["cpu-clock"], c["cycles"], c["instructions"], c["cache-misses"]
        busy = (b1 - b0) / max(1, t1 - t0)
        ghz = cy / (tc * 1e6 * busy)
        w.writerow([wl, m, rep, v[6], v[10], tc, int(cy), int(ins), int(cm), round(ghz, 3), round(ins / cy, 3),
                    rss, round((s1 - s0) / max(1, t1 - t0), 4), round(busy, 4)]); f.flush()
        print(f"[{i}/{len(todo)}] {wl} {m}: {v[6]}/s {ghz:.2f} GHz busy {busy:.2f} ipc {ins / cy:.2f}", flush=True)
    except Exception as e:
        failed += 1
        if p: p.kill()
        print(f"[{i}/{len(todo)}] FAILED {wl} {m}: {repr(e)[:200]}", flush=True)
    time.sleep(3)
print(f"finished; failed={failed}", flush=True)
print("CLOCKDONE", flush=True)
