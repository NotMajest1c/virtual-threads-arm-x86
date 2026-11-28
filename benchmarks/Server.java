import com.sun.net.httpserver.HttpServer;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.util.concurrent.Executors;

/**
 * Standalone HTTP server for external load generation (wrk2).
 * Usage: java -Dsun.net.httpserver.nodelay=true Server.java <platform|virtual> <bindAddress> <port> [poolSize]
 * Each request waits 5 ms (simulated backend) and returns 64 bytes.
 */
public class Server {
    public static void main(String[] a) throws Exception {
        String model = a[0];
        int port = Integer.parseInt(a[2]);
        int pool = a.length > 3 ? Integer.parseInt(a[3]) : 200;
        HttpServer s = HttpServer.create(new InetSocketAddress(a[1], port), 8192);
        byte[] body = new byte[64];
        s.createContext("/", ex -> {
            try { Thread.sleep(5); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            ex.sendResponseHeaders(200, body.length);
            try (OutputStream o = ex.getResponseBody()) { o.write(body); }
        });
        s.setExecutor(model.equals("virtual") ? Executors.newVirtualThreadPerTaskExecutor() : Executors.newFixedThreadPool(pool));
        s.start();
        System.out.println("listening " + model + " " + port);
        Thread.currentThread().join();
    }
}
