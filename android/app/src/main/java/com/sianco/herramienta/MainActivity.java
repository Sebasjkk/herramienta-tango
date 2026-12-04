package com.sianco.herramienta;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.util.ArrayList;
import java.util.List;

/**
 * Una sola pantalla: la WebView con las paginas de la Herramienta, y encima, cuando hace
 * falta, el panel para elegir la PC (primera vez o "Cambiar PC") o el aviso de que no se
 * pudo conectar.
 */
public class MainActivity extends Activity {

    static final String ACCION_CONFIGURAR = "com.sianco.herramienta.CONFIGURAR";

    private static final int PEDIDO_ARCHIVO = 1;
    private static final int FONDO = Color.parseColor("#08080B");
    private static final int PAPEL = Color.parseColor("#111116");
    private static final int LINEA = Color.parseColor("#25252F");
    private static final int TEXTO = Color.parseColor("#EDEDF2");
    private static final int TEXTO_2 = Color.parseColor("#9A9AAD");
    private static final int ACENTO = Color.parseColor("#8B5CF6");
    private static final int ERROR = Color.parseColor("#FB7185");

    private SharedPreferences prefs;
    private WebView web;
    private LinearLayout panel;
    private ScrollView contenedorPanel;
    private ProgressBar cargando;
    private Descargas descargas;

    private String servidor;                       // "http://192.168.0.20:8085"
    private boolean errorEnPagina;
    private ValueCallback<Uri[]> esperaArchivos;   // input type=file de la pagina
    private Uri fotoPendiente;                     // donde la camara deja la foto

    // ------------------------------------------------------------------ ciclo de vida

    @Override
    protected void onCreate(Bundle guardado) {
        super.onCreate(guardado);
        prefs = getSharedPreferences("herramienta", MODE_PRIVATE);
        descargas = new Descargas(this);

        FrameLayout raiz = new FrameLayout(this);
        raiz.setBackgroundColor(FONDO);
        web = new WebView(this);
        configurarWeb();
        raiz.addView(web, new FrameLayout.LayoutParams(-1, -1));

        cargando = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        cargando.setIndeterminate(true);
        cargando.setVisibility(View.GONE);
        raiz.addView(cargando, new FrameLayout.LayoutParams(-1, dp(4), Gravity.TOP));

        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(FONDO);
        contenedorPanel = new ScrollView(this);
        contenedorPanel.setFillViewport(true);
        contenedorPanel.setBackgroundColor(FONDO);
        contenedorPanel.setVisibility(View.GONE);
        contenedorPanel.addView(panel);
        raiz.addView(contenedorPanel, new FrameLayout.LayoutParams(-1, -1));

        // Android 15 dibuja la app debajo de las barras del sistema: se corre el contenido
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            raiz.setOnApplyWindowInsetsListener((v, in) -> {
                Insets i = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime() | WindowInsets.Type.displayCutout());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        setContentView(raiz);

        servidor = prefs.getString("servidor", null);
        if (servidor == null || ACCION_CONFIGURAR.equals(getIntent().getAction())) {
            mostrarConfiguracion(null);
        } else if (guardado != null && web.restoreState(guardado) != null) {
            // volvio con la pagina donde estaba
        } else {
            abrir(servidor + "/");
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (ACCION_CONFIGURAR.equals(intent.getAction())) mostrarConfiguracion(null);
    }

    @Override
    protected void onSaveInstanceState(Bundle estado) {
        super.onSaveInstanceState(estado);
        web.saveState(estado);
    }

    @Override protected void onResume() { super.onResume(); web.onResume(); }
    @Override protected void onPause() { web.onPause(); super.onPause(); }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    @SuppressWarnings("deprecation")
    @Override
    public void onBackPressed() {
        boolean conPanel = contenedorPanel.getVisibility() == View.VISIBLE;
        if (conPanel && servidor != null && !errorEnPagina && web.getUrl() != null) {
            ocultarPanel();
        } else if (!conPanel && web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }

    // ------------------------------------------------------------------ WebView

    @SuppressLint("SetJavaScriptEnabled")
    private void configurarWeb() {
        web.setBackgroundColor(FONDO);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);          // las paginas guardan lo ultimo que se vio
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setUserAgentString(s.getUserAgentString() + " HerramientaSiancoApp/" + version());

        web.addJavascriptInterface(new Puente(this, web, descargas), Puente.NOMBRE);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (esDeLaHerramienta(u)) return false;
                // WhatsApp, mail, telefono, mapas, otras paginas: a la app que corresponda
                try {
                    Intent i = "intent".equals(u.getScheme())
                            ? Intent.parseUri(u.toString(), Intent.URI_INTENT_SCHEME)
                            : new Intent(Intent.ACTION_VIEW, u);
                    i.addCategory(Intent.CATEGORY_BROWSABLE);
                    startActivity(i);
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "No hay ninguna app para abrir ese link", Toast.LENGTH_SHORT).show();
                }
                return true;
            }

            @Override
            public void onPageStarted(WebView v, String url, android.graphics.Bitmap icono) {
                errorEnPagina = false;
                cargando.setVisibility(View.VISIBLE);
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                cargando.setVisibility(View.GONE);
                if (esDeLaHerramienta(Uri.parse(url))) v.evaluateJavascript(Puente.CODIGO, null);
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (!r.isForMainFrame()) return;
                errorEnPagina = true;
                cargando.setVisibility(View.GONE);
                mostrarError(String.valueOf(e.getDescription()));
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> callback, FileChooserParams p) {
                return elegirArchivo(callback, p);
            }
        });

        web.setDownloadListener((url, agente, disposicion, mime, largo) -> {
            if (url.startsWith("blob:")) {
                // Normalmente lo atrapa Puente.CODIGO antes; por si algun link se escapa
                web.evaluateJavascript("fetch(" + org.json.JSONObject.quote(url) + ").then(r=>r.blob()).then(b=>new Promise(ok=>{const f=new FileReader();f.onload=()=>ok([f.result,b.type]);f.readAsDataURL(b);}))"
                        + ".then(r=>" + Puente.NOMBRE + ".guardar('archivo',r[1],r[0].substring(r[0].indexOf(',')+1)))", null);
            } else if (url.startsWith("http")) {
                descargas.descargar(url, disposicion, mime);
            }
        });
    }

    private boolean esDeLaHerramienta(Uri u) {
        if (servidor == null || u == null || u.getHost() == null) return false;
        Uri s = Uri.parse(servidor);
        int pu = u.getPort() == -1 ? 80 : u.getPort();
        int ps = s.getPort() == -1 ? 80 : s.getPort();
        return u.getHost().equalsIgnoreCase(s.getHost()) && pu == ps;
    }

    private void abrir(String url) {
        ocultarPanel();
        web.loadUrl(url);
    }

    // ------------------------------------------------------------------ fotos y archivos (escaner, inventario Excel)

    private boolean elegirArchivo(ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams p) {
        if (esperaArchivos != null) esperaArchivos.onReceiveValue(null);
        esperaArchivos = callback;
        fotoPendiente = null;

        boolean imagen = false;
        List<String> tipos = new ArrayList<>();
        for (String t : p.getAcceptTypes()) {
            for (String parte : t.split(",")) {
                parte = parte.trim().toLowerCase();
                if (parte.isEmpty()) continue;
                if (parte.startsWith("image/")) imagen = true;
                if (parte.equals(".xls")) tipos.add("application/vnd.ms-excel");
                else if (parte.equals(".xlsx")) tipos.add("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
                else if (parte.contains("/")) tipos.add(parte);
            }
        }

        Intent buscar = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE);
        // Los .xls/.xlsx a veces vienen con otro tipo segun el administrador de archivos: se deja elegir cualquiera
        buscar.setType(imagen && !tipos.isEmpty() ? "image/*" : "*/*");
        if (p.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) buscar.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);

        Intent camara = imagen ? intentCamara() : null;
        Intent lanzar;
        if (camara != null && p.isCaptureEnabled()) {
            lanzar = camara;
        } else {
            lanzar = Intent.createChooser(buscar, imagen ? "Sacar o elegir una foto" : "Elegir archivo");
            if (camara != null) lanzar.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camara});
        }
        try {
            startActivityForResult(lanzar, PEDIDO_ARCHIVO);
            return true;
        } catch (ActivityNotFoundException e) {
            esperaArchivos = null;
            Toast.makeText(this, "No hay ninguna app para elegir el archivo", Toast.LENGTH_SHORT).show();
            return false;
        }
    }

    private Intent intentCamara() {
        File dir = ArchivosProvider.carpeta(this, "fotos");
        File[] viejas = dir.listFiles();
        if (viejas != null) for (File f : viejas) //noinspection ResultOfMethodCallIgnored
            f.delete();
        String nombre = "foto-" + System.currentTimeMillis() + ".jpg";
        fotoPendiente = ArchivosProvider.uri(this, "fotos", nombre);
        Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, fotoPendiente)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        i.setClipData(ClipData.newRawUri("foto", fotoPendiente));
        if (i.resolveActivity(getPackageManager()) == null) { fotoPendiente = null; return null; }
        return i;
    }

    @Override
    protected void onActivityResult(int pedido, int resultado, Intent datos) {
        if (pedido != PEDIDO_ARCHIVO || esperaArchivos == null) {
            super.onActivityResult(pedido, resultado, datos);
            return;
        }
        Uri[] elegidos = null;
        if (resultado == RESULT_OK) {
            if (datos != null && datos.getClipData() != null && datos.getClipData().getItemCount() > 0) {
                ClipData cd = datos.getClipData();
                elegidos = new Uri[cd.getItemCount()];
                for (int i = 0; i < cd.getItemCount(); i++) elegidos[i] = cd.getItemAt(i).getUri();
            } else if (datos != null && datos.getData() != null) {
                elegidos = new Uri[]{datos.getData()};
            } else if (fotoPendiente != null) {
                // La camara no devuelve nada: la foto quedo donde se le pidio
                File f = new File(ArchivosProvider.carpeta(this, "fotos"), fotoPendiente.getLastPathSegment());
                if (f.length() > 0) elegidos = new Uri[]{fotoPendiente};
            }
        }
        esperaArchivos.onReceiveValue(elegidos);
        esperaArchivos = null;
    }

    // ------------------------------------------------------------------ paneles: elegir PC y error de conexion

    private void ocultarPanel() {
        contenedorPanel.setVisibility(View.GONE);
    }

    private void prepararPanel() {
        panel.removeAllViews();
        panel.setPadding(dp(24), dp(40), dp(24), dp(24));
        contenedorPanel.scrollTo(0, 0);
        contenedorPanel.setVisibility(View.VISIBLE);

        TextView marca = texto("Herramienta Sianco", 24, TEXTO);
        marca.setTypeface(Typeface.DEFAULT_BOLD);
        panel.addView(marca);
    }

    private void mostrarError(String detalle) {
        prepararPanel();
        TextView t = texto("No se pudo conectar con la Herramienta", 18, ERROR);
        margen(t, 24);
        panel.addView(t);
        panel.addView(margen(texto("PC: " + (servidor == null ? "" : servidor.replace("http://", "")) + "\n(" + detalle + ")", 14, TEXTO_2), 8));
        panel.addView(margen(texto("Fijate que el celular esté conectado al WiFi de la oficina y que la PC con la Herramienta esté prendida.", 15, TEXTO), 16));

        panel.addView(margen(boton("Reintentar", true, v -> abrir(web.getUrl() != null && esDeLaHerramienta(Uri.parse(web.getUrl())) ? web.getUrl() : servidor + "/")), 24));
        TextView estado = margen(texto("", 14, TEXTO_2), 12);
        panel.addView(margen(boton("Buscar la PC en la red", false, v -> buscarEnLaRed(estado)), 12));
        panel.addView(margen(boton("Cambiar dirección", false, v -> mostrarConfiguracion(null)), 12));
        panel.addView(estado);
    }

    private void mostrarConfiguracion(String mensaje) {
        prepararPanel();
        panel.addView(margen(texto("Dirección de la PC donde está instalada la Herramienta. "
                + "Aparece en la PC, en Configuración, o en el link que se usa desde el navegador del celular.", 15, TEXTO), 16));

        EditText campo = new EditText(this);
        campo.setSingleLine(true);
        campo.setHint("192.168.0.20:8085");
        campo.setHintTextColor(Color.parseColor("#66667C"));
        campo.setTextColor(TEXTO);
        campo.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        campo.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        campo.setImeOptions(EditorInfo.IME_ACTION_GO);
        campo.setPadding(dp(14), dp(12), dp(14), dp(12));
        campo.setBackground(borde(PAPEL, LINEA));
        if (servidor != null) campo.setText(servidor.replace("http://", ""));
        panel.addView(margen(campo, 20));

        TextView estado = margen(texto(mensaje == null ? "" : mensaje, 14, TEXTO_2), 12);
        Runnable conectar = () -> {
            String base = Buscador.normalizar(campo.getText().toString());
            if (base == null) { estado.setTextColor(ERROR); estado.setText("Escribí la dirección, por ejemplo 192.168.0.20:8085"); return; }
            estado.setTextColor(TEXTO_2);
            estado.setText("Probando " + base.replace("http://", "") + "…");
            new Thread(() -> {
                String version = Buscador.probar(base, 4000);
                runOnUiThread(() -> {
                    if (version != null) usar(base);
                    else { estado.setTextColor(ERROR); estado.setText("En esa dirección no responde la Herramienta. Revisá el número o tocá «Buscar la PC en la red»."); }
                });
            }).start();
        };
        campo.setOnEditorActionListener((v, accion, ev) -> { conectar.run(); return true; });
        panel.addView(margen(boton("Conectar", true, v -> conectar.run()), 16));
        panel.addView(margen(boton("Buscar la PC en la red", false, v -> buscarEnLaRed(estado)), 12));
        if (servidor != null) panel.addView(margen(boton("Volver", false, v -> {
            if (web.getUrl() == null || errorEnPagina) abrir(servidor + "/"); else ocultarPanel();
        }), 12));
        panel.addView(estado);
    }

    private void buscarEnLaRed(TextView estado) {
        estado.setTextColor(TEXTO_2);
        estado.setText("Buscando la Herramienta en el WiFi… (unos segundos)");
        new Thread(() -> {
            List<String> encontrados = Buscador.buscarEnLaRed();
            runOnUiThread(() -> {
                if (encontrados.isEmpty()) {
                    estado.setTextColor(ERROR);
                    estado.setText("No se encontró. ¿El celular está en el WiFi de la oficina y la PC está prendida con la Herramienta abierta?");
                } else if (encontrados.size() == 1) {
                    usar(encontrados.get(0));
                } else {
                    String[] opciones = new String[encontrados.size()];
                    for (int i = 0; i < opciones.length; i++) opciones[i] = encontrados.get(i).replace("http://", "");
                    new AlertDialog.Builder(this).setTitle("Se encontró en varias PC")
                            .setItems(opciones, (d, i) -> usar(encontrados.get(i))).show();
                }
            });
        }).start();
    }

    private void usar(String base) {
        boolean cambio = !base.equals(servidor);
        servidor = base;
        prefs.edit().putString("servidor", base).apply();
        if (cambio) web.clearHistory();
        Toast.makeText(this, "Conectado a " + base.replace("http://", ""), Toast.LENGTH_SHORT).show();
        abrir(base + "/");
    }

    // ------------------------------------------------------------------ utilidades de interfaz

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private TextView texto(String t, int sp, int color) {
        TextView v = new TextView(this);
        v.setText(t);
        v.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        v.setTextColor(color);
        v.setLineSpacing(0, 1.15f);
        return v;
    }

    private <T extends View> T margen(T v, int arriba) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(arriba);
        v.setLayoutParams(lp);
        return v;
    }

    private Button boton(String t, boolean principal, View.OnClickListener al) {
        Button b = new Button(this);
        b.setText(t);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        b.setTextColor(principal ? Color.WHITE : TEXTO);
        b.setBackground(borde(principal ? ACENTO : PAPEL, principal ? ACENTO : LINEA));
        b.setMinHeight(dp(48));
        b.setOnClickListener(al);
        return b;
    }

    private GradientDrawable borde(int fondo, int linea) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fondo);
        g.setStroke(dp(1), linea);
        g.setCornerRadius(dp(10));
        return g;
    }

    private String version() {
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
            return pi.versionName;
        } catch (Exception e) {
            return "?";
        }
    }
}
