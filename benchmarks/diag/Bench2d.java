import com.sun.net.httpserver.HttpServer;
import java.io.OutputStream;
import java.lang.management.*;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.*;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import java.util.concurrent.locks.LockSupport;

/**
 * Harness v2.
 * Usage: java Bench2.java <io|cpu|pin|http> <platform|virtual> <warmSec> <measSec> [closed|open] [rate] [pool]
 *
 * io   : 2 x 5 ms Thread.sleep around a small computation (simulated blocking backend).
 * cpu  : SHA-256 over a 4 KB buffer, 200 rounds.
 * pin  : like io, but each sleep happens inside synchronized(lock) on a per-task lock.
 *        On JDK 21 this pins a virtual thread to its carrier thread.
 * http : real loopback HTTP: a JDK HttpServer (virtual-thread-per-task, 5 ms backend delay)
 *        and a blocking java.net.http.HttpClient call per task, both inside this JVM.
 * closed : bounded in-flight tasks (closed loop); open : fixed arrival rate (tasks/s),
 *        latency measured from the intended start time (no coordinated omission).
 * pool : platform-thread pool size (default 200; cpu: #cores).
 */
public class Bench2d {
    static long activeOpens() {          // TCP connections opened by this machine since boot (/proc/net/snmp)
        try {
            var l = java.nio.file.Files.readAllLines(java.nio.file.Path.of("/proc/net/snmp")).stream().filter(x -> x.startsWith("Tcp:")).toList();
            var h = List.of(l.get(0).split(" "));
            return Long.parseLong(l.get(1).split(" ")[h.indexOf("ActiveOpens")]);
        } catch (Exception e) { return -1; }
    }
    static volatile Object SINK;
    static HttpClient client;
    static URI uri;

    static void compute() {
        long x = 0; for (int i = 0; i < 20_000; i++) x += i * 31L;
        if (x == 42) SINK = "";
    }

    static void work(String wl) throws Exception {
        switch (wl) {
            case "io" -> { Thread.sleep(5); compute(); Thread.sleep(5); }
            case "pin" -> {
                Object a = new Object(); SINK = a;          // escape so the lock is not elided
                synchronized (a) { Thread.sleep(5); }
                compute();
                Object b = new Object(); SINK = b;
                synchronized (b) { Thread.sleep(5); }
            }
            case "cpu" -> {
                MessageDigest md = MessageDigest.getInstance("SHA-256");
                byte[] buf = new byte[4096];
                for (int i = 0; i < 200; i++) { md.update(buf); buf = md.digest(); if (buf.length < 4096) buf = Arrays.copyOf(buf, 4096); }
            }
            case "mixed10", "mixed50", "mixed200" -> {   // wait + real CPU work + wait; number = SHA-256 rounds
                Thread.sleep(5);
                MessageDigest md = MessageDigest.getInstance("SHA-256");
                byte[] buf = new byte[4096];
                int rounds = Integer.parseInt(wl.substring(5));
                for (int i = 0; i < rounds; i++) { md.update(buf); buf = md.digest(); if (buf.length < 4096) buf = Arrays.copyOf(buf, 4096); }
                if (buf[0] == 42 && buf[1] == 42) SINK = buf;
                Thread.sleep(5);
            }
            case "enc" -> {                                // encoding: Base64 encode + decode of 16 KB
                byte[] data = new byte[16 * 1024];
                for (int i = 0; i < data.length; i++) data[i] = (byte) i;
                for (int r = 0; r < 20; r++) data = Base64.getDecoder().decode(Base64.getEncoder().encode(data));
                if (data[1] != 1) SINK = data;
            }
            case "matrix" -> {                             // matrix work: 96 x 96 double multiplication
                int n = 96;
                double[][] x = new double[n][n], y = new double[n][n], z = new double[n][n];
                for (int i = 0; i < n; i++) for (int j = 0; j < n; j++) { x[i][j] = i + j; y[i][j] = i - j; }
                for (int i = 0; i < n; i++) for (int k = 0; k < n; k++) { double v = x[i][k]; for (int j = 0; j < n; j++) z[i][j] += v * y[k][j]; }
                if (z[n - 1][n - 1] == 42.5) SINK = z;
            }
            case "http" -> {
                HttpRequest req = HttpRequest.newBuilder(uri).GET().timeout(Duration.ofSeconds(30)).build();
                HttpResponse<Void> r = client.send(req, HttpResponse.BodyHandlers.discarding());
                if (r.statusCode() != 200) throw new RuntimeException("status " + r.statusCode());
            }
            default -> throw new IllegalArgumentException(wl);
        }
    }

    public static void main(String[] a) throws Exception {
        String wl = a[0], model = a[1];
        int warm = Integer.parseInt(a[2]), meas = Integer.parseInt(a[3]);
        boolean open = a.length > 4 && a[4].equals("open");
        double rate = a.length > 5 ? Double.parseDouble(a[5]) : 0;
        int cores = Runtime.getRuntime().availableProcessors();
        boolean cpuBound = wl.equals("cpu") || wl.equals("enc") || wl.equals("matrix");
        int pool = a.length > 6 ? Integer.parseInt(a[6]) : (cpuBound ? cores : 200);
        int inFlight = (cpuBound || wl.equals("io") || wl.startsWith("mixed")) ? 10_000 : 1_000;

        HttpServer server = null;
        if (wl.equals("http")) {
            server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 8192);
            byte[] body = new byte[64];
            server.createContext("/", ex -> {
                try { Thread.sleep(5); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
                ex.sendResponseHeaders(200, body.length);
                try (OutputStream o = ex.getResponseBody()) { o.write(body); }
            });
            server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());   // same for both modes
            server.start();
            uri = URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/");
            client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(10)).build();
        }

        ExecutorService ex = model.equals("virtual")
            ? Executors.newVirtualThreadPerTaskExecutor()
            : Executors.newFixedThreadPool(pool);

        Semaphore slots = new Semaphore(inFlight);
        AtomicBoolean measuring = new AtomicBoolean(false);
        AtomicLong done = new AtomicLong(), errors = new AtomicLong(), submittedInWindow = new AtomicLong();
        ConcurrentLinkedQueue<Long> lat = new ConcurrentLinkedQueue<>();
        AtomicInteger peakThreads = new AtomicInteger();
        ThreadMXBean tmx = ManagementFactory.getThreadMXBean();
        com.sun.management.OperatingSystemMXBean os =
            (com.sun.management.OperatingSystemMXBean) ManagementFactory.getOperatingSystemMXBean();

        int cap = Integer.getInteger("bench.cap", 0);      // 0 = no limit on concurrent requests
        Semaphore capSem = cap > 0 ? new Semaphore(cap) : null;
        AtomicInteger inflight = new AtomicInteger(), peakInflight = new AtomicInteger();
        ConcurrentHashMap<String, AtomicLong> errTypes = new ConcurrentHashMap<>();
        long opens0 = 0;
        long t0 = System.nanoTime();
        long warmEnd = t0 + warm * 1_000_000_000L;
        long end = warmEnd + meas * 1_000_000_000L;
        long cpu0 = 0, gcCount0 = 0, gcTime0 = 0, mStart = 0;
        boolean started = false;

        Thread sampler = new Thread(() -> {
            try { while (true) { peakThreads.accumulateAndGet(tmx.getThreadCount(), Math::max); Thread.sleep(200); } }
            catch (InterruptedException e) {}
        });
        sampler.setDaemon(true); sampler.start();

        final boolean isOpen = open;
        long interval = open ? (long) (1e9 / rate) : 0;
        long seq = 0;

        while (true) {
            long now = System.nanoTime();
            if (now >= end) break;
            if (!started && now >= warmEnd) {
                started = true; measuring.set(true); mStart = now;
                cpu0 = os.getProcessCpuTime(); opens0 = activeOpens();
                for (GarbageCollectorMXBean g : ManagementFactory.getGarbageCollectorMXBeans()) { gcCount0 += g.getCollectionCount(); gcTime0 += g.getCollectionTime(); }
                peakThreads.set(0);
            }
            final long sub;
            if (open) {
                long intended = t0 + seq * interval;
                if (intended >= end) break;
                if (intended > now) { LockSupport.parkNanos(Math.min(intended - now, 100_000)); continue; }
                sub = intended; seq++;
            } else {
                slots.acquire();
                sub = System.nanoTime();
            }
            final boolean inWindow = sub >= warmEnd;
            if (inWindow) submittedInWindow.incrementAndGet();
            ex.submit(() -> {
                boolean ok = true;
                boolean held = false;
                try {
                    if (capSem != null) { capSem.acquire(); held = true; }
                    peakInflight.accumulateAndGet(inflight.incrementAndGet(), Math::max);
                    try { work(wl); } finally { inflight.decrementAndGet(); }
                } catch (Throwable e) {
                    ok = false;
                    errTypes.computeIfAbsent(e.getClass().getSimpleName() + ":" + String.valueOf(e.getMessage()).replace(',', ';').replace('|', ';'), k -> new AtomicLong()).incrementAndGet();
                    if (measuring.get() && inWindow && errors.getAndIncrement() == 0) System.err.println("first error: " + e); }
                finally {
                    if (held) capSem.release();
                    if (measuring.get() && inWindow && ok) { done.incrementAndGet(); lat.add(System.nanoTime() - sub); }
                    if (!isOpen) slots.release();
                }
            });
        }
        long mEnd = System.nanoTime();
        long newConns = activeOpens() - opens0;
        if (open) {                       // let the tail finish so overload latency is not censored
            long drainEnd = System.nanoTime() + 5_000_000_000L;
            while (System.nanoTime() < drainEnd && done.get() + errors.get() < submittedInWindow.get()) Thread.sleep(20);
        }
        measuring.set(false);
        long cpu1 = os.getProcessCpuTime();
        long gcCount1 = 0, gcTime1 = 0;
        for (GarbageCollectorMXBean g : ManagementFactory.getGarbageCollectorMXBeans()) { gcCount1 += g.getCollectionCount(); gcTime1 += g.getCollectionTime(); }
        long[] l = lat.stream().mapToLong(Long::longValue).sorted().toArray();
        double secs = (mEnd - mStart) / 1e9;
        Runtime rt = Runtime.getRuntime();
        long incomplete = Math.max(0, submittedInWindow.get() - done.get() - errors.get());
        int n = Math.max(1, l.length);
        if (l.length == 0) l = new long[]{0};
        System.out.printf(Locale.ROOT, "RESULT,%s,%s,%s,%.0f,%d,%d,%.1f,%.3f,%.3f,%.3f,%.2f,%d,%d,%d,%d,%d,%d%n",
            wl, model, open ? "open" : "closed", rate, pool, done.get(), done.get() / secs,
            l[(int) (n * 0.50) >= l.length ? l.length - 1 : (int) (n * 0.50)] / 1e6,
            l[(int) (n * 0.95) >= l.length ? l.length - 1 : (int) (n * 0.95)] / 1e6,
            l[(int) (n * 0.99) >= l.length ? l.length - 1 : (int) (n * 0.99)] / 1e6,
            (cpu1 - cpu0) / 1e9 / secs, gcCount1 - gcCount0, gcTime1 - gcTime0,
            peakThreads.get(), (rt.totalMemory() - rt.freeMemory()) / (1024 * 1024), errors.get(), incomplete);
        System.out.println("DIAG," + peakInflight.get() + "," + newConns);
        errTypes.entrySet().stream().sorted((p, q) -> Long.compare(q.getValue().get(), p.getValue().get())).limit(3)
            .forEach(e -> System.out.println("ERRTYPE," + e.getValue().get() + "," + e.getKey()));
        ex.shutdownNow();
        if (server != null) server.stop(0);
        System.exit(0);
    }
}
