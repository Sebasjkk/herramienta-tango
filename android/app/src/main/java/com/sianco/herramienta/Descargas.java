package com.sianco.herramienta;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import android.webkit.URLUtil;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Guarda los Excel y PDF que arma la Herramienta y los abre con la app que corresponda.
 * Android 10+: en Descargas/Herramienta Sianco (los ve el usuario en "Archivos").
 * Android 9 y anteriores: en la carpeta de la app (sin pedir permisos).
 */
final class Descargas {

    private static final ExecutorService HILO = Executors.newSingleThreadExecutor();

    private final Activity actividad;

    Descargas(Activity actividad) { this.actividad = actividad; }

    /** Descarga una direccion de la Herramienta (planillas .xlsx, PDF de cotizaciones). */
    void descargar(String url, String contentDisposition, String mime) {
        aviso("Descargando…");
        HILO.execute(() -> {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(10000);
                c.setReadTimeout(120000);
                int codigo = c.getResponseCode();
                if (codigo != 200) throw new IOException("La Herramienta respondió " + codigo);
                String tipo = c.getContentType() != null ? c.getContentType() : mime;
                String disp = c.getHeaderField("Content-Disposition");
                String nombre = URLUtil.guessFileName(url, disp != null ? disp : contentDisposition, tipo);
                try (InputStream in = c.getInputStream()) {
                    guardarYAbrir(nombre, limpiarTipo(tipo), in);
                }
            } catch (Exception e) {
                aviso("No se pudo descargar: " + e.getMessage());
            } finally {
                if (c != null) c.disconnect();
            }
        });
    }

    /** Guarda bytes que ya armo la pagina (blob de "Exportar a Excel"). */
    void guardar(String nombre, String mime, byte[] datos) {
        HILO.execute(() -> {
            try {
                guardarYAbrir(nombre, limpiarTipo(mime), new java.io.ByteArrayInputStream(datos));
            } catch (Exception e) {
                aviso("No se pudo guardar: " + e.getMessage());
            }
        });
    }

    private static String limpiarTipo(String tipo) {
        if (tipo == null) return null;
        int pc = tipo.indexOf(';');
        return (pc >= 0 ? tipo.substring(0, pc) : tipo).trim();
    }

    private void guardarYAbrir(String nombre, String mime, InputStream in) throws IOException {
        nombre = nombre == null || nombre.trim().isEmpty() ? "archivo" : nombre.replaceAll("[\\\\/:*?\"<>|]+", " ").trim();
        if (mime == null || mime.isEmpty() || "application/octet-stream".equals(mime)) {
            String ext = MimeTypeMap.getFileExtensionFromUrl(Uri.encode(nombre));
            String deduce = ext == null ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext.toLowerCase());
            mime = deduce != null ? deduce : "application/octet-stream";
        }
        Uri uri;
        if (Build.VERSION.SDK_INT >= 29) {
            ContentResolver cr = actividad.getContentResolver();
            ContentValues v = new ContentValues();
            v.put(MediaStore.Downloads.DISPLAY_NAME, nombre);
            v.put(MediaStore.Downloads.MIME_TYPE, mime);
            v.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Herramienta Sianco");
            v.put(MediaStore.Downloads.IS_PENDING, 1);
            uri = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (uri == null) throw new IOException("Android no dejó crear el archivo");
            try (OutputStream out = cr.openOutputStream(uri)) {
                copiar(in, out);
            } catch (IOException e) {
                cr.delete(uri, null, null);
                throw e;
            }
            v.clear();
            v.put(MediaStore.Downloads.IS_PENDING, 0);
            cr.update(uri, v, null, null);
            aviso("Guardado en Descargas › Herramienta Sianco");
        } else {
            File dir = ArchivosProvider.carpeta(actividad, "descargas");
            File f = new File(dir, nombre);
            try (OutputStream out = new FileOutputStream(f)) {
                copiar(in, out);
            }
            uri = ArchivosProvider.uri(actividad, "descargas", f.getName());
            aviso("Descargado: " + nombre);
        }
        abrir(uri, mime);
    }

    private static void copiar(InputStream in, OutputStream out) throws IOException {
        if (out == null) throw new IOException("Android no dejó escribir el archivo");
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
    }

    private void abrir(Uri uri, String mime) {
        actividad.runOnUiThread(() -> {
            Intent ver = new Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                actividad.startActivity(ver);
            } catch (ActivityNotFoundException e) {
                Toast.makeText(actividad, "No hay ninguna app para abrir este archivo", Toast.LENGTH_LONG).show();
            }
        });
    }

    private void aviso(String texto) {
        actividad.runOnUiThread(() -> Toast.makeText(actividad, texto, Toast.LENGTH_SHORT).show());
    }
}
