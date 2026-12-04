package com.sianco.herramienta;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Toast;

/**
 * Lo que las paginas piden y la WebView no hace sola. Se expone como window.SiancoAndroid
 * y el script CODIGO lo conecta con lo que ya usan las paginas (window.print,
 * navigator.share, navigator.clipboard y los <a download> con blob:), asi las
 * paginas no cambian.
 */
final class Puente {

    static final String NOMBRE = "SiancoAndroid";

    /** Se inyecta en cada pagina al terminar de cargar. */
    static final String CODIGO = "(function(){"
            + "if (window.__siancoApp) return; window.__siancoApp = true;"
            + "var A = window." + NOMBRE + "; if (!A) return;"
            + "function guardarBlob(href, nombre){"
            + "  fetch(href).then(function(r){return r.blob();}).then(function(b){"
            + "    return new Promise(function(ok,mal){var f=new FileReader();f.onload=function(){ok([f.result,b.type]);};f.onerror=mal;f.readAsDataURL(b);});"
            + "  }).then(function(r){var d=r[0]; A.guardar(nombre||'archivo', r[1]||'', d.substring(d.indexOf(',')+1));})"
            + "  .catch(function(){A.aviso('No se pudo guardar el archivo');});"
            + "}"
            + "var clickOriginal = HTMLAnchorElement.prototype.click;"
            + "HTMLAnchorElement.prototype.click = function(){"
            + "  if (this.href && this.href.indexOf('blob:')===0) { guardarBlob(this.href, this.getAttribute('download')); return; }"
            + "  return clickOriginal.call(this);"
            + "};"
            + "document.addEventListener('click', function(e){"
            + "  var a = e.target && e.target.closest ? e.target.closest('a[href^=\"blob:\"]') : null;"
            + "  if (a) { e.preventDefault(); guardarBlob(a.href, a.getAttribute('download')); }"
            + "}, true);"
            + "window.print = function(){ A.imprimir(document.title || 'Herramienta Sianco'); };"
            + "try { Object.defineProperty(navigator, 'share', {configurable:true, value: function(d){"
            + "  d = d || {}; A.compartir(d.title||'', [d.text, d.url].filter(Boolean).join('\\n')); return Promise.resolve(); }}); } catch(e){}"
            + "try { Object.defineProperty(navigator, 'clipboard', {configurable:true, value: {"
            + "  writeText: function(t){ A.copiar(String(t)); return Promise.resolve(); },"
            + "  readText: function(){ return Promise.reject(new Error('no disponible')); } }}); } catch(e){}"
            + "})();";

    private final Activity actividad;
    private final WebView web;
    private final Descargas descargas;

    Puente(Activity actividad, WebView web, Descargas descargas) {
        this.actividad = actividad;
        this.web = web;
        this.descargas = descargas;
    }

    @JavascriptInterface
    public void guardar(String nombre, String mime, String base64) {
        byte[] datos;
        try {
            datos = Base64.decode(base64, Base64.DEFAULT);
        } catch (IllegalArgumentException e) {
            aviso("No se pudo guardar el archivo");
            return;
        }
        descargas.guardar(nombre, mime, datos);
    }

    @JavascriptInterface
    public void imprimir(String titulo) {
        actividad.runOnUiThread(() -> {
            PrintManager pm = (PrintManager) actividad.getSystemService(Context.PRINT_SERVICE);
            String nombre = titulo.split("\\|")[0].trim();
            if (nombre.isEmpty()) nombre = "Herramienta Sianco";
            pm.print(nombre, web.createPrintDocumentAdapter(nombre), new PrintAttributes.Builder().build());
        });
    }

    @JavascriptInterface
    public void compartir(String titulo, String texto) {
        actividad.runOnUiThread(() -> {
            Intent i = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, texto);
            if (!titulo.isEmpty()) i.putExtra(Intent.EXTRA_SUBJECT, titulo);
            actividad.startActivity(Intent.createChooser(i, "Compartir"));
        });
    }

    @JavascriptInterface
    public void copiar(String texto) {
        actividad.runOnUiThread(() -> {
            ClipboardManager cm = (ClipboardManager) actividad.getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("Herramienta Sianco", texto));
            // Android 13+ ya muestra su propio aviso de "copiado"
            if (android.os.Build.VERSION.SDK_INT < 33) Toast.makeText(actividad, "Copiado", Toast.LENGTH_SHORT).show();
        });
    }

    @JavascriptInterface
    public void aviso(String texto) {
        actividad.runOnUiThread(() -> Toast.makeText(actividad, texto, Toast.LENGTH_SHORT).show());
    }
}
