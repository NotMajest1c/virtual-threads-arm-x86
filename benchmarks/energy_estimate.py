"""Model-based energy estimate (NOT a measurement).
Power per core vs utilization is taken from published whole-server SPECpower_ssj2008 results:
 ARM: FALINUX AnyStor-700EC-NM, 1 x Ampere Altra Q80-30 (80 cores): res2024q1/power_ssj2008-20231104-01332
 x86: Lenovo ThinkSystem SR635, 1 x AMD EPYC 7742 (64 cores): res2019q3/power_ssj2008-20190717-00988
Points are average watts at active idle, 10%, 50% and 100% load. Utilization = JVM CPU cores used / 4."""
ARM = ([53.9, 64.1, 91.5, 140], 80)
X86 = ([63.2, 114, 178, 254], 64)

def watts_per_core(server, u):
    pts, cores = server
    x, y = [0, .1, .5, 1.0], [p / cores for p in pts]
    for i in range(3):
        if u <= x[i + 1]:
            return y[i] + (y[i + 1] - y[i]) * (u - x[i]) / (x[i + 1] - x[i])
    return y[-1]

# workload: (ARM cores used, ARM ops/s, x86 cores used, x86 ops/s); medians of the matched / corrected runs
W = {"io platform": (.405, 19343, .41, 19369), "io virtual": (2.765, 196902, 2.725, 211896),
     "hash platform": (3.96, 6961, 3.95, 6357), "hash virtual": (3.92, 6926, 3.95, 6374),
     "enc virtual": (3.83, 15831, 3.84, 24070), "matrix virtual": (3.95, 8096, 3.91, 20354),
     "http platform": (2.92, 15596, 3.15, 26395), "http virtual": (2.97, 16279, 3.23, 31055)}
res = {}
for k, (ac, at, xc, xt) in W.items():
    a = watts_per_core(ARM, min(ac / 4, 1)) * 4 / at * 1e6
    x = watts_per_core(X86, min(xc / 4, 1)) * 4 / xt * 1e6
    res[k] = (a, x)
    print(f"{k:15s} ARM {a:8.1f} uJ/op   x86 {x:8.1f} uJ/op   ARM/x86 {a / x:.2f}")
for w in ("io", "hash", "http"):
    p, v = res[w + " platform"], res[w + " virtual"]
    print(f"{w}: virtual/platform ARM {v[0] / p[0]:.2f}  x86 {v[1] / p[1]:.2f}")
