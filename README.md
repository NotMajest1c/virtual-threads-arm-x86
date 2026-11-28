# Virtual threads on ARM64 and x86-64

Code and data for the study "A Study on Which Architecture Benefits Most from Virtual Threads:
Evaluating Runtime-Scheduled Concurrency on ARM64 and x86-64" (Murad Valiyev, ADA University | GWU).

## Layout

| Path | Contents |
|---|---|
| `benchmarks/Bench2.java` | Main harness (I/O, CPU, mixed, encoding, matrix, pinning, in-JVM HTTP) |
| `benchmarks/Server.java`, `wrk_run.py` | HTTP server and wrk2 controller for external load |
| `benchmarks/run_cloud.py` | Randomized, resumable run controller |
| `benchmarks/Probe.java`, `Bench2s.java`, `run_probe.py` | Hand-off, loopback and CPU-time probes |
| `benchmarks/diag/`, `clock/` | Diagnostics and cycle-count checks |
| `benchmarks/analyze_*.py`, `energy_estimate.py` | Analysis scripts |
| `figures/make_figs.py` | Figures from the CSV files |

`Bench.java`, `run_pilot.py` and `analyze.py` belong to the first laptop pilot.

## Running

JDK 21, Python 3 and, on Linux, `taskset`. Analysis needs numpy, pandas, scipy and matplotlib.
From `benchmarks/`:

    python3 run_cloud.py --java ~/jdk/bin/java --out results_v2.csv --quick

Add `--cpus 0,2,4,6` to pin the JVM. `wrk_run.py` reads `LOADGEN_HOST`, `ARM_HOST`, `ARM_PRIVATE_IP`,
`X86_HOST`, `X86_PRIVATE_IP` and `BENCH_SSH_KEY` from the environment.

## Data notes

- `final/`, `final4/`, `extra/`, `http_newsettings/` and `wrk/` hold the main results.
- `cloud/quicktest/` is a short smoke test.
- The older in-JVM HTTP results used default JDK server settings, which distorted them;
  `http_newsettings/` supersedes them.
- `wrk/invalid_idle_limit/` and `clock/*_attached_perturbed.csv` are invalid runs, kept for the record.
- Energy figures are a model-based estimate, not measurements.
- Results come from one virtual machine per architecture; x86-64 I/O results depend on VM placement.
