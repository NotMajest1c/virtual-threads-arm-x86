import java.lang.management.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

/**
 * Pilot harness. Usage: java Bench.java <io|cpu> <platform|virtual> <warmupSec> <measureSec>
 * Prints one CSV line with the metrics for the measurement window.
 *
 * io  : each task does 2 x 5 ms of blocking wait (Thread.sleep, simulating a blocking backend call)
 *       plus a small amount of computation. In-flight tasks are capped at 10,000.
 * cpu : each task hashes a 4 KB buffer 200 times with SHA-256. In-flight tasks are capped at 10,000.
 * platform: fixed pool (io: 200 threads, cpu: #cores threads); virtual: one virtual thread per task.
 */
public class Bench {
    static final int IN_FLIGHT = 10_000;

    static void work(String wl) throws Exception {
        if (wl.equals("io")) {
            Thread.sleep(5);
            long x = 0; for (int i = 0; i < 20_000; i++) x += i * 31L;
            Thread.sleep(5);
            if (x == 42) System.out.print("");
        } else {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[4096];
            for (int i = 0; i < 200; i++) { md.update(buf); buf = md.digest(); if (buf.length < 4096) buf = Arrays.copyOf(buf, 4096); }
        }
    }

    public static void main(String[] a) throws Exception {
        String wl = a[0], model = a[1];
        int warm = Integer.parseInt(a[2]), meas = Integer.parseInt(a[3]);
        int cores = Runtime.getRuntime().availableProcessors();
        ExecutorService ex = model.equals("virtual")
            ? Executors.newVirtualThreadPerTaskExecutor()
            : Executors.newFixedThreadPool(wl.equals("io") ? 200 : cores);

        Semaphore slots = new Semaphore(IN_FLIGHT);
        AtomicBoolean measuring = new AtomicBoolean(false);
        AtomicLong done = new AtomicLong();
        ConcurrentLinkedQueue<Long> lat = new ConcurrentLinkedQueue<>();
        AtomicInteger peakThreads = new AtomicInteger();
        ThreadMXBean tmx = ManagementFactory.getThreadMXBean();
        com.sun.management.OperatingSystemMXBean os =
            (com.sun.management.OperatingSystemMXBean) ManagementFactory.getOperatingSystemMXBean();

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

        while (true) {
            long now = System.nanoTime();
            if (now >= end) break;
            if (!started && now >= warmEnd) {
                started = true; measuring.set(true); mStart = now;
                cpu0 = os.getProcessCpuTime();
                for (GarbageCollectorMXBean g : ManagementFactory.getGarbageCollectorMXBeans()) { gcCount0 += g.getCollectionCount(); gcTime0 += g.getCollectionTime(); }
                peakThreads.set(0);
            }
            slots.acquire();
            final long sub = System.nanoTime();
            ex.submit(() -> {
                try { work(wl); }
                catch (Exception e) { throw new RuntimeException(e); }
                finally {
                    if (measuring.get() && sub >= warmEnd) { done.incrementAndGet(); lat.add(System.nanoTime() - sub); }
                    slots.release();
                }
            });
        }
        long mEnd = System.nanoTime();
        measuring.set(false);
        long cpu1 = os.getProcessCpuTime();
        long gcCount1 = 0, gcTime1 = 0;
        for (GarbageCollectorMXBean g : ManagementFactory.getGarbageCollectorMXBeans()) { gcCount1 += g.getCollectionCount(); gcTime1 += g.getCollectionTime(); }
        long[] l = lat.stream().mapToLong(Long::longValue).sorted().toArray();
        double secs = (mEnd - mStart) / 1e9;
        Runtime rt = Runtime.getRuntime();
        System.out.printf(Locale.ROOT, "RESULT,%s,%s,%d,%.1f,%.3f,%.3f,%.3f,%.1f,%d,%d,%d,%d%n",
            wl, model, l.length, l.length / secs,
            l[(int) (l.length * 0.50)] / 1e6, l[(int) (l.length * 0.95)] / 1e6, l[Math.min(l.length - 1, (int) (l.length * 0.99))] / 1e6,
            (cpu1 - cpu0) / 1e9 / secs, gcCount1 - gcCount0, gcTime1 - gcTime0,
            peakThreads.get(), (rt.totalMemory() - rt.freeMemory()) / (1024 * 1024));
        ex.shutdownNow();
        System.exit(0);
    }
}
