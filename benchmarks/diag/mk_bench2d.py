"""Create Bench2d.java = Bench2.java plus diagnostics: request cap, peak in-flight, new TCP connections, error types."""
from pathlib import Path
H = Path(__file__).parent
s = (H.parent / "Bench2.java").read_text(encoding="utf-8")
def sub(old, new):
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)

sub("public class Bench2 {", """public class Bench2d {
    static long activeOpens() {          // TCP connections opened by this machine since boot (/proc/net/snmp)
        try {
            var l = java.nio.file.Files.readAllLines(java.nio.file.Path.of("/proc/net/snmp")).stream().filter(x -> x.startsWith("Tcp:")).toList();
            var h = List.of(l.get(0).split(" "));
            return Long.parseLong(l.get(1).split(" ")[h.indexOf("ActiveOpens")]);
        } catch (Exception e) { return -1; }
    }""")
sub("        long t0 = System.nanoTime();\n", """        int cap = Integer.getInteger("bench.cap", 0);      // 0 = no limit on concurrent requests
        Semaphore capSem = cap > 0 ? new Semaphore(cap) : null;
        AtomicInteger inflight = new AtomicInteger(), peakInflight = new AtomicInteger();
        ConcurrentHashMap<String, AtomicLong> errTypes = new ConcurrentHashMap<>();
        long opens0 = 0;
        long t0 = System.nanoTime();
""")
sub("                cpu0 = os.getProcessCpuTime();\n", "                cpu0 = os.getProcessCpuTime(); opens0 = activeOpens();\n")
sub("""                try { work(wl); } catch (Throwable e) { ok = false; if""", """                boolean held = false;
                try {
                    if (capSem != null) { capSem.acquire(); held = true; }
                    peakInflight.accumulateAndGet(inflight.incrementAndGet(), Math::max);
                    try { work(wl); } finally { inflight.decrementAndGet(); }
                } catch (Throwable e) {
                    ok = false;
                    errTypes.computeIfAbsent(e.getClass().getSimpleName() + ":" + String.valueOf(e.getMessage()).replace(',', ';').replace('|', ';'), k -> new AtomicLong()).incrementAndGet();
                    if""")
sub("""                finally {
                    if (measuring.get() && inWindow && ok)""", """                finally {
                    if (held) capSem.release();
                    if (measuring.get() && inWindow && ok)""")
sub("        long mEnd = System.nanoTime();\n", """        long mEnd = System.nanoTime();
        long newConns = activeOpens() - opens0;
""")
sub("        ex.shutdownNow();\n", """        System.out.println("DIAG," + peakInflight.get() + "," + newConns);
        errTypes.entrySet().stream().sorted((p, q) -> Long.compare(q.getValue().get(), p.getValue().get())).limit(3)
            .forEach(e -> System.out.println("ERRTYPE," + e.getValue().get() + "," + e.getKey()));
        ex.shutdownNow();
""")
(H / "Bench2d.java").write_text(s, encoding="utf-8", newline="\n")
print("written")
