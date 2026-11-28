"""Diagnostic probe suite. Usage: python3 run_probe.py --java ~/jdk/bin/java --out probe_results.csv [--reps 5]
Writes one row per run: test,variant,cpuset,rep,wall_s,raw  (raw = RESULT/SPLIT/PROBE lines joined with '|').
Runs are randomized (seed 77)."""
import argparse, csv, platform, random, subprocess, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--java", required=True)
ap.add_argument("--out", default="probe_results.csv")
ap.add_argument("--reps", type=int, default=5)
ap.add_argument("--quick", action="store_true")
ap.add_argument("--only", default="", help="keep tests whose name starts with this")
ap.add_argument("--jvm", default="", help="extra JVM flags, space separated")
a = ap.parse_args()
H =Path(__file__).parent
arch = platform.machine()
X86 = arch in ("x86_64", "AMD64")
pairs = [("sibling", "0,1"), ("cross_core", "0,2"), ("cross_core_far", "0,6")] if X86 else [("cores_0_1", "0,1"), ("cores_0_2", "0,2"), ("cores_0_3", "0,3")]
four = "0,2,4,6" if X86 else "0,1,2,3"
scaling = ["0,1", "0,2", "0,1,2,3", "0,2,4,6"] if X86 else ["0,1", "0,2", "0,1,2,3"]
VT = ["-Djdk.virtualThreadScheduler.parallelism=2", "-Djdk.virtualThreadScheduler.maxPoolSize=2"]
G1 = ["-XX:+UseG1GC", "-Xms2g", "-Xmx2g"]
S = 2 if a.quick else 8
runs = []
for name, cs in pairs:
    for how, kind in (("spin", "platform"), ("park", "platform"), ("park", "virtual")):
        flags = VT if kind == "virtual" else []
        runs.append((f"handoff_{how}_{kind}", name, cs, G1[:1] + flags, ["Probe.java", "handoff", how, kind, str(S)]))
for conns in (1, 16):
    runs.append((f"echo_{conns}", "four_cores", four, G1[:1], ["Probe.java", "echo", str(conns), str(S + 2)]))
runs.append(("cpu1", "one_core", "0", G1[:1], ["Probe.java", "cpu1", str(S)]))
for m in ("platform", "virtual"):
    runs.append((f"http_split_{m}", "four_cores", four, G1, ["Bench2s.java", "http", m, "2" if a.quick else "10", "4" if a.quick else "30", "closed"]))
for cs in scaling:
    runs.append(("io_virtual_scaling", f"cpus_{cs}", cs, G1, ["Bench2.java", "io", "virtual", "2" if a.quick else "10", "4" if a.quick else "30", "closed"]))

runs = [r for r in runs if r[0].startswith(a.only)]
todo = [r + (rep,) for r in runs for rep in range(1, (1 if a.quick else a.reps) + 1)]
random.Random(77).shuffle(todo)
print(f"{len(todo)} probe runs", flush=True)
out = Path(a.out); new = not out.exists()
f = open(out, "a", newline=""); w = csv.writer(f)
if new: w.writerow(["test", "variant", "cpuset", "rep", "wall_s", "arch", "raw"])
failed = 0
for i, (test, var, cs, flags, prog, rep) in enumerate(todo, 1):
    cmd = ["taskset", "-c", cs, a.java] + a.jvm.split() + flags +[str(H / prog[0])] + prog[1:]
    t = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=200)
        lines = [l for l in p.stdout.splitlines() if l.startswith(("RESULT", "SPLIT", "PROBE"))]
        ok = p.returncode == 0 and lines
    except subprocess.TimeoutExpired:
        ok, lines = False, []
    if not ok:
        failed += 1; print(f"[{i}/{len(todo)}] FAILED {test} {var}", flush=True); continue
    w.writerow([test, var, cs, rep, round(time.time() - t, 1), arch, "|".join(lines)]); f.flush()
    print(f"[{i}/{len(todo)}] {test} {var}: {lines[0][:90]}", flush=True)
print(f"finished; failed={failed}", flush=True)
