import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import java.util.concurrent.locks.LockSupport;

/**
 * Diagnostic probes (explain WHY architectures differ).
 *   handoff <spin|park> <platform|virtual> <seconds>   ping-pong between two threads, no I/O
 *   echo <conns> <seconds>                              loopback TCP echo (64 B), platform threads
 *   cpu1 <seconds>                                      single-thread SHA-256 compute rate
 * Pin with taskset around the JVM; for virtual use
 *   -Djdk.virtualThreadScheduler.parallelism=2 -Djdk.virtualThreadScheduler.maxPoolSize=2
 */
public class Probe {
    static volatile int turn;
    static volatile boolean stop;
    static final LongAdder rounds = new LongAdder();

    static long[] procStat() {            // utime, stime in clock ticks (Linux only)
        try {
            String s = Files.readString(Path.of("/proc/self/stat"));
            String[] f = s.substring(s.lastIndexOf(')') + 2).split(" ");
            return new long[]{Long.parseLong(f[11]), Long.parseLong(f[12])};
        } catch (Exception e) { return new long[]{0, 0}; }
    }

    static Thread mk(boolean virt, Runnable r) {
        return virt ? Thread.ofVirtual().unstarted(r) : new Thread(r);
    }

    static void handoff(String how, boolean virt, int secs) throws Exception {
        final boolean spin = how.equals("spin");
        Thread[] t = new Thread[2];
        t[0] = mk(virt, () -> {
            while (!stop) {
                while (turn != 0) { if (stop) return; if (spin) Thread.onSpinWait(); else LockSupport.park(); }
                turn = 1; rounds.increment();
                if (!spin) LockSupport.unpark(t[1]);
            }
        });
        t[1] = mk(virt, () -> {
            while (!stop) {
                while (turn != 1) { if (stop) return; if (spin) Thread.onSpinWait(); else LockSupport.park(); }
                turn = 0;
                if (!spin) LockSupport.unpark(t[0]);
            }
        });
        t[0].start(); t[1].start();
        Thread.sleep(3000);
        long r0 = rounds.sum(); long n0 = System.nanoTime();
        Thread.sleep(secs * 1000L);
        long r1 = rounds.sum(); long n1 = System.nanoTime();
        stop = true; LockSupport.unpark(t[0]); LockSupport.unpark(t[1]);
        double rps = (r1 - r0) / ((n1 - n0) / 1e9);
        // one round = two hand-offs
        System.out.printf(Locale.ROOT, "PROBE,handoff,%s,%s,%.0f,%.1f%n", how, virt ? "virtual" : "platform", rps, 1e9 / rps / 2);
        System.exit(0);
    }

    static void echo(int conns, int secs) throws Exception {
        ServerSocket ss = new ServerSocket(0, 256, InetAddress.getLoopbackAddress());
        int port = ss.getLocalPort();
        Thread acc = new Thread(() -> {
            try {
                while (true) {
                    Socket s = ss.accept(); s.setTcpNoDelay(true);
                    Thread h = new Thread(() -> {
                        try (s) {
                            InputStream in = s.getInputStream(); OutputStream out = s.getOutputStream();
                            byte[] b = new byte[64];
                            while (true) { in.readNBytes(b, 0, 64); out.write(b); out.flush(); }
                        } catch (Exception e) {}
                    });
                    h.setDaemon(true); h.start();
                }
            } catch (Exception e) {}
        });
        acc.setDaemon(true); acc.start();
        AtomicBoolean measuring = new AtomicBoolean();
        LongAdder cnt = new LongAdder();
        for (int c = 0; c < conns; c++) {
            Thread ct = new Thread(() -> {
                try (Socket s = new Socket(InetAddress.getLoopbackAddress(), port)) {
                    s.setTcpNoDelay(true);
                    InputStream in = s.getInputStream(); OutputStream out = s.getOutputStream();
                    byte[] b = new byte[64];
                    while (!stop) { out.write(b); out.flush(); in.readNBytes(b, 0, 64); if (measuring.get()) cnt.increment(); }
                } catch (Exception e) {}
            });
            ct.setDaemon(true); ct.start();
        }
        Thread.sleep(3000);
        measuring.set(true);
        long[] p0 = procStat(); long n0 = System.nanoTime();
        Thread.sleep(secs * 1000L);
        long n1 = System.nanoTime(); long[] p1 = procStat();
        measuring.set(false); stop = true;
        double s = (n1 - n0) / 1e9;
        double rps = cnt.sum() / s;
        System.out.printf(Locale.ROOT, "PROBE,echo,%d,%.0f,%.1f,%.3f,%.3f%n", conns, rps, conns * 1e6 / rps,
                (p1[0] - p0[0]) / 100.0 / s, (p1[1] - p0[1]) / 100.0 / s);
        System.exit(0);
    }

    static void cpu1(int secs) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        byte[] buf = new byte[4096];
        long end = System.nanoTime() + 3_000_000_000L;           // warm-up
        while (System.nanoTime() < end) { md.update(buf); buf = md.digest(); if (buf.length < 4096) buf = Arrays.copyOf(buf, 4096); }
        long n = 0, t0 = System.nanoTime(), te = t0 + secs * 1_000_000_000L;
        while (System.nanoTime() < te) {
            for (int i = 0; i < 200; i++) { md.update(buf); buf = md.digest(); if (buf.length < 4096) buf = Arrays.copyOf(buf, 4096); }
            n++;
        }
        double s = (System.nanoTime() - t0) / 1e9;
        System.out.printf(Locale.ROOT, "PROBE,cpu1,%.1f%n", n / s);
        System.exit(0);
    }

    public static void main(String[] a) throws Exception {
        switch (a[0]) {
            case "handoff" -> handoff(a[1], a[2].equals("virtual"), Integer.parseInt(a[3]));
            case "echo" -> echo(Integer.parseInt(a[1]), Integer.parseInt(a[2]));
            case "cpu1" -> cpu1(Integer.parseInt(a[1]));
            default -> throw new IllegalArgumentException(a[0]);
        }
    }
}
