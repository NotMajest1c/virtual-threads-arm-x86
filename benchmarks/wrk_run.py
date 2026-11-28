"""wrk2 controller (runs on the local machine, drives the three VMs over SSH).
Usage: python wrk_run.py --phase capacity --reps 3
       python wrk_run.py --phase rates --rates 2000,8000,16000 --reps 5
       python wrk_run.py --phase baseline --reps 1        (low rate: network round-trip reference)
Each run: fresh server JVM on the target, warm-up with wrk2, then one measured wrk2 run from the load VM.
Appends to wrk/wrk2_results.csv; finished (phase, arch, model, rate, rep) keys are skipped."""
import argparse, csv, os, random, re, subprocess, sys, time
from pathlib import Path

# Set these for your own machines before running.
KEY = os.environ.get("BENCH_SSH_KEY", str(Path.home() / ".ssh" / "id_rsa"))
LOADGEN = os.environ["LOADGEN_HOST"]
# (public address used for SSH, private address the load generator calls, CPU pinning prefix)
TARGETS = {"ARM64": (os.environ["ARM_HOST"], os.environ["ARM_PRIVATE_IP"], ""),
           "x86-64": (os.environ["X86_HOST"], os.environ["X86_PRIVATE_IP"], "taskset -c 0,2,4,6 ")}
CONNS, THREADS, PORT = 1000, 4, 8080

ap = argparse.ArgumentParser()
ap.add_argument("--phase", required=True, choices=["baseline", "capacity", "rates"])
ap.add_argument("--rates", default="")
ap.add_argument("--reps", type=int, default=5)
ap.add_argument("--warm", type=int, default=20)
ap.add_argument("--dur", type=int, default=40)
a = ap.parse_args()

def ssh(host, cmd, timeout=200):
    p = subprocess.run(["ssh", "-i", KEY, "-n", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "opc@" + host, cmd],
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr

def to_ms(s):
    m = re.fullmatch(r"([\d.]+)(us|ms|s|m|h)", s)
    return float(m.group(1)) * {"us": 0.001, "ms": 1, "s": 1000, "m": 60000, "h": 3600000}[m.group(2)]

def start_server(arch, model):
    pub, _, pin = TARGETS[arch]
    stop_server(arch)
    cmd = (f"cd ~/pilot && (setsid nohup sh -c 'ulimit -n 65535 2>/dev/null; exec {pin}$HOME/jdk/bin/java -XX:+UseG1GC -Xms2g -Xmx2g "
           f"-Dsun.net.httpserver.nodelay=true -Dsun.net.httpserver.maxIdleConnections=5000 Server.java {model} 0.0.0.0 {PORT}' > server.log 2>&1 < /dev/null &); "
           f"for i in $(seq 1 60); do grep -q listening server.log && break; sleep 0.5; done; cat server.log | head -n 3")
    rc, out = ssh(pub, cmd)
    if "listening" not in out:
        raise RuntimeError("server did not start: " + out[:500])

def stop_server(arch):
    ssh(TARGETS[arch][0], "pkill -f '[S]erver.java'; for i in $(seq 1 40); do pgrep -f '[S]erver.java' >/dev/null || break; sleep 0.25; done")

def wrk(arch, rate, dur, conns):
    priv = TARGETS[arch][1]
    cmd = (f"ulimit -n 65535 2>/dev/null; head -n1 /proc/stat; $HOME/wrk2/wrk -t{THREADS} -c{conns} -d{dur}s -R{rate} --latency "
           f"--timeout 10s http://{priv}:{PORT}/; head -n1 /proc/stat")
    return ssh(LOADGEN, cmd, timeout=dur + 120)

def parse(out):
    r = {}
    m = re.search(r"Requests/sec:\s+([\d.]+)", out); r["achieved"] = float(m.group(1))
    for p, k in (("50.000", "p50_ms"), ("90.000", "p90_ms"), ("99.000", "p99_ms"), ("99.900", "p999_ms")):
        m = re.search(r"^\s*" + re.escape(p) + r"%\s+(\S+)", out, re.M); r[k] = round(to_ms(m.group(1)), 3)
    m = re.search(r"Socket errors: connect (\d+), read (\d+), write (\d+), timeout (\d+)", out)
    r["err_connect"], r["err_read"], r["err_write"], r["err_timeout"] = (m.groups() if m else (0, 0, 0, 0))
    m = re.search(r"Non-2xx or 3xx responses: (\d+)", out); r["non2xx"] = m.group(1) if m else 0
    st = [list(map(int, l.split()[1:9])) for l in out.splitlines() if l.startswith("cpu ")]
    d = [b - c for b, c in zip(st[-1], st[0])]
    r["loadgen_busy"] = round(1 - (d[3] + d[4]) / sum(d), 3)
    return r

out_dir = Path(__file__).parent / "wrk"; out_dir.mkdir(exist_ok=True)
out = out_dir / "wrk2_results.csv"
COLS = ["phase", "arch", "model", "rate", "rep", "conns", "achieved", "p50_ms", "p90_ms", "p99_ms", "p999_ms",
        "err_connect", "err_read", "err_write", "err_timeout", "non2xx", "loadgen_busy", "time"]
done = set()
if out.exists():
    done = {(r["phase"], r["arch"], r["model"], int(r["rate"]), int(r["rep"])) for r in csv.DictReader(open(out, newline=""))}
rates = {"baseline": [200], "capacity": [200000]}.get(a.phase) or [int(x) for x in a.rates.split(",")]
conns = 10 if a.phase == "baseline" else CONNS
runs = [(a.phase, arch, m, r, rep) for arch in TARGETS for m in ("platform", "virtual") for r in rates for rep in range(1, a.reps + 1)]
runs = [x for x in runs if x not in done]
random.Random(31).shuffle(runs)
print(f"{len(runs)} runs to do", flush=True)
new = not out.exists()
f = open(out, "a", newline=""); w = csv.DictWriter(f, COLS)
if new: w.writeheader()
failed = 0
for i, (phase, arch, model, rate, rep) in enumerate(runs, 1):
    try:
        start_server(arch, model)
        warm_rate = min(rate, 5000)
        wrk(arch, warm_rate, a.warm, conns)
        rc, text = wrk(arch, rate, a.dur, conns)
        row = parse(text)
        row.update(phase=phase, arch=arch, model=model, rate=rate, rep=rep, conns=conns, time=time.strftime("%Y-%m-%d %H:%M:%S"))
        w.writerow(row); f.flush()
        (out_dir / f"raw_{phase}_{arch}_{model}_{rate}_{rep}.txt").write_text(text, encoding="utf-8")
        print(f"[{i}/{len(runs)}] {arch} {model} R={rate}: {row['achieved']} req/s p50 {row['p50_ms']} p99 {row['p99_ms']} busy {row['loadgen_busy']}", flush=True)
    except Exception as e:
        failed += 1
        print(f"[{i}/{len(runs)}] FAILED {arch} {model} {rate}: {str(e)[:300]}", flush=True)
    finally:
        stop_server(arch)
print(f"finished; failed={failed}", flush=True)
