"""Diagnostic runs for three open questions. Usage: python3 run_diag.py [--cpus 0,2,4,6]
Q1 which server setting matters: closed loop and 3500 req/s with each setting alone, together, and neither.
Q2 why virtual threads collapse at 6000: rate ladder, a cap of 200 concurrent requests, connection and error counts.
Q3 x86 at 6000: default vs new settings on the same (current) machine. Resumable, randomized (seed 99)."""
import argparse, csv, os, random, subprocess, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--cpus", default="")
ap.add_argument("--reps", type=int, default=5)
a = ap.parse_args()
H = Path(__file__).parent
J = os.path.expanduser("~/jdk/bin/java")
ND, MI = "-Dsun.net.httpserver.nodelay=true", "-Dsun.net.httpserver.maxIdleConnections=5000"
SET = {"default": [], "nodelay": [ND], "maxidle": [MI], "both": [ND, MI]}
runs = []   # (question, setting, model, mode, rate, cap, rep)
for rep in range(1, a.reps + 1):
    for s in SET:
        for m in ("platform", "virtual"):
            runs.append(("q1", s, m, "closed", 0, 0, rep))
            runs.append(("q1", s, m, "open", 3500, 0, rep))
    for s in ("default", "both"):
        for m in ("platform", "virtual"):
            runs.append(("q23", s, m, "open", 6000, 0, rep))
    runs.append(("q2cap", "both", "virtual", "open", 6000, 200, rep))
    if rep <= 3:
        for rate in (4000, 4500, 5000, 5500):
            runs.append(("q2ladder", "both", "virtual", "open", rate, 0, rep))

COLS = ["question", "setting", "model", "mode", "rate", "cap", "rep", "throughput", "p50_ms", "p99_ms", "cpu_cores",
        "gc_ms", "peak_threads", "heap_mb", "errors", "incomplete", "peak_inflight", "new_conns", "errtypes"]
out = H / "diag.csv"
done = set()
if out.exists():
    done = {(r["question"], r["setting"], r["model"], r["mode"], int(r["rate"]), int(r["cap"]), int(r["rep"])) for r in csv.DictReader(open(out, newline=""))}
todo = [r for r in runs if r not in done]
random.Random(99).shuffle(todo)
print(f"{len(todo)} to run", flush=True)
new = not out.exists()
f = open(out, "a", newline=""); w = csv.writer(f)
if new: w.writerow(COLS)
failed = 0
for i, (q, s, m, mode, rate, cap, rep) in enumerate(todo, 1):
    cmd = (["taskset", "-c", a.cpus] if a.cpus else []) + [J] + SET[s] + [f"-Dbench.cap={cap}", "-XX:+UseG1GC", "-Xms2g", "-Xmx2g",
           str(H / "Bench2d.java"), "http", m, "10", "30", mode, str(rate)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=150)
        lines = p.stdout.splitlines()
        v = next(l for l in lines if l.startswith("RESULT,")).split(",")[1:]
        d = next(l for l in lines if l.startswith("DIAG,")).split(",")
        errs = " ; ".join(l[8:] for l in lines if l.startswith("ERRTYPE,"))
        w.writerow([q, s, m, mode, rate, cap, rep, v[6], v[7], v[9], v[10], v[12], v[13], v[14], v[15], v[16], d[1], d[2], errs]); f.flush()
        print(f"[{i}/{len(todo)}] {q} {s} {m} {mode} {rate} cap{cap}: {v[6]}/s p50 {v[7]} err {v[15]} conns {d[2]}", flush=True)
    except Exception as e:
        failed += 1
        print(f"[{i}/{len(todo)}] FAILED {q} {s} {m} {mode} {rate} cap{cap}: {str(e)[:200]}", flush=True)
    time.sleep(5)
print(f"finished; failed={failed}", flush=True)
print("ALLDONE", flush=True)
