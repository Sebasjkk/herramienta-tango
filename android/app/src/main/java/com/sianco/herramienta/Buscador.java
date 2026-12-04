package com.sianco.herramienta;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/** Encuentra la PC donde corre la Herramienta y comprueba que responde. Todo bloqueante: llamar fuera del hilo principal. */
final class Buscador {

    static final int PUERTO = 8085;

    private Buscador() {}

    /** "192.168.0.20", "192.168.0.20:8085" o "http://pc:8085/" -> "http://192.168.0.20:8085" (null si no se entiende). */
    static String normalizar(String texto) {
        if (texto == null) return null;
        String t = texto.trim();
        if (t.isEmpty()) return null;
        t = t.replaceFirst("(?i)^https?://", "");
        int barra = t.indexOf('/');
        if (barra >= 0) t = t.substring(0, barra);
        if (t.isEmpty() || !t.matches("[A-Za-z0-9.\\-]+(:\\d{1,5})?")) return null;
        if (!t.contains(":")) t = t + ":" + PUERTO;
        return "http://" + t;
    }

    /** Version de la Herramienta si en esa direccion responde, si no null. */
    static String probar(String base, int espera) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(base + "/api/estado").openConnection();
            c.setConnectTimeout(espera);
            c.setReadTimeout(espera * 2);
            c.setUseCaches(false);
            if (c.getResponseCode() != 200) return null;
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream b = new ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0 && b.size() < 65536) b.write(buf, 0, n);
                JSONObject j = new JSONObject(b.toString("UTF-8"));
                // Solo la Herramienta responde esto en /api/estado
                if (!j.has("version") || !j.has("configurado")) return null;
                return j.optString("version", "?");
            }
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** Recorre la red del telefono (cada /24 donde tiene direccion) buscando la Herramienta en el puerto 8085. */
    static List<String> buscarEnLaRed() {
        Set<String> prefijos = new LinkedHashSet<>();
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                    if (a instanceof Inet4Address && a.isSiteLocalAddress()) {
                        String ip = a.getHostAddress();
                        prefijos.add(ip.substring(0, ip.lastIndexOf('.') + 1));
                    }
                }
            }
        } catch (Exception ignorado) {
            // sin interfaces: no hay red
        }
        List<String> encontrados = Collections.synchronizedList(new ArrayList<>());
        if (prefijos.isEmpty()) return encontrados;
        ExecutorService pool = Executors.newFixedThreadPool(64);
        try {
            List<Future<?>> tareas = new ArrayList<>();
            for (String p : prefijos) {
                for (int i = 1; i < 255; i++) {
                    final String ip = p + i;
                    tareas.add(pool.submit(() -> {
                        try (Socket s = new Socket()) {
                            s.connect(new InetSocketAddress(ip, PUERTO), 700);
                        } catch (Exception e) {
                            return;
                        }
                        String base = "http://" + ip + ":" + PUERTO;
                        if (probar(base, 2000) != null) encontrados.add(base);
                    }));
                }
            }
            for (Future<?> f : tareas) {
                try { f.get(); } catch (Exception ignorado) { /* sigue con las demas */ }
            }
        } finally {
            pool.shutdownNow();
        }
        return encontrados;
    }
}
