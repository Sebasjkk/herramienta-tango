package com.sianco.herramienta;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Environment;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import android.webkit.MimeTypeMap;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;

/**
 * Pasa archivos de la app a otras apps (camara, visor de PDF, Excel) sin pedir
 * permisos de almacenamiento. Dos carpetas:
 *   content://<paquete>.archivos/fotos/<nombre>       fotos para el escaner (cache)
 *   content://<paquete>.archivos/descargas/<nombre>   Excel y PDF descargados (Android 9 y anteriores)
 */
public class ArchivosProvider extends ContentProvider {

    static Uri uri(Context c, String carpeta, String nombre) {
        return new Uri.Builder().scheme("content").authority(c.getPackageName() + ".archivos")
                .appendPath(carpeta).appendPath(nombre).build();
    }

    static File carpeta(Context c, String carpeta) {
        File externa = "fotos".equals(carpeta) ? null : c.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
        File d = "fotos".equals(carpeta) ? new File(c.getCacheDir(), "fotos")
                : externa != null ? externa : new File(c.getFilesDir(), "descargas");
        //noinspection ResultOfMethodCallIgnored
        d.mkdirs();
        return d;
    }

    private File archivo(Uri uri) throws FileNotFoundException {
        if (uri.getPathSegments().size() != 2) throw new FileNotFoundException(uri.toString());
        String nombreCarpeta = uri.getPathSegments().get(0);
        if (!"fotos".equals(nombreCarpeta) && !"descargas".equals(nombreCarpeta)) throw new FileNotFoundException(uri.toString());
        File dir = carpeta(getContext(), nombreCarpeta);
        File f = new File(dir, uri.getPathSegments().get(1));
        try {
            // Nada de "../": solo archivos de esa carpeta
            if (!f.getCanonicalFile().getParentFile().equals(dir.getCanonicalFile())) throw new FileNotFoundException(uri.toString());
        } catch (IOException e) {
            throw new FileNotFoundException(uri.toString());
        }
        return f;
    }

    @Override public boolean onCreate() { return true; }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        return ParcelFileDescriptor.open(archivo(uri), ParcelFileDescriptor.parseMode(mode));
    }

    @Override
    public String getType(Uri uri) {
        String ext = MimeTypeMap.getFileExtensionFromUrl(Uri.encode(uri.getLastPathSegment()));
        String tipo = ext == null ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext.toLowerCase());
        return tipo != null ? tipo : "application/octet-stream";
    }

    @Override
    public Cursor query(Uri uri, String[] columnas, String seleccion, String[] args, String orden) {
        File f;
        try { f = archivo(uri); } catch (FileNotFoundException e) { return null; }
        if (columnas == null) columnas = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor c = new MatrixCursor(columnas, 1);
        Object[] fila = new Object[columnas.length];
        for (int i = 0; i < columnas.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(columnas[i])) fila[i] = f.getName();
            else if (OpenableColumns.SIZE.equals(columnas[i])) fila[i] = f.length();
        }
        c.addRow(fila);
        return c;
    }

    @Override public Uri insert(Uri uri, ContentValues v) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String s, String[] a) { return 0; }
    @Override public int update(Uri uri, ContentValues v, String s, String[] a) { return 0; }
}
