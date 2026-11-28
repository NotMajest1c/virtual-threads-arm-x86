# Diagnostic probes: why the architectures differ

Data: `probe_all.csv` (parsed), `probe_arm.csv` / `probe_x86.csv` (raw), `probe_meta_*.txt` (machine facts).
Harness: `Probe.java` (hand-off, echo, cpu1), `Bench2s.java` (Bench2 + user/kernel CPU split), `run_probe.py`.
All runs: 5 repetitions, randomized order, JVM pinned with `taskset`. ARM = Neoverse-N1 (4 cores, no SMT).
x86 = AMD EPYC 7742 (Zen 2) VM, 4 cores / 8 threads, SMT pairs (0,1)(2,3)(4,5)(6,7).

## Measured facts

### 1. Thread hand-off latency (one-way, ns, mean over 5 runs)
| test | ARM any pair | x86 SMT siblings (0,1) | x86 cores (0,2) | x86 cores far (0,6) |
|---|---|---|---|---|
| spin (cache-line transfer) | 120-133 | 31.6 | 28.9 | 166 |
| park/unpark, platform threads | 5,800-6,400 | 3,553 | 4,618 | 6,721 |
| park/unpark, virtual threads | 868-905 | 230 | 356 | 867 |

### 2. Loopback TCP echo (platform threads, 4 cores)
| | ARM | x86 |
|---|---|---|
| 1 connection, round trips/s | 37.8k | 35.1k |
| 16 connections, round trips/s | 226.8k | 156.9k |
| kernel (sys) share of CPU | about 90% | about 93% |

### 3. Real HTTP (virtual threads), CPU split (4 cores, G1)
| | ARM | x86 |
|---|---|---|
| throughput (req/s) | 9.5k | 13.7k |
| user cores / sys cores | 1.25 / 1.68 | 1.09 / 1.84 |
| user CPU per request | 132 us | 80 us |
| kernel CPU per request | 177 us | 135 us |
| requests per CPU-second | 3,248 | 4,683 |
Platform threads: ARM 3,626 vs x86 4,629 requests per CPU-second.

### 4. Single-core SHA-256 (ops/s): ARM 1,909 vs x86 1,733 (ARM +10%).

### 5. Sleep-I/O with virtual threads, by CPU set (ops/s)
| CPUs | ARM | x86 |
|---|---|---|
| 2 CPUs (2 separate cores) | 142.7k | 194.4k |
| 2 CPUs (SMT siblings) | n/a | 175.1k |
| 4 separate cores | 197.3k | 214.0k |
| 4 threads on 2 cores (SMT-on) | n/a | 267.2k |

### 6. Machine facts
Clock: EPYC reports 2.25 GHz base (cpuinfo; boost not visible in the VM); Neoverse-N1 fixed ~3.0 GHz (vendor spec, not reported by the VM).
Same kernel family (6.12 UEK) on both. JDK identical (Temurin 21.0.13).
ARM has hardware SHA (sha1 sha2 flags); x86 has sha_ni.
x86 kernel applies more speculative-execution mitigations (Retpolines, IBPB, STIBP, untrained-return-thunk retbleed fix, RSB filling; also "Spec rstack overflow: Vulnerable, no microcode"); ARM applies CSV2/BHB and pointer sanitization only.

## Interpretation (evidence-based, each tied to the data)

**H1: virtual-thread throughput is limited by thread hand-off cost, and x86 hands off faster when the threads share a cache.**
Supported. Virtual-thread park/unpark is 4-7x cheaper than platform-thread park/unpark on both machines, so hand-offs dominate and
are what virtual threads optimise. Within a close pair, x86 hand-off is 2.5-3.9x cheaper than ARM (230-356 ns vs 868-905 ns; spin 29-32 ns vs 120-133 ns).
The advantage disappears across cores that are far apart: x86 (0,6) costs 867 ns, the same as ARM. This also explains the SMT result: the 4-thread
SMT-on set (CPUs 0-3) reached 267k ops/s, higher than 4 separate cores (CPUs 0,2,4,6: 214k), because the SMT-on threads sit in one tight cache
domain while the 4-core set contains a far pair (0,6). ARM shows the same hand-off cost for every pair (no near/far structure visible in a 4-core VM).
Caveat: the "far" interpretation (a second cache cluster) is inferred from latency, since the VM hides the physical topology.

**H2: the real-HTTP gap is not a slower kernel network path on ARM.**
The kernel-only evidence points the other way: plain loopback echo is faster on ARM (226.8k vs 156.9k round trips/s with 16 connections; 37.8k vs 35.1k with one).
So the "faster kernel networking on x86" hypothesis is NOT supported.

**H3: the HTTP gap comes from the Java/thread side of each request.**
x86 needs fewer CPU-seconds per request: 1.65x less user CPU (80 vs 132 us) and 1.3x less kernel CPU (135 vs 177 us) in the virtual-thread run.
One HTTP request involves many thread wake-ups (selector thread, carrier threads, server executor), which are futex/scheduler operations;
the platform-thread park/unpark probe is 1.3-1.8x slower on ARM (5.8-6.4 us vs 3.6-4.6 us), consistent with that. The larger user-CPU cost on ARM
suggests the JDK networking code path (and JIT-compiled code for it) runs less efficiently there. We did not profile, so we cannot separate wake-up cost
from code quality, and we cannot rule out cache effects.

**H4: clock speed - measured later, see the last update.**
Single-core SHA-256 is 10% faster on ARM and CPU-bound throughput about 9% higher. Both JVMs report UseSHA = true (both chips have SHA
hardware), so this compares the two SHA implementations, not general core speed or clock. ARM's lead is not explained by hardware SHA,
since x86 has it too. Clocks were measured later (see the last update).

**H5: speculative-execution mitigations - NOT TESTED.**
x86 applies more mitigations. Mitigations were never switched off and compared, so their effect on either machine is unknown.

**Weak points of H1 and H3**
- On 2 CPUs, SMT siblings (175k) are slower than 2 separate cores (194k): SMT itself is not the benefit. The "tight cache domain"
  account of the 267k SMT-on result is an inference from latency, not a measurement of topology.
- The wake-up argument in H3 holds against the near x86 pairs only; the far x86 pair (6.7 us) is slower than ARM (5.8-6.4 us).
- Hand-off latency and application throughput are linked by correlation only.
- The ~46-48 ms median at 3500 req/s in the fixed-rate runs was never investigated.

## Update: in-JVM HTTP rerun with new server settings (supersedes the HTTP numbers in section 3 and H3)
Settings: `nodelay=true`, `maxIdleConnections=5000`. Same reps and durations; data in `../http_newsettings/`, script `../analyze_http_nd.py`.
- Closed loop G1, virtual/platform gain: ARM 2.32 -> 1.04, x86 3.22 -> 1.18; interaction 0.72 -> 0.89 [0.86, 0.93] (ZGC 0.71 -> 0.92).
  The large old gain came mostly from slow platform-mode runs under the default settings (about 4k req/s before, 15k ARM / 26k x86 after).
- Fixed rate: the old 46-48 ms median at 3500 req/s is now 5.3-5.6 ms. Most likely Nagle/delayed ACK; the two settings were changed together, so not separated.
- ARM virtual at 6000 req/s still collapses (5 of 5 runs); cause not investigated. x86 virtual now sustains 6000 (old x86 fixed-rate runs were on the 2-OCPU VM).
- CPU per request, virtual (user + kernel): ARM 86 + 97 us, x86 44 + 61 us (old 131 + 179 and 80 + 134). Platform: ARM 90 + 106, x86 49 + 72.
  x86 still needs less CPU per request (1.74x for virtual, was 1.45x), so H3 still holds, with these numbers.
- In this in-JVM test the server uses virtual threads in both modes; only the client-side model differs. The wrk2 test varies the server model,
  so the two answer different questions.

## Update: diagnostics (`../diag/`, 117 runs per machine, 0 failures)
- 46-48 ms median: removed by `nodelay=true` alone in every case (Nagle / delayed ACK; no packet capture). `maxIdleConnections` alone removes it only for the virtual client.
- Full speed: platform runs were held at ~4k req/s by nodelay being off; virtual runs also suffered connection churn (200k-340k new connections) from the idle limit.
- ARM virtual collapse at 6000: unlimited in-flight requests (36k), "Cannot assign requested address"; capped at 200 it keeps up (5/5, p99 6.7 ms). What first makes ARM fall behind is not isolated.
- x86 at 6000: with default settings on the 4-core machine virtual keeps up (p50 45.8 ms, p99 766 ms), so the resize removed the collapse; settings improved latency.

## Update: clock check and repeat after restart (`../clock/`)
- Effective clock while busy: x86 6-11% higher than ARM. ARM still hashed faster, using about 18% fewer cycles per operation.
- After a VM restart, x86 virtual-thread I/O rose from about 213k to 295-313k ops/s (3 repetitions); platform (19.4k) and ARM unchanged.
  Hand-off on CPUs 0,6 fell from 867 ns to 335-369 ns. The I/O interaction becomes about 0.63 instead of 0.92.
  Placement on different physical cores is the likely reason; it cannot be confirmed from inside the VM.

## Limits
Probes isolate mechanisms; they do not prove causes. Five repetitions, VM hides physical topology, vCPU-to-core mapping inferred from latency,
single cloud provider/region, one JDK version. The HTTP workload shares one JVM for client and server.
