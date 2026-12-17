// Herramienta Sianco: lo comun a todas las paginas para los usuarios.
// Arma la navegacion (barra lateral en la PC, pestañas abajo en el celular),
// muestra si hay conexion con Tango, recarga la pagina cuando el programa se
// actualiza y trae utilidades para pedir datos y dar formato.
//
// Cada pagina incluye este archivo y llama a HT.iniciar("<id del modulo>").
// Para agregar un modulo nuevo se suma a MODULOS (con su seccion). El menu muestra las SECCIONES;
// adentro de una seccion con varias pantallas, arriba de cada una van pestañas para pasar de una a otra.
window.HT = (() => {
  "use strict";

  const ICONOS = {
    inicio: '<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/>',
    plata: '<circle cx="12" cy="12" r="8.5"/><path d="M14.8 9.2c-.5-.9-1.5-1.4-2.8-1.4-1.6 0-2.8.8-2.8 2.1 0 2.9 5.8 1.5 5.8 4.3 0 1.3-1.2 2.1-2.9 2.1-1.4 0-2.5-.6-3-1.6M12 6v1.8M12 16.3V18"/>',
    barco: '<path d="M3.5 15.5h17l-2.2 4H5.7z"/><path d="M6 15.5V10h12v5.5M9 10V6.5h6V10M12 4v2.5"/>',
    avion: '<path d="M10.6 13.4 3.6 11l1.2-1.3 7.2 1.1 4.7-4.9c.9-1 2.4-1.2 3-.6.6.6.4 2.1-.6 3l-4.9 4.7 1.1 7.2-1.3 1.2-2.4-7z"/>',
    camino: '<path d="M3.5 7.5h10v9h-10zM13.5 10.5h3.8l3.2 3.2v2.8h-7"/><circle cx="7" cy="17.5" r="1.6"/><circle cx="17" cy="17.5" r="1.6"/>',
    mas: '<circle cx="5.5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="18.5" cy="12" r="1.4"/>',
    buscar: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    stock: '<path d="M4 8.5 12 4l8 4.5v7L12 20l-8-4.5z"/><path d="M4 8.5 12 13l8-4.5M12 13v7"/>',
    sugerido: '<path d="M4 18.5 9.5 13l3.5 3.5L20 9.5"/><path d="M15 9.5h5v5"/>',
    precios: '<path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8.3 8.3a1 1 0 0 1 0 1.4l-7.2 7.2a1 1 0 0 1-1.4 0z"/><circle cx="8" cy="8" r="1.4"/>',
    etiquetas: '<path d="M3.5 6.5h11l6 5.5-6 5.5h-11z"/><circle cx="8" cy="12" r="1.3"/>',
    codigos: '<path d="M4 5.5v13M7 5.5v13M10.5 5.5v13M13 5.5v13M16.5 5.5v13M20 5.5v13"/>',
    remitos: '<path d="M3 7.5h10v9H3z"/><path d="M13 10.5h4l3 3v3h-7z"/><circle cx="7" cy="17.5" r="1.6"/><circle cx="16.5" cy="17.5" r="1.6"/>',
    pedidos: '<path d="M6 3.5h12v17l-3-2-3 2-3-2-3 2z"/><path d="M9 8.5h6M9 12h6"/>',
    recuento: '<path d="M8 4.5h8v2.5H8z"/><path d="M8 5.5H5.5v15h13v-15H16"/><path d="M8.5 12l2 2 4-4M8.5 17h7"/>',
    historial: '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4 4.5v3.8h3.8"/><path d="M12 8v4.3l2.8 1.8"/>',
    ajuste: '<path d="M5 4v16M12 4v16M19 4v16"/><circle cx="5" cy="15" r="2.2"/><circle cx="12" cy="8.5" r="2.2"/><circle cx="19" cy="13" r="2.2"/>',
    mezclas: '<path d="M9 3.5h6M10 3.5v5.2L5 18a1.6 1.6 0 0 0 1.4 2.5h11.2A1.6 1.6 0 0 0 19 18l-5-9.3V3.5"/><path d="M7.2 14h9.6"/>',
    cotizaciones: '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5M9 12.5h7M9 16h5"/>',
    usuarios: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.6-3.3 3-5 6-5s5.4 1.7 6 5"/><path d="M16 5.2a3 3 0 0 1 0 5.6M18 14.4c1.6.7 2.6 2.2 3 4.6"/>',
    faltantes: '<path d="M4 8.5 12 4l8 4.5v7L12 20l-8-4.5z"/><path d="M12 8.5v4.5M12 15.8v.2"/>',
    persona: '<circle cx="12" cy="8" r="3.6"/><path d="M4.5 20c.8-3.9 3.7-6 7.5-6s6.7 2.1 7.5 6"/>',
    ajustes: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  };
  // Configuracion (conexion con Tango, modo servidor, actualizaciones): solo en la PC donde corre el programa,
  // que es la unica a la que el servidor le deja cambiar esas cosas.
  const ES_LOCAL = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
  // Secciones del menu. Las que tienen varias pantallas muestran pestañas arriba de cada una.
  // movil: va en la barra de abajo del celular; el resto queda en "Más"
  const SECCIONES = [
    { id: "inicio", titulo: "Inicio", corto: "Inicio", icono: "inicio", movil: true },
    { id: "buscar", titulo: "Buscar artículo", corto: "Buscar", icono: "buscar", movil: true },
    { id: "clientes", titulo: "Clientes", corto: "Clientes", icono: "usuarios" },
    { id: "ventas", titulo: "Ventas", corto: "Ventas", icono: "cotizaciones", movil: true },
    { id: "precios", titulo: "Precios", corto: "Precios", icono: "precios" },
    { id: "stock", titulo: "Stock", corto: "Stock", icono: "stock", movil: true },
    { id: "inventario", titulo: "Inventario", corto: "Inventario", icono: "recuento" },
    { id: "importaciones", titulo: "Importaciones", corto: "Import.", icono: "barco" },
    { id: "historial", titulo: "Historial", corto: "Historial", icono: "historial" },
  ];
  // Pantallas, en el orden de sus pestañas. grupo = titulo de su seccion (lo muestra el buscador Ctrl K)
  const MODULOS = [
    { id: "inicio", seccion: "inicio", titulo: "Inicio", href: "/", icono: "inicio" },
    { id: "buscar", seccion: "buscar", titulo: "Buscar artículo", href: "/buscar", icono: "buscar" },
    { id: "clientes", seccion: "clientes", titulo: "Clientes", href: "/clientes", icono: "usuarios" },
    { id: "cobranzas", seccion: "clientes", titulo: "Cobranzas", href: "/cobranzas", icono: "plata" },
    { id: "cotizaciones", seccion: "ventas", titulo: "Cotizaciones", href: "/cotizaciones", icono: "cotizaciones" },
    { id: "pedidos", seccion: "ventas", titulo: "Pedidos", href: "/pedidos", icono: "pedidos" },
    { id: "remitos", seccion: "ventas", titulo: "Remitos", href: "/remitos", icono: "remitos" },
    { id: "pendientes", seccion: "ventas", titulo: "Pendientes", href: "/pendientes", icono: "pedidos" },
    { id: "sin-remito", seccion: "ventas", titulo: "Facturas sin remito", href: "/sin-remito", icono: "remitos" },
    { id: "etiquetas", seccion: "ventas", titulo: "Etiquetas de envío", href: "/etiquetas", icono: "etiquetas" },
    { id: "precios", seccion: "precios", titulo: "Listas de precios", href: "/precios", icono: "precios" },
    { id: "precio-sugerido", seccion: "precios", titulo: "Precio sugerido", href: "/precio-sugerido", icono: "sugerido" },
    { id: "costos-producto", seccion: "precios", titulo: "Costos por producto", href: "/costos-producto", icono: "plata" },
    { id: "historial-costos", seccion: "precios", titulo: "Subas de costo", href: "/historial-costos", icono: "historial" },
    { id: "stock", seccion: "stock", titulo: "Stock por partida", href: "/stock", icono: "stock" },
    { id: "mezclas", seccion: "stock", titulo: "Mezclas", href: "/mezclas", icono: "mezclas" },
    { id: "faltantes", seccion: "stock", titulo: "Faltantes repuestos", href: "/faltantes", icono: "faltantes" },
    { id: "partidas", seccion: "stock", titulo: "Trazabilidad", href: "/partidas", icono: "codigos" },
    { id: "valorizacion", seccion: "stock", titulo: "Valorización", href: "/valorizacion", icono: "plata" },
    { id: "ajuste-stock", seccion: "inventario", titulo: "Ajuste de stock", href: "/ajuste-stock", icono: "ajuste" },
    { id: "recuento", seccion: "inventario", titulo: "Recuento", href: "/recuento", icono: "recuento" },
    { id: "duplicados", seccion: "inventario", titulo: "Duplicados", href: "/duplicados", icono: "buscar" },
    { id: "carpetas", seccion: "importaciones", titulo: "Carpetas", href: "/importaciones", icono: "barco" },
    { id: "costos", seccion: "importaciones", titulo: "Costos", href: "/costos", icono: "plata" },
    { id: "ordenes-compra", seccion: "importaciones", titulo: "Órdenes de compra", href: "/ordenes-compra", icono: "pedidos" },
    { id: "generar-sap", seccion: "importaciones", titulo: "Generar SAP", href: "/generar-sap", icono: "codigos" },
    { id: "historial", seccion: "historial", titulo: "Historial", href: "/historial", icono: "historial" },
    { id: "cambios-tango", seccion: "historial", titulo: "Cambios en Tango", href: "/cambios-tango", icono: "precios" },
    { id: "consola-sql", seccion: "historial", titulo: "Consola SQL", href: "/consola-sql", icono: "codigos", dev: true },
  ];
  // Modo desarrollador: un interruptor que cada equipo recuerda. Prendido muestra lo tecnico (Consola SQL,
  // cambios en la base, numeros internos de Tango); apagado lo esconde del menu. No es una seguridad:
  // quien quiera lo prende. Las pantallas dev: true siguen abriendo si se entra con su direccion.
  const DESARROLLADOR = (() => { try { return localStorage.getItem("ht_desarrollador") === "1"; } catch { return false; } })();
  const visible = m => !m.dev || DESARROLLADOR;
  for (const m of MODULOS) {
    const s = SECCIONES.find(x => x.id === m.seccion);
    if (s.id !== m.id || MODULOS.filter(y => y.seccion === s.id).length > 1) m.grupo = s.titulo;
  }
  const paginasDe = idSeccion => MODULOS.filter(m => m.seccion === idSeccion && visible(m));
  const seccionDe = idModulo => (MODULOS.find(m => m.id === idModulo) || {}).seccion;
  // Al tocar una seccion se vuelve a la ultima pestaña que se uso ahi (cada equipo lo recuerda)
  function hrefSeccion(s) {
    const pags = paginasDe(s.id);
    let ultima = null;
    try { ultima = localStorage.getItem("ht_seccion_" + s.id); } catch {}
    return (pags.find(m => m.id === ultima) || pags[0]).href;
  }

  // ---------------------------------------------------------------- tema (oscuro / claro) y tamaño de letra
  // El oscuro es el predeterminado. "auto" sigue lo que tenga elegido el equipo (Windows o el celular).
  // Cada equipo lo recuerda. Cada pagina lo aplica antes de dibujarse (script en el <head>).
  const TEMAS = [["oscuro", "Oscuro"], ["claro", "Claro"], ["auto", "Automático"]];
  const LETRAS = [["normal", "Normal"], ["grande", "Grande"]];
  const leerTema = () => { try { return localStorage.getItem("ht_tema") || "oscuro"; } catch { return "oscuro"; } };
  const leerLetra = () => { try { return localStorage.getItem("ht_letra") || "normal"; } catch { return "normal"; } };
  const oscuroDelEquipo = window.matchMedia("(prefers-color-scheme: dark)");
  function aplicarTema(tema) {
    const raiz = document.documentElement;
    raiz.dataset.tema = tema;
    const oscuro = tema === "oscuro" || (tema === "auto" && oscuroDelEquipo.matches);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = oscuro ? "#08080B" : "#F3F3F7";
    for (const b of document.querySelectorAll(".tema-op[data-tema]")) b.setAttribute("aria-pressed", String(b.dataset.tema === tema));
  }
  function aplicarLetra(letra) {
    if (letra === "grande") document.documentElement.dataset.letra = "grande"; else delete document.documentElement.dataset.letra;
    for (const b of document.querySelectorAll(".tema-op[data-letra]")) b.setAttribute("aria-pressed", String(b.dataset.letra === letra));
  }
  function elegirTema(tema) {
    try { localStorage.setItem("ht_tema", tema); } catch {}
    aplicarTema(tema);
  }
  function elegirLetra(letra) {
    try { localStorage.setItem("ht_letra", letra); } catch {}
    aplicarLetra(letra);
  }
  aplicarTema(leerTema());
  aplicarLetra(leerLetra());
  oscuroDelEquipo.addEventListener?.("change", () => aplicarTema(leerTema()));
  // Botonera de opciones (tema: Oscuro / Claro / Automatico; letra: Normal / Grande)
  function botonera(opciones, dato, actual, elegir, nombre) {
    const g = el("div", "tema");
    g.setAttribute("role", "group"); g.setAttribute("aria-label", nombre);
    for (const [id, texto] of opciones) {
      const b = el("button", "tema-op", texto); b.type = "button"; b.dataset[dato] = id;
      b.setAttribute("aria-pressed", String(actual === id));
      b.addEventListener("click", () => elegir(id));
      g.append(b);
    }
    return g;
  }
  const selectorTema = () => botonera(TEMAS, "tema", leerTema(), elegirTema, "Tema");
  // Al cambiarlo se recarga la pagina para que el menu y las pantallas se armen de nuevo
  const selectorDesarrollador = () => botonera([["0", "Apagado"], ["1", "Prendido"]], "dev", DESARROLLADOR ? "1" : "0", v => {
    try { if (v === "1") localStorage.setItem("ht_desarrollador", "1"); else localStorage.removeItem("ht_desarrollador"); } catch {}
    location.reload();
  }, "Modo desarrollador");
  const selectorLetra = () => botonera(LETRAS, "letra", leerLetra(), elegirLetra, "Tamaño de letra");

  // ---------------------------------------------------------------- utilidades
  const $ = id => document.getElementById(id);
  function el(tag, clase, texto) {
    const e = document.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }
  const norm = s => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
  const sinCeros = s => (s || "").replace(/^0+/, "");
  const tokens = s => norm(s).split(/\s+/).filter(Boolean);
  const fmt = new Intl.NumberFormat("es-AR", { maximumFractionDigits: 2 });
  const fmtPrecio = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  // Cantidades: enteras sin decimales; si no, siempre con 2 (350,90 kg y 36,75 kg se leen parejo)
  const fmt2 = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = n => (Math.abs(n - Math.round(n)) < 0.005 ? fmt.format(Math.round(n)) : fmt2.format(n)).replace("-", "−");
  const hora = d => d.toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit", hour12: false });
  // Fecha AAAA-MM-DD en formato argentino; si no es una fecha valida, el texto tal cual
  const fecha = iso => {
    if (!iso) return "";
    const d = new Date(String(iso).slice(0, 10) + "T00:00:00");
    return isNaN(d) ? String(iso) : d.toLocaleDateString("es-AR");
  };
  // Fecha y hora en un solo estilo: "hoy 13:17", "ayer 9:05" o "26/11/2026 13:17" (24 h)
  // conEl: para usar en una frase ("cargado el 26/11/2026 13:17", "cargado hoy 13:17")
  const fechaHora = (iso, conEl) => {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return String(iso);
    const dia = x => x.toDateString(), ayer = new Date(); ayer.setDate(ayer.getDate() - 1);
    const pre = dia(d) === dia(new Date()) ? "hoy" : dia(d) === dia(ayer) ? "ayer" : d.toLocaleDateString("es-AR");
    return (conEl && pre.includes("/") ? "el " : "") + pre + " " + hora(d);
  };
  const unidad = um => ({ KG: "kg", KGR: "kg", UNI: "u.", "C/U": "u.", UN: "u." })[(um || "").toUpperCase()] || (um || "").toLowerCase();

  // ---------------------------------------------------------------- datos guardados en el equipo
  // La ultima respuesta de cada consulta queda guardada (IndexedDB: entra mucho mas que en
  // localStorage). Al abrir una pantalla se muestra enseguida lo guardado, con su hora, y se
  // pide lo nuevo por detras. Si algo falla aca, simplemente no hay datos guardados.
  const GUARDADO_MAX_HORAS = 48;     // mas viejo que esto no se muestra
  let _db = null;
  function base() {
    if (_db) return _db;
    _db = new Promise(resolver => {
      try {
        const r = indexedDB.open("herramienta-tango", 1);
        r.onupgradeneeded = () => r.result.createObjectStore("respuestas");
        r.onsuccess = () => resolver(r.result);
        r.onerror = r.onblocked = () => resolver(null);
      } catch { resolver(null); }
    });
    return _db;
  }
  async function guardado(ruta) {
    const db = await base();
    if (!db) return null;
    return new Promise(resolver => {
      try {
        const r = db.transaction("respuestas").objectStore("respuestas").get(ruta);
        r.onsuccess = () => {
          const d = r.result;
          resolver(d && Date.now() - new Date(d.actualizado) < GUARDADO_MAX_HORAS * 3600e3 ? { ...d, guardado: true } : null);
        };
        r.onerror = () => resolver(null);
      } catch { resolver(null); }
    });
  }
  async function guardar(ruta, d) {
    const db = await base();
    if (!db) return;
    try { db.transaction("respuestas", "readwrite").objectStore("respuestas").put(d, ruta); } catch {}
  }

  // Los errores llevan "origen", para decir de quien es la falla:
  //   red: no se llega al programa del servidor · tango: Tango no respondio o rechazo el pedido
  //   config: falta configurar · dato: el pedido estaba mal · programa: error interno
  // opciones.previo(d): se llama enseguida con lo guardado en el equipo (d.guardado = true),
  // antes de que llegue la respuesta nueva. Sin "previo" no se usa lo guardado.
  async function pedir(ruta, forzar, opciones) {
    const previo = opciones && opciones.previo;
    if (previo && !forzar) {
      guardado(ruta).then(d => { if (d && !pedir._llego.has(ruta)) { try { previo(d); } catch (e) { console.error(e); } } });
    }
    pedir._llego.delete(ruta);
    const d = await pedirRed(ruta, forzar);
    pedir._llego.add(ruta);
    if (previo) guardar(ruta, { ok: d.ok, actualizado: d.actualizado, datos: d.datos });
    return d;
  }
  pedir._llego = new Set();

  async function pedirRed(ruta, forzar) {
    let r;
    try {
      r = await fetch(ruta + (forzar ? (ruta.includes("?") ? "&" : "?") + "refrescar=1" : ""), { cache: "no-store" });
    } catch {
      throw Object.assign(new Error("Failed to fetch"), { origen: "red" });
    }
    let d;
    try { d = await r.json(); } catch { d = { ok: false, error: `El programa respondió algo inesperado (código ${r.status}).` }; }
    if (!d.ok) {
      const origen = r.status === 502 ? "tango" : r.status === 503 ? "config" : r.status >= 500 ? "programa" : "dato";
      throw Object.assign(new Error(d.error || "Error al consultar Tango."), { origen });
    }
    return d;
  }

  const TITULOS_ERROR = {
    red: "Sin conexión con el servidor",
    tango: "Tango no respondió",
    config: "Falta configurar la Herramienta",
    programa: "Error en la Herramienta",
  };

  function textoError(e) {
    return e && (e.origen === "red" || e.message === "Failed to fetch")
      ? "No hay conexión con el programa del servidor. Revisá que estés en la red o el Wi-Fi de la oficina."
      : (e && e.message) || "Error al consultar Tango.";
  }

  // Que hacer con cada falla, en palabras simples (va abajo del mensaje)
  const esDeToken = e => e && /token/i.test(e.message || "");
  function queHacer(e) {
    if (!e) return "";
    if (esDeToken(e)) return ES_LOCAL ? "Hay que cargar un token nuevo en Configuración." : "Avisale a quien administra la Herramienta: hay que cargar un token nuevo en la PC de la oficina.";
    if (e.origen === "tango") return "Fijate que Tango esté abierto en la PC del servidor y volvé a intentar en un rato.";
    if (e.origen === "config") return ES_LOCAL ? "Se arregla en Configuración." : "Se configura desde la PC de la oficina, en Configuración.";
    if (e.origen === "programa") return "Probá de nuevo. Si se repite, avisá a quien administra la Herramienta (el error queda anotado en el registro).";
    return "";
  }

  // texto: string o Error (con un Error se agrega el titulo segun de quien es la falla y que hacer)
  function cajaError(texto, reintentar) {
    const d = el("div", "error");
    let err = null;
    if (texto instanceof Error) {
      err = texto;
      const titulo = esDeToken(err) ? "Tango rechazó el token" : TITULOS_ERROR[err.origen];
      if (titulo) d.append(el("strong", "error-titulo", titulo));
      texto = textoError(err);
    }
    d.append(el("p", "", texto));
    const hacer = queHacer(err);
    if (hacer) d.append(el("p", "error-que-hacer", hacer));
    if (err && ES_LOCAL && (esDeToken(err) || err.origen === "config")) {
      const a = el("a", "boton chico", "Ir a Configuración"); a.href = "/configuracion";
      d.append(a);
    }
    if (reintentar) {
      const b = el("button", "boton chico", "Volver a intentar");
      b.type = "button"; b.addEventListener("click", reintentar);
      d.append(b);
    }
    return d;
  }

  const esCelular = /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent);
  const instalada = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  function svg(nombre) {
    return `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONOS[nombre]}</svg>`;
  }

  // ---------------------------------------------------------------- marco
  // Panel del estado (se abre desde el punto de abajo de la columna o desde la conexion del celular)
  function panelEstado() {
    const p = el("div", "menu-estado");
    p.id = "menu-estado"; p.setAttribute("popover", "");
    const con = el("div", "conexion", "Conectando…"); con.id = "conexion";
    const ver = el("p", "version"); ver.id = "version";
    p.append(con, ver);
    p.append(el("h3", "", "Tema"), selectorTema(), el("h3", "", "Tamaño de letra"), selectorLetra(),
      el("h3", "", "Modo desarrollador"), selectorDesarrollador());
    const acc = el("div", "acciones-estado");
    const accion = (icono, texto, alTocar, href) => {
      const b = href ? el("a") : el("button");
      if (href) b.href = href; else { b.type = "button"; b.addEventListener("click", () => { p.hidePopover?.(); alTocar(); }); }
      b.innerHTML = svg(icono); b.append(el("span", "", texto));
      acc.append(b);
      return b;
    };
    const quien = accion("persona", "", () => pedirNombre(false));
    const pintarQuien = () => { quien.lastChild.textContent = leerNombre() ? `Tu nombre: ${leerNombre()} · Cambiar` : "Poner tu nombre (para el registro de cambios)"; };
    pintarQuien(); oyentes.push(pintarQuien);
    accion("historial", "Novedades de esta versión", () => mostrarNovedades(true));
    if (!instalada && !esCelular) accion("inicio", "Acceso directo para esta PC", ayudaAcceso);
    if (ES_LOCAL) accion("ajustes", "Configuración", null, "/configuracion");
    p.append(acc);
    return p;
  }

  function armarNav(activo) {
    const nav = $("app-nav");
    nav.setAttribute("aria-label", "Secciones");
    const marca = el("a", "marca");
    marca.href = "/";
    marca.setAttribute("aria-label", "Herramienta Sianco (inicio)");
    marca.title = "Herramienta Sianco";
    // Logo: cuadrado con degradé y la «s»; en el celular va «sianco» al lado
    marca.innerHTML = '<span class="logo-sianco"><span class="logo-cubo" aria-hidden="true"><img src="/logo-espiral.png" alt=""></span><span class="logo-texto">sianco</span></span>';
    // Buscar en todo (Ctrl K): arriba de la columna
    const atajo = el("button", "boton-riel");
    atajo.type = "button"; atajo.title = "Buscar en todo: artículos, clientes, pedidos, proveedores… (Ctrl K)"; atajo.setAttribute("aria-label", "Buscar (Ctrl K)");
    atajo.innerHTML = svg("buscar");
    atajo.append(el("span", "atajo-texto", "Buscar en todo"), el("kbd", "atajo-tecla", "Ctrl K"));
    atajo.addEventListener("click", () => paleta());
    const ul = el("ul", "nav-lista");
    const secActiva = seccionDe(activo);
    // PC: menu en arbol (como Tango). Las secciones con varias pantallas se despliegan al tocarlas
    // y muestran sus pantallas abajo; la seccion abierta queda desplegada. Cada equipo recuerda
    // cuales dejo abiertas. En el celular la seccion sigue siendo un link (barra de abajo).
    const esPC = () => window.matchMedia("(min-width: 960px)").matches;
    const abiertas = (() => { try { return new Set(JSON.parse(localStorage.getItem("ht_menu_abierto") || "[]")); } catch { return new Set(); } })();
    const guardarAbiertas = () => { try { localStorage.setItem("ht_menu_abierto", JSON.stringify([...abiertas])); } catch {} };
    for (const s of SECCIONES) {
      const li = el("li", "nav-item" + (s.movil ? "" : " solo-pc"));
      const a = el("a");
      a.href = hrefSeccion(s);
      a.title = s.titulo;
      if (s.id === secActiva) a.setAttribute("aria-current", "page");
      a.innerHTML = svg(s.icono);
      a.append(el("span", "largo", s.titulo), el("span", "corto", s.corto));
      li.append(a);
      const pags = paginasDe(s.id);
      if (pags.length > 1) {
        li.classList.add("con-sub");
        const sub = el("ul", "nav-sub"); sub.id = "nav-sub-" + s.id;
        for (const m of pags) {
          const x = el("a"); x.href = m.href; x.textContent = m.titulo;
          if (m.id === activo) x.setAttribute("aria-current", "page");
          const lx = el("li"); lx.append(x); sub.append(lx);
        }
        if (s.id !== "historial") {
          const h = el("a", "nav-sub-historial"); h.href = "/historial?seccion=" + s.id; h.textContent = "Historial";
          h.title = "Lo último que se hizo en " + s.titulo;
          const lh = el("li"); lh.append(h); sub.append(lh);
        }
        li.append(sub);
        const flecha = el("span", "nav-flecha"); flecha.setAttribute("aria-hidden", "true"); a.append(flecha);
        const abierta = s.id === secActiva || abiertas.has(s.id);
        li.classList.toggle("abierto", abierta);
        a.setAttribute("aria-controls", sub.id);
        a.setAttribute("aria-expanded", String(abierta));
        a.addEventListener("click", e => {
          if (!esPC()) return;                    // celular: va a la seccion
          e.preventDefault();
          const ab = !li.classList.contains("abierto");
          li.classList.toggle("abierto", ab); a.setAttribute("aria-expanded", String(ab));
          if (ab) abiertas.add(s.id); else abiertas.delete(s.id);
          guardarAbiertas();
        });
      }
      ul.append(li);
    }
    // Celular: las secciones que no entran en la barra van en "Más"
    const liMas = el("li", "nav-item solo-movil");
    const mas = el("a");
    mas.href = "#"; mas.setAttribute("role", "button");
    if (SECCIONES.some(s => s.id === secActiva && !s.movil)) mas.setAttribute("aria-current", "page");
    mas.innerHTML = svg("mas");
    mas.append(el("span", "corto", "Más"));
    mas.addEventListener("click", e => { e.preventDefault(); menuMas(activo); });
    liMas.append(mas); ul.append(liMas);
    // Abajo de la columna: Configuracion (solo en la PC del programa) y el punto de conexion,
    // que abre un panel con el estado, la version, el tema, el tamaño de letra y el nombre.
    const abajo = el("div", "nav-abajo");
    if (ES_LOCAL) {
      const conf = el("a", "boton-riel");
      conf.href = "/configuracion"; conf.title = "Configuración"; conf.setAttribute("aria-label", "Configuración");
      if (activo === "configuracion") conf.setAttribute("aria-current", "page");
      conf.innerHTML = svg("ajustes");
      abajo.append(conf);
    }
    const panel = panelEstado();
    const est = el("button", "boton-riel boton-estado");
    est.type = "button"; est.setAttribute("aria-label", "Estado y preferencias");
    est.setAttribute("popovertarget", panel.id);
    const punto = el("span", "conexion"); punto.id = "conexion-riel";
    est.append(punto);
    abajo.append(est);
    nav.replaceChildren(marca, atajo, ul, abajo);
    document.body.append(panel);
    // Si la lista no entra en la pantalla, el degradé de abajo avisa que se puede bajar
    const marcarMas = () => ul.classList.toggle("hay-mas", ul.scrollHeight - ul.scrollTop - ul.clientHeight > 4);
    // El modulo abierto siempre a la vista (por ejemplo, En camino en una notebook), por encima del degradé.
    // Se repite si cambia el tamaño (el pie del menu crece cuando llega la version), salvo que la persona ya haya scrolleado.
    let movidoAMano = false;
    const asegurarActivo = () => {
      const act = ul.querySelector('[aria-current="page"]');
      if (!movidoAMano && act && ul.scrollHeight > ul.clientHeight) {
        const abajo = act.getBoundingClientRect().bottom - ul.getBoundingClientRect().top + ul.scrollTop;
        const margen = 44;
        if (abajo + margen > ul.scrollTop + ul.clientHeight) { ajustando = true; ul.scrollTop = abajo + margen - ul.clientHeight; }
      }
      marcarMas();
    };
    let ajustando = false;
    ul.addEventListener("scroll", () => { if (!ajustando) movidoAMano = true; ajustando = false; marcarMas(); }, { passive: true });
    if ("ResizeObserver" in window) new ResizeObserver(asegurarActivo).observe(ul);
    window.addEventListener("resize", asegurarActivo);
    requestAnimationFrame(asegurarActivo);

    // Celular: marca y conexion arriba, en una barra que se va con el scroll (tocar la conexion abre el panel)
    const barra = el("div", "barra-movil");
    const marca2 = marca.cloneNode(true);
    const con2 = el("button", "conexion", "");
    con2.id = "conexion-movil"; con2.type = "button"; con2.setAttribute("popovertarget", panel.id);
    con2.style.cssText = "background:none;border:0;font:inherit;font-size:.8rem;cursor:pointer;padding:6px 0";
    barra.append(marca2, con2);
    const principal = document.querySelector(".app-principal");
    principal.prepend(barra);
    const aviso = el("div", "info app-aviso");
    aviso.id = "app-aviso"; aviso.hidden = true; aviso.setAttribute("role", "status");
    principal.querySelector(".pagina").prepend(aviso);
    const franja = el("div", "franja-conexion");
    franja.id = "app-sin-conexion"; franja.hidden = true; franja.setAttribute("role", "alert");
    principal.prepend(franja);
  }


  // ---------------------------------------------------------------- autocompletar (todos los buscadores)
  // Mientras se escribe aparece una lista con lo que coincide: primero lo que EMPIEZA con lo escrito
  // (el codigo o el nombre), despues lo que tiene una palabra que empieza asi, y al final lo que
  // lo contiene en cualquier lado. Con "a" salen los que empiezan con A; cada letra afina la lista.
  //   fuente(): [{ t: texto, c?: codigo, s?: dato a la derecha, g?: grupo, v?: valor a poner,
  //               claves?: mas texto para buscar, abrir?: funcion al elegir }]
  //   opciones: { alElegir(item, input), max, minimo }  (por defecto pone el valor y filtra)
  // Flechas para moverse, Enter elige (si se marco una con las flechas o el mouse), Esc cierra.
  // Ojo: norm saca tildes; para resaltar se arma el texto normalizado letra por letra.
  function normConMapa(texto) {
    let out = "", mapa = [];
    for (let i = 0; i < texto.length; i++) {
      const n = texto[i].normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
      for (const ch of n) { out += ch; mapa.push(i); }
    }
    return { out, mapa };
  }
  function resaltar(texto, q) {
    const frag = document.createDocumentFragment();
    texto = String(texto || "");
    if (!q) { frag.append(texto); return frag; }
    const { out, mapa } = normConMapa(texto);
    // preferir donde empieza una palabra
    let i = -1;
    for (let k = out.indexOf(q); k >= 0; k = out.indexOf(q, k + 1)) { if (k === 0 || /[^a-z0-9ñ]/.test(out[k - 1])) { i = k; break; } }
    if (i < 0) i = out.indexOf(q);
    if (i < 0) { frag.append(texto); return frag; }
    const a = mapa[i], b = (mapa[i + q.length - 1] ?? texto.length - 1) + 1;
    frag.append(texto.slice(0, a), el("mark", "", texto.slice(a, b)), texto.slice(b));
    return frag;
  }
  const empiezaPalabra = (txt, t) => txt.startsWith(t) || txt.includes(" " + t) || new RegExp("[^a-z0-9ñ]" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).test(txt);
  function puntaje(it, q, ts) {
    if (!it._n) {
      it._c = norm(it.c || ""); it._t = norm(it.t || "");
      it._n = [it._c, it._t, norm(it.s || ""), norm(it.claves || "")].join(" ");
    }
    const qc = sinCeros(q);
    if ((it._c && (it._c.startsWith(q) || (qc && sinCeros(it._c).startsWith(qc)))) || it._t.startsWith(q)) return 0;
    if (ts.every(t => empiezaPalabra(it._n, t))) return 1;
    if (ts.every(t => it._n.includes(t))) return 2;
    return -1;
  }
  let idAuto = 0;
  function autocompletar(input, fuente, opciones = {}) {
    const max = opciones.max || 8, minimo = opciones.minimo || 1;
    const caja = input.closest(".buscador") || input.parentElement;
    if (getComputedStyle(caja).position === "static") caja.style.position = "relative";
    const lista = el("div", "autocompletar"); lista.hidden = true;
    const ul = el("ul", "auto-lista"); ul.id = "auto-" + (++idAuto); ul.setAttribute("role", "listbox");
    const cab = el("div", "auto-cab");
    lista.append(cab, ul);
    caja.append(lista);
    input.setAttribute("role", "combobox"); input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", ul.id); input.setAttribute("aria-expanded", "false");
    let items = [], activa = -1, recienElegido = false;
    const cerrar = () => { lista.hidden = true; activa = -1; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); };
    const marcar = i => {
      const bs = ul.querySelectorAll(".auto-op");
      activa = bs.length ? (i + bs.length) % bs.length : -1;
      bs.forEach((b, j) => { b.classList.toggle("activa", j === activa); b.setAttribute("aria-selected", String(j === activa)); });
      if (activa >= 0) { bs[activa].scrollIntoView({ block: "nearest" }); input.setAttribute("aria-activedescendant", bs[activa].id); }
    };
    const elegir = it => {
      cerrar(); recienElegido = true;
      if (opciones.alElegir) opciones.alElegir(it, input);
      else if (it.abrir) it.abrir(it, input);
      else {
        input.value = it.v != null ? it.v : it.t;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
      setTimeout(() => { recienElegido = false; }, 0);
    };
    function dibujar() {
      if (recienElegido) return;
      const q = norm(input.value), ts = tokens(input.value);
      if (q.length < minimo || document.activeElement !== input) { cerrar(); return; }
      let todos;
      try { todos = fuente() || []; } catch { todos = []; }
      const vistos = new Set(), cand = [];
      for (const it of todos) {
        if (!it || !it.t) continue;
        const clave = (it.g || "") + "|" + (it.c || "") + "|" + it.t;
        if (vistos.has(clave)) continue;
        const p = puntaje(it, q, ts);
        if (p >= 0) { vistos.add(clave); cand.push([p, it]); }
      }
      // mejor coincidencia primero; a igual coincidencia, por orden alfabetico (y por codigo)
      cand.sort((a, b) => a[0] - b[0] || a[1]._t.localeCompare(b[1]._t, "es", { numeric: true })
                       || (a[1]._c || "").localeCompare(b[1]._c || "", "es", { numeric: true }));
      // nada que sugerir, o solo lo mismo que ya esta escrito
      if (!cand.length || (cand.length === 1 && norm(cand[0][1].v != null ? cand[0][1].v : cand[0][1].t) === q)) { cerrar(); return; }
      // Por grupo (Clientes, Pedidos...), en el orden de su mejor coincidencia
      const grupos = new Map();
      for (const [, it] of cand) { const g = it.g || ""; if (!grupos.has(g)) grupos.set(g, []); grupos.get(g).push(it); }
      const porGrupo = grupos.size > 1 ? Math.max(3, Math.floor(max / grupos.size) + 1) : max;
      items = [];
      ul.replaceChildren();
      for (const [g, its] of grupos) {
        if (items.length >= max + 2) break;
        if (g) ul.append(el("li", "auto-grupo", g));
        for (const it of its.slice(0, porGrupo)) {
          const n = items.length;
          const li = el("li"); const b = el("button", "auto-op"); b.type = "button"; b.tabIndex = -1;
          b.id = ul.id + "-" + n; b.setAttribute("role", "option");
          const izq = el("span", "auto-txt");
          const span = (clase, frag) => { const x = el("span", clase); x.append(frag); return x; };
          if (it.c) izq.append(span("auto-c", resaltar(it.c, norm(it.c).startsWith(q) ? q : "")));
          izq.append(span("auto-t", resaltar(it.t, ts[0] || q)));
          b.append(izq);
          if (it.s) b.append(el("span", "auto-s", it.s));
          b.title = [it.c, it.t, it.s].filter(Boolean).join(" · ");
          b.addEventListener("pointerdown", e => e.preventDefault());     // que no se pierda el foco
          b.addEventListener("pointermove", () => { if (activa !== n) marcar(n); });
          b.addEventListener("click", () => elegir(it));
          li.append(b); ul.append(li); items.push(it);
        }
      }
      cab.textContent = cand.length > items.length ? `${fmt.format(cand.length)} coincidencias · se muestran las primeras` : "";
      cab.hidden = !cab.textContent;
      lista.hidden = false; input.setAttribute("aria-expanded", "true");
      activa = -1;
    }
    input.addEventListener("input", dibujar);
    input.addEventListener("focus", dibujar);
    input.addEventListener("blur", () => setTimeout(cerrar, 0));
    input.addEventListener("keydown", e => {
      if (lista.hidden) { if (e.key === "ArrowDown" && input.value) { dibujar(); if (!lista.hidden) { marcar(0); e.preventDefault(); } } return; }
      if (e.key === "ArrowDown") { e.preventDefault(); marcar(activa + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); marcar(activa - 1); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cerrar(); }
      else if (e.key === "Enter" && activa >= 0) { e.preventDefault(); e.stopImmediatePropagation(); elegir(items[activa]); }
      else if (e.key === "Tab") cerrar();
    }, true);   // antes que los atajos propios de cada pantalla (Enter abre, Esc borra)
    return { cerrar, actualizar: dibujar };
  }

  // ---------------------------------------------------------------- busqueda global (Ctrl+K)
  // Pantallas, articulos y clientes desde cualquier lado. Los datos se piden la primera vez que se abre.
  let datosPaleta = null;
  const sinTildes = t => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  function cargarPaleta() {
    if (datosPaleta) return datosPaleta;
    const pedir = r => fetch(r).then(x => x.json()).then(j => j.datos || []).catch(() => []);
    // articulos, clientes, pedidos, cotizaciones, remitos e importaciones (carpetas y proveedores)
    datosPaleta = Promise.all(["/api/articulos", "/api/clientes", "/api/pedidos", "/api/cotizaciones", "/api/remitos", "/api/importaciones"].map(pedir));
    return datosPaleta;
  }
  function paleta() {
    if (document.querySelector("dialog.paleta")) return;
    const d = el("dialog", "paleta");
    const caja = el("div", "paleta-buscar");
    caja.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/></svg>';
    const input = el("input");
    input.type = "search"; input.placeholder = "Buscar en todo: artículo, cliente, pedido, cotización, remito, proveedor…"; input.setAttribute("aria-label", "Buscar");
    // Escanear la etiqueta de un articulo (foto): abre Buscar articulo con lo leido
    const esc = el("button", "paleta-escanear"); esc.type = "button";
    esc.title = "Escanear un código (sacar o elegir una foto)"; esc.setAttribute("aria-label", "Escanear un código");
    esc.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16M7.5 9v6M10.5 9v6M13 9v6M16.5 9v6"/></svg>';
    esc.addEventListener("click", () => { cerrar(); escanearYBuscar(); });
    caja.append(input, esc, el("kbd", "", "Esc"));
    const lista = el("ul", "paleta-lista");
    lista.setAttribute("role", "listbox");
    d.append(caja, lista);
    document.body.append(d);
    const cerrar = () => { if (d.open) d.close(); d.remove(); };
    d.addEventListener("close", () => d.remove());
    d.addEventListener("click", e => { if (e.target === d) cerrar(); });
    let opciones = [], elegida = 0, articulos = [], clientes = [], otros = [];
    const ir = o => { cerrar(); location.href = o.href; };
    function marcar(i) {
      elegida = Math.max(0, Math.min(i, opciones.length - 1));
      lista.querySelectorAll(".paleta-op").forEach((li, n) => li.setAttribute("aria-selected", n === elegida ? "true" : "false"));
      lista.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
    }
    function pintar() {
      const q = sinTildes(input.value.trim());
      const pal = q.split(/\s+/).filter(Boolean);
      const coincide = t => pal.every(p => t.includes(p));
      const grupos = [];
      const mods = MODULOS.filter(m => visible(m) && (!q || coincide(sinTildes(m.titulo + " " + (m.grupo || "")))))
        .map(m => ({ titulo: m.titulo, sub: m.grupo || "", href: m.href, icono: m.icono }));
      if (mods.length) grupos.push(["Pantallas", mods]);
      if (q.length >= 1) {
        // Mismo criterio que el autocompletar: primero lo que empieza con lo escrito
        const qn = norm(input.value), ts = tokens(input.value);
        const mejores = (lista, n) => lista.map(it => [puntaje(it, qn, ts), it]).filter(x => x[0] >= 0)
          .sort((a, b) => a[0] - b[0] || a[1]._t.localeCompare(b[1]._t, "es", { numeric: true })).slice(0, n).map(x => x[1]);
        const pon = (nombre, lista, n) => { const m = mejores(lista, n); if (m.length) grupos.push([nombre, m.map(it => ({ titulo: it.t, sub: [it.c, it.s].filter(Boolean).join(" · "), href: it.href, icono: it.icono }))]); };
        pon("Artículos", articulos, 6);
        pon("Clientes", clientes, 5);
        for (const [g, n] of [["Pedidos", 4], ["Cotizaciones", 4], ["Remitos", 4], ["Proveedores", 3], ["Carpetas de importación", 3]]) pon(g, otros.filter(x => x.g === g), n);
        grupos.push(["Buscar en todo", [{ titulo: `Buscar «${input.value.trim()}» en artículos`, sub: "", href: "/buscar?q=" + encodeURIComponent(input.value.trim()), icono: "buscar" }]]);
      }
      opciones = [];
      lista.replaceChildren();
      for (const [nombre, ops] of grupos) {
        lista.append(el("li", "paleta-grupo", nombre));
        for (const o of ops) {
          const li = el("li", "paleta-op");
          li.setAttribute("role", "option");
          li.innerHTML = svg(o.icono);
          li.append(el("span", "", o.titulo), el("span", "sub", o.sub));
          const n = opciones.length;
          li.addEventListener("mousemove", () => { if (elegida !== n) marcar(n); });
          li.addEventListener("click", () => ir(o));
          opciones.push(o); lista.append(li);
        }
      }
      if (!opciones.length) lista.append(el("li", "paleta-vacio", "No hay nada con eso."));
      marcar(0);
    }
    input.addEventListener("input", pintar);
    input.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { e.preventDefault(); marcar(elegida + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); marcar(elegida - 1); }
      else if (e.key === "Enter" && opciones[elegida]) { e.preventDefault(); ir(opciones[elegida]); }
    });
    d.showModal();
    input.focus();
    pintar();
    cargarPaleta().then(([a, c, ped, cot, rem, imp]) => {
      const corto = n => String(n || "").trim().slice(-8).replace(/^0+/, "") || "0";
      articulos = a.map(x => ({ t: x.descripcion || x.codigo, c: x.codigo, claves: [x.sinonimo, x.codigo_barras].filter(Boolean).join(" "), href: "/buscar?art=" + encodeURIComponent(x.codigo), icono: "stock" }));
      clientes = c.map(x => ({ t: x.razon_social || x.codigo, c: x.codigo, claves: x.cuit || "", href: "/clientes?ver=" + encodeURIComponent(x.codigo), icono: "persona" }));
      const carpetas = (imp && imp.carpetas) || [];
      otros = [
        ...ped.map(x => ({ g: "Pedidos", t: "Pedido " + corto(x.numero), c: "", s: x.cliente, claves: [corto(x.numero), x.cliente, x.orden_compra_cliente].join(" "), href: "/pedidos?ver=" + x.id, icono: "pedidos" })),
        ...cot.map(x => ({ g: "Cotizaciones", t: "Cotización " + x.numero_corto, s: x.cliente, claves: [x.numero_corto, x.cliente].join(" "), href: "/cotizaciones?ver=" + x.id, icono: "cotizaciones" })),
        ...rem.map(x => ({ g: "Remitos", t: "Remito " + x.numero_corto, s: x.cliente, claves: [x.numero_corto, x.cliente, x.orden_compra].join(" "), href: "/remitos?q=" + encodeURIComponent(x.numero), icono: "remitos" })),
        ...[...new Set(carpetas.map(x => x.proveedor).filter(Boolean))].map(pr => ({ g: "Proveedores", t: pr, href: "/importaciones?q=" + encodeURIComponent(pr), icono: "barco" })),
        ...carpetas.map(x => ({ g: "Carpetas de importación", t: "Carpeta " + x.corto, s: x.proveedor, claves: [x.corto, x.proveedor, x.referencia].join(" "), href: "/importaciones?ver=" + encodeURIComponent(x.id), icono: "barco" })),
      ];
      if (d.isConnected) pintar();
    });
  }
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); paleta(); }
  });

  function menuMas(activo) {
    const d = el("dialog", "hoja-mas");
    const cerrar = () => { if (d.open) d.close(); d.remove(); };
    d.addEventListener("cancel", () => setTimeout(() => d.remove(), 0));
    d.addEventListener("click", e => { if (e.target === d) cerrar(); });   // tocar afuera cierra
    const ul = el("ul", "hoja-lista");
    for (const s of SECCIONES.filter(s => !s.movil)) {
      const a = el("a"); a.href = hrefSeccion(s);
      if (s.id === seccionDe(activo)) a.setAttribute("aria-current", "page");
      a.innerHTML = svg(s.icono); a.append(el("span", "", s.titulo));
      const li = el("li"); li.append(a); ul.append(li);
    }
    if (ES_LOCAL) {
      const a = el("a"); a.href = "/configuracion";
      if (activo === "configuracion") a.setAttribute("aria-current", "page");
      a.innerHTML = svg("ajustes"); a.append(el("span", "", "Configuración"));
      const li = el("li"); li.append(a); ul.append(li);
    }
    const c = el("button", "boton", "Cerrar"); c.type = "button"; c.addEventListener("click", cerrar);
    const t = el("div", "hoja-tema"); t.append(el("span", "hoja-grupo", "Tema"), selectorTema());
    const l = el("div", "hoja-tema"); l.append(el("span", "hoja-grupo", "Letra"), selectorLetra());
    const dv = el("div", "hoja-tema"); dv.append(el("span", "hoja-grupo", "Desarrollador"), selectorDesarrollador());
    d.append(ul, t, l, dv, c);
    document.body.append(d);
    d.showModal();
  }

  // Renglones grises mientras cargan los datos (con la forma de una lista)
  function esqueleto(filas = 6, clase = "") {
    const d = el("div", "esqueleto " + clase);
    d.setAttribute("aria-hidden", "true");
    for (let i = 0; i < filas; i++) {
      const f = el("div", "esq-fila");
      f.append(el("span", "esq esq-corta"), el("span", "esq esq-larga"), el("span", "esq esq-num"));
      d.append(f);
    }
    return d;
  }

  // Mensaje breve abajo de la pantalla. accion: { texto, alTocar } agrega un boton (por ejemplo "Deshacer")
  function avisar(texto, accion, segundos) {
    let t = $("ht-aviso-breve");
    if (!t) { t = el("div", "aviso-breve"); t.id = "ht-aviso-breve"; t.setAttribute("role", "status"); document.body.append(t); }
    t.replaceChildren(el("span", "", texto));
    if (accion) {
      const b = el("button", "", accion.texto); b.type = "button";
      b.addEventListener("click", () => { t.classList.remove("visible"); accion.alTocar(); });
      t.append(b);
    }
    t.classList.toggle("con-accion", !!accion);
    t.classList.add("visible");
    clearTimeout(avisar.t);
    avisar.t = setTimeout(() => t.classList.remove("visible"), (segundos || (accion ? 10 : 2.6)) * 1000);
  }

  // Texto de la cabecera: "Datos de Tango de las 16:40 h" (con "actualizando…" si es lo guardado)
  function textoDatos(d) {
    if (!d) return "Sin datos";
    const t = "Datos de las " + hora(new Date(d.actualizado)) + " h";
    const dia = new Date(d.actualizado).toDateString() !== new Date().toDateString() ? " del " + new Date(d.actualizado).toLocaleDateString("es-AR") : "";
    return d.guardado ? t.replace(" h", " h" + dia) + " · actualizando…" : t;
  }

  // ---------------------------------------------------------------- exportar a Excel
  // columnas: [["Titulo", "texto" | "numero"], ...]; filas: arrays con los valores en ese orden.
  // El servidor arma el .xlsx (la Herramienta no usa librerias).
  async function exportar(nombre, columnas, filas) {
    avisar("Armando el Excel…");
    try {
      const r = await fetch("/api/exportar", { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nombre, columnas: columnas.map(c => ({ titulo: c[0], tipo: c[1] || "texto" })), filas }) });
      if (!r.ok) { let m = "No se pudo armar el Excel."; try { m = (await r.json()).error || m; } catch {} throw new Error(m); }
      const blob = await r.blob();
      const a = el("a"); a.href = URL.createObjectURL(blob);
      a.download = nombre.replace(/[\\/:*?"<>|]+/g, " ").trim() + ".xlsx";
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      avisar("Excel descargado");
    } catch (e) { avisar(e.message || "No se pudo armar el Excel."); }
  }
  // Nombre del cliente que lleva a su ficha
  function linkCliente(codigo, nombre) {
    const d = el("div", "cli");
    if (!codigo) { d.textContent = nombre || ""; return d; }
    const a = el("a", "", nombre || codigo); a.href = "/clientes?ver=" + encodeURIComponent(codigo.trim());
    a.style.color = "inherit";
    d.append(a);
    return d;
  }

  function botonExportar(alTocar, texto) {
    const b = el("button", "boton chico", texto || "Exportar a Excel"); b.type = "button";
    b.addEventListener("click", alTocar);
    return b;
  }

  // Copia el link a algo puntual (un articulo, un pedido) para mandarlo por WhatsApp o mail
  async function copiarLink(ruta) {
    const url = location.origin + ruta;
    try {
      if (navigator.share && esCelular) { await navigator.share({ url }); return; }
    } catch (e) { if (e && e.name === "AbortError") return; }
    try {
      await navigator.clipboard.writeText(url);
      avisar("Link copiado");
    } catch {
      // Sin HTTPS algunos navegadores no dejan usar el portapapeles: se muestra para copiar a mano
      prompt("Copiá el link:", url);
    }
  }

  // Como crear el acceso directo con el icono de la Herramienta: lo hace el
  // navegador (toma el icono del manifest y abre en una ventana propia, sin pestañas)
  function ayudaAcceso() {
    let d = $("ayuda-acceso");
    if (!d) {
      d = el("dialog", "ayuda");
      d.id = "ayuda-acceso";
      d.innerHTML = `
        <h2>Acceso directo en esta PC</h2>
        <p>Queda en el escritorio con el ícono de la Herramienta y se abre como una aplicación, sin pestañas.</p>
        <h3>En Chrome</h3>
        <ol>
          <li>Tocá el menú <b>⋮</b> (arriba a la derecha).</li>
          <li>Elegí <b>Transmitir, guardar y compartir</b> y después <b>Crear acceso directo…</b><br>
              <small>En versiones viejas está en <b>Más herramientas</b>.</small></li>
          <li>Tildá <b>Abrir como ventana</b> y tocá <b>Crear</b>.</li>
        </ol>
        <h3>En Edge</h3>
        <ol>
          <li>Tocá el menú <b>⋯</b> y elegí <b>Aplicaciones</b>.</li>
          <li>Elegí <b>Instalar este sitio como aplicación</b> y tocá <b>Instalar</b>.</li>
        </ol>
        <form method="dialog"><button class="boton">Listo</button></form>`;
      document.body.append(d);
    }
    d.showModal();
  }

  const ESTADOS = {
    ok: ["ok", "Conectado a Tango"],
    sin_conexion: ["mal", "Sin conexión con Tango"],
    token_invalido: ["mal", "Tango rechazó el token"],
    sin_configurar: ["mal", "Falta configurar el servidor"],
  };

  // ---------------------------------------------------------------- aviso de conexion
  // Cuando no se llega a la PC de la oficina (o Tango no responde) aparece una franja arriba,
  // en palabras simples. Las pantallas siguen mostrando lo ultimo guardado en el equipo.
  // Mientras hay problema se revisa mas seguido; al volver se avisa y se puede actualizar.
  // Una pantalla puede pedir que hacer al volver con HT.alReconectar(f) (si no, recarga).
  const FRANJA = {
    equipo: ["Este equipo no tiene conexión", "Revisá el Wi-Fi. Mientras tanto se ven los últimos datos guardados."],
    red: ["Sin conexión con la PC de la oficina", "Puede estar apagada, o este equipo fuera de la red de la oficina. Mientras tanto se ven los últimos datos guardados."],
    tango: ["Tango no responde", "La Herramienta anda, pero Tango no contesta. Mientras tanto se ven los últimos datos guardados."],
    token: ["Tango rechazó el token", ES_LOCAL ? "Hay que pegar uno nuevo en Configuración." : "Avisale a quien administra la Herramienta: hay que cargar un token nuevo en la PC de la oficina."],
    config: ["La Herramienta no está configurada", "Se configura desde la PC de la oficina, en Configuración."],
  };
  const conReintento = ["equipo", "red", "tango"];
  const alVolver = [];
  let problema = null, fallasSeguidas = 0, revisando = false, proxima = null, versionInicial = null;

  function pintarFranja(tipo) {
    const f = $("app-sin-conexion");
    if (!f) return;
    // Configuracion muestra su propio estado de Tango
    if (location.pathname.startsWith("/configuracion") && tipo && !conReintento.slice(0, 2).includes(tipo)) tipo = null;
    const antes = problema;
    problema = tipo;
    if (tipo !== antes) {
      f.hidden = !tipo;
      f.replaceChildren();
      if (tipo) {
        const [titulo, texto] = FRANJA[tipo];
        const t = el("div", "franja-texto");
        t.append(el("strong", "", titulo), el("span", "", texto));
        f.append(el("span", "franja-punto"), t);
        if (conReintento.includes(tipo)) {
          const b = el("button", "boton chico", "Reintentar"); b.type = "button";
          b.addEventListener("click", () => { b.disabled = true; b.textContent = "Probando…"; revisarEstado(); });
          f.append(b);
        } else if (tipo === "token" && ES_LOCAL) {
          const a = el("a", "boton chico", "Ir a Configuración"); a.href = "/configuracion";
          f.append(a);
        }
      }
    } else if (tipo) {
      const b = f.querySelector("button");
      if (b) { b.disabled = false; b.textContent = "Reintentar"; }
    }
    if (antes && conReintento.includes(antes) && !tipo) {
      window.dispatchEvent(new CustomEvent("ht:reconectado"));
      avisar("Volvió la conexión", { texto: "Actualizar datos", alTocar: () => alVolver.length ? alVolver.forEach(g => g()) : location.reload() }, 8);
    }
  }

  async function revisarEstado() {
    if (revisando) return;
    revisando = true;
    clearTimeout(proxima);
    const aviso = $("app-aviso");
    const pintar = (clase, texto) => {
      for (const id of ["conexion", "conexion-movil", "conexion-riel"]) {
        const c = $(id);
        if (!c) continue;
        c.className = "conexion " + clase;
        c.textContent = id === "conexion" ? texto : id === "conexion-movil" && clase !== "ok" ? texto : "";
        c.title = texto;
        if (id === "conexion-riel") c.parentElement.title = texto + " · tocá para ver más";
      }
    };
    try {
      const r = await fetch("/api/estado", { cache: "no-store" });
      const e = await r.json();
      fallasSeguidas = 0;
      if (versionInicial && e.version !== versionInicial) { location.reload(); return; }
      if (!versionInicial) revisarNovedades(e.version);
      versionInicial = versionInicial || e.version;
      $("version").textContent = "Versión " + e.version;
      // Sin conexion configurada no hay nada que mostrar: se va a cargar el servidor y el token
      if (!e.configurado && ES_LOCAL && !location.pathname.startsWith("/configuracion")) {
        location.replace("/configuracion"); return;
      }
      const [clase, texto] = ESTADOS[!e.configurado ? "sin_configurar" : e.tango] || ["", "Conectando…"];
      pintar(clase, texto);
      pintarFranja(!e.configurado ? "config" : e.tango === "sin_conexion" ? "tango" : e.tango === "token_invalido" ? "token" : null);
      const a = e.actualizacion || {};
      const instalando = a.estado === "instalando" || a.estado === "reiniciando";
      aviso.hidden = !instalando;
      if (instalando) aviso.textContent = `Instalando la versión ${a.version_disponible}. La página vuelve sola en unos segundos.`;
    } catch {
      fallasSeguidas++;
      pintar("mal", "Sin conexión con el servidor");
      if (!aviso.hidden) aviso.textContent = "Reiniciando el programa con la versión nueva…";
      // Una falla suelta (un reinicio, un corte de un segundo) no muestra la franja: se reintenta enseguida
      else if (!navigator.onLine) pintarFranja("equipo");
      else if (fallasSeguidas >= 2) pintarFranja("red");
    } finally {
      revisando = false;
      clearTimeout(proxima);
      proxima = setTimeout(revisarEstado, fallasSeguidas === 1 ? 3000 : problema && conReintento.includes(problema) ? 5000 : 15000);
    }
  }
  window.addEventListener("online", revisarEstado);
  window.addEventListener("offline", () => { pintarFranja("equipo"); revisarEstado(); });
  // El celular al volver a la pantalla (o la PC al volver de suspender): revisar ya, sin esperar
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") revisarEstado(); });

  // ---------------------------------------------------------------- quien modifica
  // Sin claves: cualquiera de la red puede modificar. Cada equipo recuerda un nombre
  // (se pregunta la primera vez) que va al registro de cambios junto con la IP.
  const leerNombre = () => { try { return localStorage.getItem("ht_nombre") || ""; } catch { return ""; } };
  const guardarNombre = n => { try { localStorage.setItem("ht_nombre", n); } catch {} };
  let nombrePreguntado = false;

  async function escribir(ruta, datos) {
    if (!leerNombre() && !nombrePreguntado) await pedirNombre(true);
    let r;
    try {
      r = await fetch(ruta, { method: "POST", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nombre": encodeURIComponent(leerNombre()) },
        body: JSON.stringify(datos || {}) });
    } catch {
      throw Object.assign(new Error("No hay conexión con la PC de la oficina: no se guardó. Probá de nuevo en un rato."), { origen: "red" });
    }
    let d;
    try { d = await r.json(); } catch { d = { ok: false, error: "Respuesta inválida del servidor." }; }
    if (!d.ok) throw new Error(d.error || d.mensaje || "No se pudo guardar.");
    return d;
  }

  // Ventana (dialog) armada en el momento; se borra al cerrarse
  function ventana(titulo, armar) {
    const d = el("dialog", "ayuda");
    d.append(el("h2", "", titulo));
    const cerrar = () => { if (d.open) d.close(); d.remove(); };
    d.addEventListener("cancel", () => setTimeout(() => d.remove(), 0));
    document.body.append(d);
    armar(d, cerrar);
    d.showModal();
    return d;
  }

  function campo(d, etiqueta, atributos) {
    const id = "c" + Math.random().toString(36).slice(2, 8);
    const l = el("label", "etiqueta", etiqueta); l.htmlFor = id;
    const i = el("input", "campo"); i.id = id;
    Object.assign(i, atributos || {});
    d.append(l, i);
    return i;
  }

  function botones(d, textoOk, cerrar, peligro) {
    const err = el("p", "mensaje-error"); err.hidden = true;
    const acc = el("div", "acciones");
    if (cerrar) { const c = el("button", "boton", "Cancelar"); c.type = "button"; c.addEventListener("click", cerrar); acc.append(c); }
    const ok = el("button", "boton " + (peligro ? "peligro confirmar" : "primario"), textoOk); ok.type = "submit";
    acc.append(ok);
    d.append(err, acc);
    return { ok, error: t => { err.textContent = t; err.hidden = !t; } };
  }

  // Devuelve una promesa que se resuelve al cerrar (con o sin nombre)
  function pedirNombre(primeraVez) {
    nombrePreguntado = true;
    return new Promise(resolver => {
      ventana(primeraVez ? "¿Quién está haciendo el cambio?" : "Tu nombre", (d, cerrar) => {
        d.append(el("p", "", "Queda en el registro de cambios. Este equipo lo recuerda; no se vuelve a preguntar."));
        const f = el("form");
        const n = campo(f, "Nombre", { autocomplete: "name", value: leerNombre(), maxLength: 40 });
        const acc = el("div", "acciones");
        const saltar = el("button", "boton", "Seguir sin nombre"); saltar.type = "button";
        const ok = el("button", "boton primario", "Listo"); ok.type = "submit";
        acc.append(saltar, ok); f.append(acc);
        const fin = () => { cerrar(); avisarNombre(); resolver(); };
        saltar.addEventListener("click", fin);
        d.addEventListener("cancel", fin);
        f.addEventListener("submit", e => { e.preventDefault(); guardarNombre(n.value.trim()); fin(); });
        d.append(f);
        setTimeout(() => n.focus(), 50);
      });
    });
  }

  const oyentes = [];
  function avisarNombre() { for (const f of oyentes) { try { f(leerNombre()); } catch (e) { console.error(e); } } }

  // Pestañas de la seccion (Ventas: Cotizaciones · Pedidos · Remitos…), arriba de la pagina
  function armarPestanas(activo) {
    const sec = seccionDe(activo);
    const pags = sec ? paginasDe(sec) : [];
    try { if (sec) localStorage.setItem("ht_seccion_" + sec, activo); } catch {}
    if (pags.length < 2) return;
    const pagina = document.querySelector(".pagina");
    if (!pagina) return;
    const nav = el("nav", "pestanas-seccion");
    nav.setAttribute("aria-label", SECCIONES.find(s => s.id === sec).titulo);
    for (const m of pags) {
      const a = el("a", "pestana-seccion");
      a.href = m.href;
      a.innerHTML = svg(m.icono);
      a.append(el("span", "", m.titulo));
      if (m.id === activo) a.setAttribute("aria-current", "page");
      nav.append(a);
    }
    // a la derecha: lo ultimo que se hizo en esta seccion (en la del Historial ya esta como pestaña)
    const h = el("a", "pestana-seccion pestana-historial");
    h.href = "/historial?seccion=" + sec; h.title = "Lo último que se hizo en " + SECCIONES.find(s => s.id === sec).titulo;
    h.innerHTML = svg("historial"); h.append(el("span", "", "Historial"));
    if (sec !== "historial") nav.append(h);
    pagina.prepend(nav);
    const act = nav.querySelector('[aria-current="page"]');
    if (act && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = act.offsetLeft - 16;
  }

  // El texto que explica la pantalla (el parrafo .pie de abajo) va en un "?" al lado del titulo.
  // Se lee al tocarlo: algunas pantallas lo cambian mientras se usan (Etiquetas, Precios).
  function armarAyudaPagina() {
    const pie = document.querySelector(".pagina .pie");
    const h1 = document.querySelector(".cabecera h1");
    if (!pie || !h1) return;
    document.body.classList.add("con-ayuda");
    const caja = el("div", "titulo-ayuda");
    h1.replaceWith(caja);
    const b = el("button", "boton-ayuda", "?"); b.type = "button";
    b.title = "Qué hace esta pantalla"; b.setAttribute("aria-label", "Qué hace esta pantalla");
    b.addEventListener("click", () => ventana("Sobre esta pantalla", (d, cerrar) => {
      const t = el("div", "texto-ayuda"); t.innerHTML = pie.innerHTML;
      if (!pie.textContent.trim()) t.textContent = "Esta pantalla no tiene notas.";
      const acc = el("div", "acciones"); const c = el("button", "boton primario", "Entendido"); c.type = "button";
      c.addEventListener("click", cerrar); acc.append(c);
      d.append(t, acc);
    }));
    caja.append(h1, b);
  }

  // Cabecera compacta: con pestañas de seccion, las pestañas van en la misma fila que la hora de
  // los datos y el "?". El titulo grande solo se ve si dice algo distinto de la pestaña marcada
  // (por ejemplo el nombre de una lista de precios abierta); si repite la pestaña queda solo para
  // lectores de pantalla. Se vuelve a mirar cuando la pantalla cambia el titulo.
  const PALABRAS_VACIAS = new Set(["de", "del", "la", "el", "los", "las", "por", "en", "y"]);
  const palabras = t => sinTildes(t).split(/[^a-z0-9ñ]+/).filter(w => w && !PALABRAS_VACIAS.has(w));
  function compactarCabecera() {
    const nav = document.querySelector(".pagina > .pestanas-seccion");
    const cab = document.querySelector(".pagina .cabecera");
    const sup = cab && cab.querySelector(".cabecera-sup");
    const h1 = sup && sup.querySelector("h1");
    if (!nav || !h1) return;
    cab.classList.add("con-pestanas");
    sup.prepend(nav);
    const mirar = () => {
      const act = nav.querySelector('[aria-current="page"]');
      const pt = palabras(act ? act.textContent : ""), ph = palabras(h1.textContent);
      const repite = !h1.querySelector("a:not([hidden])") && pt.length && pt.every(w => ph.some(x => x.startsWith(w) || w.startsWith(x)));
      cab.classList.toggle("titulo-repetido", !!repite);
    };
    mirar();
    new MutationObserver(mirar).observe(h1, { childList: true, subtree: true, characterData: true, attributes: true });
  }

  // La frase que explica el filtro elegido (#explica, abajo de los filtros) no ocupa lugar:
  // queda como texto al apoyar el mouse sobre el filtro marcado (y para lectores de pantalla).
  function explicaEnFiltros() {
    const ex = document.querySelector(".barra #explica");
    if (!ex) return;
    const barra = ex.closest(".barra");
    ex.classList.add("solo-lector-explica");
    const pasar = () => {
      const t = ex.textContent.trim();
      for (const f of barra.querySelectorAll(".filtro")) {
        if (f.getAttribute("aria-pressed") === "true" && t) { f.title = t; f.dataset.explica = "1"; }
        else if (f.dataset.explica) { f.removeAttribute("title"); delete f.dataset.explica; }
      }
    };
    new MutationObserver(pasar).observe(barra, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["aria-pressed"] });
    pasar();
  }

  function iniciar(activo) {
    armarNav(activo);
    armarPestanas(activo);
    armarAyudaPagina();
    compactarCabecera();
    explicaEnFiltros();
    revisarEstado();
    precargarPantallas();
    medirBarras();
  }

  // Lo que queda pegado arriba al bajar (el aviso de conexion y la barra del buscador) tiene alto
  // variable: pestañas, filtros abiertos, ancho de la ventana. Se mide y se deja en variables CSS
  // para que la barra vaya debajo del aviso y las fichas de la derecha debajo de la barra, sin taparse.
  //   --alto-franja: alto del aviso de conexion (0 si no se ve)
  //   --alto-barra:  donde termina la barra (aviso + barra)
  function medirBarras() {
    const raiz = document.documentElement.style;
    const medir = () => {
      const franja = document.querySelector(".franja-conexion");
      const hf = franja && franja.offsetParent !== null ? franja.offsetHeight : 0;
      const barra = document.querySelector(".barra");
      const hb = barra && barra.offsetParent !== null ? barra.offsetHeight : 0;
      raiz.setProperty("--alto-franja", hf + "px");
      raiz.setProperty("--alto-barra", (hf + hb) + "px");
    };
    medir();
    if ("ResizeObserver" in window) {
      const ro = new ResizeObserver(medir);
      const observar = () => document.querySelectorAll(".franja-conexion, .barra").forEach(x => ro.observe(x));
      observar();
    }
    window.addEventListener("resize", medir);
  }

  // Pasar de una pantalla a otra sin esperar: al apoyar el mouse sobre el menu (o tocarlo)
  // el navegador ya baja la pagina (Chrome/Edge). Solo la pagina, no los datos.
  function precargarPantallas() {
    try {
      if (!HTMLScriptElement.supports || !HTMLScriptElement.supports("speculationrules")) return;
      const s = document.createElement("script");
      s.type = "speculationrules";
      s.textContent = JSON.stringify({ prefetch: [{ source: "document", where: { selector_matches: ".app-nav a[href^='/'], .pestanas-seccion a, .hoja-lista a, .filas a" }, eagerness: "moderate" }] });
      document.head.append(s);
    } catch {}
  }

  // ---------------------------------------------------------------- ordenar tablas
  // En todas las pantallas: tocar el titulo de una columna ordena la tabla por esa columna;
  // otro toque invierte el orden. Numeros y fechas arrancan de mayor a menor, textos de la A a la Z.
  // Cada celda puede traer data-orden con el valor por el que se ordena (ej. una fecha ISO);
  // si no, se usa su texto principal (sin las notas de abajo). No se ordenan las tablas con
  // campos para editar ni las marcadas con la clase "sin-orden". El orden elegido se mantiene
  // cuando la pantalla vuelve a dibujar la misma tabla (al filtrar, al actualizar).
  const ordenTablas = new Map();      // firma de la tabla -> { col, asc }
  const firmaTabla = t => location.pathname + "|" + [...t.tHead.rows[0].cells].map(c => c.textContent.trim()).join("|");
  const esOrdenable = t => t.tHead && t.tHead.rows.length && t.tBodies.length && !t.classList.contains("sin-orden")
                           && !t.tBodies[0].querySelector("input, select, textarea");
  function textoCelda(td) {
    if (!td) return "";
    if (td.dataset.orden != null) return td.dataset.orden;
    let s = "";
    for (const n of td.childNodes) if (!(n.nodeType === 1 && /^(DIV|SMALL|P|UL)$/.test(n.tagName))) s += n.textContent;
    return (s.trim() || td.textContent).trim();
  }
  const RE_FECHA = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/;
  const RE_ISO = /^(\d{4})-(\d{2})-(\d{2})/;
  const RE_NUM = /^(?:USD|US\$|\$|€)?\s*([−-]?\s*[\d.]*\d(?:,\d+)?)\s*(?:%|[^\d\s.,].*)?$/i;
  function claveCelda(s, tipo) {
    if (!s || s === "—" || s === "-") return null;
    if (tipo === "fecha") {
      let m = RE_ISO.exec(s); if (m) return +(m[1] + m[2] + m[3]);
      m = RE_FECHA.exec(s); return m ? +(m[3] + m[2].padStart(2, "0") + m[1].padStart(2, "0")) : null;
    }
    if (tipo === "numero") {
      const m = RE_NUM.exec(s); if (!m) return null;
      const n = Number(m[1].replace(/\s/g, "").replace("−", "-").replace(/\./g, "").replace(",", "."));
      return isNaN(n) ? null : n;
    }
    return s;
  }
  function tipoColumna(textos) {
    const llenos = textos.filter(s => s && s !== "—" && s !== "-");
    if (!llenos.length) return "texto";
    if (llenos.every(s => RE_FECHA.test(s) || RE_ISO.test(s))) return "fecha";
    if (llenos.every(s => RE_NUM.test(s))) return "numero";
    return "texto";
  }
  function ordenarTabla(t, col, asc) {
    const tb = t.tBodies[0];
    const filas = [...tb.rows];
    const textos = filas.map(f => textoCelda(f.cells[col]));
    const tipo = tipoColumna(textos);
    const claves = textos.map(s => claveCelda(s, tipo));
    const idx = filas.map((_, i) => i);
    const sig = asc ? 1 : -1;
    idx.sort((a, b) => {
      const x = claves[a], y = claves[b];
      if (x == null || y == null) return (x == null) - (y == null) || a - b;     // vacios siempre al final
      const c = tipo === "texto" ? x.localeCompare(y, "es", { numeric: true, sensitivity: "base" }) : x - y;
      return c * sig || a - b;
    });
    tb.append(...idx.map(i => filas[i]));
    vigia.takeRecords();      // mover las filas no es una tabla nueva: que el vigia no lo vuelva a ordenar
    [...t.tHead.rows[0].cells].forEach((th, i) => {
      if (i === col) th.setAttribute("aria-sort", asc ? "ascending" : "descending"); else th.removeAttribute("aria-sort");
    });
    return tipo;
  }
  function prepararTabla(t) {
    if (!esOrdenable(t)) return;
    for (const th of t.tHead.rows[0].cells) {
      if (!th.textContent.trim() || th.classList.contains("ordenable")) continue;
      th.classList.add("ordenable"); th.tabIndex = 0;
      th.title = th.title || "Ordenar por esta columna";
    }
    const o = ordenTablas.get(firmaTabla(t));
    if (o && t.tBodies[0].rows.length > 1) ordenarTabla(t, o.col, o.asc);
  }
  function alTocarTitulo(e) {
    const th = e.target.closest && e.target.closest("th.ordenable");
    if (!th || e.target.closest("a, button, input, select")) return;
    const t = th.closest("table");
    if (!t || !esOrdenable(t) || th.parentElement !== t.tHead.rows[0]) return;
    const col = th.cellIndex;
    const firma = firmaTabla(t);
    const previo = ordenTablas.get(firma);
    let asc;
    if (previo && previo.col === col) asc = !previo.asc;
    else asc = tipoColumna([...t.tBodies[0].rows].map(f => textoCelda(f.cells[col]))) === "texto";
    ordenarTabla(t, col, asc);
    ordenTablas.set(firma, { col, asc });
  }
  document.addEventListener("click", alTocarTitulo);
  document.addEventListener("keydown", e => { if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches("th.ordenable")) { e.preventDefault(); alTocarTitulo(e); } });
  // Las pantallas dibujan sus tablas en cualquier momento: se preparan apenas aparecen
  let pendientes = null;
  const vigia = new MutationObserver(cambios => {
    for (const c of cambios) for (const n of c.addedNodes) {
      if (n.nodeType !== 1) continue;
      const tablas = n.tagName === "TABLE" ? [n] : n.tagName === "TR" || n.tagName === "TBODY" || n.tagName === "THEAD" ? [n.closest("table")] : n.querySelectorAll("table");
      for (const t of tablas) if (t) (pendientes || (pendientes = new Set())).add(t);
    }
    if (!pendientes) return;
    const lote = pendientes; pendientes = null;
    for (const t of lote) if (t.isConnected) prepararTabla(t);
  });
  vigia.observe(document.documentElement, { childList: true, subtree: true });

  // ---------------------------------------------------------------- recientes
  // Lo ultimo que se abrio en este equipo (articulos, clientes, pedidos, remitos, cotizaciones),
  // para volver de un toque desde el inicio. x = { tipo, clave, titulo, sub, href }
  const RECIENTES = "ht_abiertos";
  function recientes(n = 10) {
    try { return JSON.parse(localStorage.getItem(RECIENTES) || "[]").slice(0, n); } catch { return []; }
  }
  function anotarReciente(x) {
    if (!x || !x.href || !x.titulo) return;
    const id = x.tipo + ":" + x.clave;
    const lista = [{ ...x, id, cuando: Date.now() }, ...recientes(40).filter(y => y.id !== id)].slice(0, 30);
    try { localStorage.setItem(RECIENTES, JSON.stringify(lista)); } catch {}
  }

  // ---------------------------------------------------------------- numeros escritos a mano
  // Como se escriben en Argentina: "1.234,50" (punto de miles, coma decimal), "3,5", y tambien "3.5"
  // (punto decimal, si no hay coma). Un punto seguido de grupos de 3 cifras es de miles: "1.500" = 1500.
  // Devuelve NaN si no es un numero (o si esta vacio).
  function leerNumero(t) {
    let x = String(t ?? "").trim().replace(/\s/g, "").replace("−", "-").replace(/^\$|%$/g, "");
    if (!x) return NaN;
    if (x.includes(",")) x = x.replace(/\./g, "").replace(",", ".");
    else if (/^-?\d{1,3}(\.\d{3})+$/.test(x)) x = x.replace(/\./g, "");
    if (!/^-?(\d+\.?\d*|\.\d+)$/.test(x)) return NaN;
    return Number(x);
  }

  // ---------------------------------------------------------------- confirmar antes de mandar
  // Ventana con el resumen de lo que se va a hacer. filas: [["Artículo", "1000092"], ...].
  // Devuelve una promesa: true si se confirma.
  function confirmar({ titulo, texto, filas, nota, ok = "Confirmar", peligro = false }) {
    return new Promise(resolver => {
      let listo = false;
      const fin = v => { if (!listo) { listo = true; resolver(v); } };
      ventana(titulo, (d, cerrar) => {
        if (texto) d.append(el("p", "", texto));
        if (filas && filas.length) {
          const ul = el("ul", "confirmar-lista");
          for (const [k, v] of filas) { const li = el("li"); li.append(el("span", "", k), el("span", "", v)); ul.append(li); }
          d.append(ul);
        }
        if (nota) d.append(el("p", "confirmar-nota", nota));
        const acc = el("div", "acciones");
        const no = el("button", "boton", "Cancelar"); no.type = "button";
        const si = el("button", "boton " + (peligro ? "peligro confirmar" : "primario"), ok); si.type = "button";
        no.addEventListener("click", () => { cerrar(); fin(false); });
        si.addEventListener("click", () => { cerrar(); fin(true); });
        d.addEventListener("close", () => fin(false));
        acc.append(no, si); d.append(acc);
        setTimeout(() => si.focus(), 30);
      });
    });
  }

  // ---------------------------------------------------------------- recordar la vista
  // Cada pantalla recuerda sus filtros, orden y pestaña: quedan en la direccion (para compartir el
  // link o volver con Atras) y en el equipo (para la proxima vez que se abre sin nada en la direccion).
  // vista(valoresPorDefecto) -> { valores, guardar(nuevos) }. Solo se guarda lo distinto del predeterminado.
  function vista(porDefecto) {
    const clave = "ht_vista_" + location.pathname;
    const params = new URLSearchParams(location.search);
    const enUrl = Object.keys(porDefecto).some(k => params.has(k));
    let guardados = {};
    if (!enUrl) { try { guardados = JSON.parse(localStorage.getItem(clave) || "{}"); } catch {} }
    const valores = {};
    for (const k of Object.keys(porDefecto)) valores[k] = enUrl ? (params.get(k) ?? porDefecto[k]) : (guardados[k] ?? porDefecto[k]);
    function guardar(nuevos) {
      Object.assign(valores, nuevos);
      const p = new URLSearchParams(location.search);
      const distintos = {};
      for (const [k, v] of Object.entries(valores)) {
        if (v == null || String(v) === String(porDefecto[k])) p.delete(k);
        else { p.set(k, v); distintos[k] = String(v); }
      }
      try { localStorage.setItem(clave, JSON.stringify(distintos)); } catch {}
      const q = p.toString();
      history.replaceState(history.state, "", location.pathname + (q ? "?" + q : "") + location.hash);
    }
    if (!enUrl && Object.keys(guardados).length) guardar({});   // que la direccion muestre lo recordado
    return { valores, guardar };
  }

  // ---------------------------------------------------------------- imprimir
  // Boton "Imprimir" (comun.css tiene el formato: fondo blanco, sin menu ni botones).
  // Arriba de lo impreso va el titulo de la pantalla, la fecha y la hora.
  function botonImprimir(texto) {
    const b = el("button", "boton chico", texto || "Imprimir"); b.type = "button";
    b.title = "Imprimir o guardar en PDF";
    b.addEventListener("click", imprimir);
    return b;
  }
  function imprimir() {
    let enc = document.querySelector(".encabezado-impresion");
    if (!enc) { enc = el("div", "encabezado-impresion solo-impresion"); document.querySelector(".pagina")?.prepend(enc); }
    enc.textContent = `Herramienta Sianco · ${document.title.split("|")[0].trim()} · impreso el ${new Date().toLocaleDateString("es-AR")} a las ${hora(new Date())}`;
    window.print();
  }

  // ---------------------------------------------------------------- escanear desde cualquier lado
  // Saca una foto (o elige una) y lee los codigos con escaner.js, que se carga la primera vez.
  // Devuelve los textos leidos ([] si no leyo nada; null si no se eligio foto).
  let cargaEscaner = null;
  function cargarEscaner() {
    if (window.Escaner) return Promise.resolve();
    if (!cargaEscaner) cargaEscaner = new Promise((ok, mal) => {
      const s = document.createElement("script"); s.src = "/escaner.js";
      s.onload = ok; s.onerror = () => { cargaEscaner = null; mal(new Error("No se pudo cargar el lector de códigos.")); };
      document.head.append(s);
    });
    return cargaEscaner;
  }
  function escanearFoto() {
    return new Promise((resolver, rechazar) => {
      const i = el("input"); i.type = "file"; i.accept = "image/*"; i.setAttribute("capture", "environment"); i.hidden = true;
      document.body.append(i);
      i.addEventListener("change", async () => {
        const f = i.files[0]; i.remove();
        if (!f) return resolver(null);
        try { await cargarEscaner(); resolver((await Escaner.leerFoto(f)).map(t => String(t).trim()).filter(Boolean)); }
        catch (e) { rechazar(e); }
      });
      i.addEventListener("cancel", () => { i.remove(); resolver(null); });
      i.click();
    });
  }
  // Escanear y abrir lo leido en Buscar articulo (que decide si es una partida, un codigo o un codigo de barras)
  async function escanearYBuscar() {
    try {
      const t = await escanearFoto();
      if (t === null) return;
      if (!t.length) { avisar("No se pudo leer ningún código. Probá más cerca, derecho y con buena luz.", null, 5); return; }
      location.href = "/buscar?leido=" + encodeURIComponent(t.join("\n"));
    } catch (e) { avisar(e.message || "No se pudo leer la foto.", null, 5); }
  }

  // ---------------------------------------------------------------- novedades de la version
  // Despues de una actualizacion se muestra una vez lo nuevo (novedades.json: lo mas nuevo primero).
  const compararVersion = (a, b) => {
    const x = String(a).split(".").map(Number), y = String(b).split(".").map(Number);
    for (let i = 0; i < Math.max(x.length, y.length); i++) { const d = (x[i] || 0) - (y[i] || 0); if (d) return d; }
    return 0;
  };
  const esVersion = v => /^\d+(\.\d+)*$/.test(String(v || ""));
  async function leerNovedades() {
    try { return (await (await fetch("/novedades.json", { cache: "no-store" })).json()).versiones || []; } catch { return []; }
  }
  function revisarNovedades(version) {
    if (!esVersion(version)) return;          // version de prueba (0.0-dev): nada
    let vista = null;
    try { vista = localStorage.getItem("ht_version_vista"); localStorage.setItem("ht_version_vista", version); } catch { return; }
    if (!esVersion(vista) || compararVersion(version, vista) <= 0) return;   // primera vez en este equipo, o sin cambios
    mostrarNovedades(false, vista, version);
  }
  async function mostrarNovedades(todas, desde, hasta) {
    const vs = await leerNovedades();
    const lista = todas ? vs.slice(0, 3) : vs.filter(v => compararVersion(v.version, desde) > 0 && compararVersion(v.version, hasta) <= 0);
    if (!lista.length) { if (todas) avisar("Todavía no hay notas de las versiones."); return; }
    ventana(todas ? "Novedades" : "Hay novedades en la Herramienta", (d, cerrar) => {
      d.classList.add("novedades");
      for (const v of lista) {
        d.append(el("p", "version-nueva", "Versión " + v.version + (v.fecha ? " · " + fecha(v.fecha) : "")));
        const ul = el("ul");
        for (const c of v.cambios || []) ul.append(el("li", "", c));
        d.append(ul);
      }
      const acc = el("div", "acciones"); const b = el("button", "boton primario", "Entendido"); b.type = "button";
      b.addEventListener("click", cerrar); acc.append(b); d.append(acc);
    });
  }

  // Buscador con boton para borrar
  function conectarBuscador(input, botonLimpiar, alCambiar) {
    let espera;
    const actualizar = () => { botonLimpiar.hidden = !input.value; };
    input.addEventListener("input", () => { actualizar(); clearTimeout(espera); espera = setTimeout(alCambiar, 120); });
    botonLimpiar.addEventListener("click", () => { input.value = ""; actualizar(); alCambiar(); input.focus(); });
    actualizar();
  }

  return { MODULOS, SECCIONES, dev: DESARROLLADOR, $, el, norm, sinCeros, tokens, fmt, fmtPrecio, num, hora, fecha, fechaHora, unidad, pedir, textoError,
           cajaError, esCelular, instalada, iniciar, conectarBuscador, autocompletar, resaltar, svg, esqueleto, avisar, copiarLink, textoDatos, exportar, botonExportar, guardado, linkCliente,
           // quien modifica
           nombre: leerNombre, pedirNombre: () => pedirNombre(false), alCambiarNombre: f => oyentes.push(f),
           escribir, ventana, campo, botones, recientes, anotarReciente,
           alReconectar: f => alVolver.push(f),
           leerNumero, confirmar, vista, botonImprimir, imprimir, escanearFoto, escanearYBuscar, paleta, queHacer };
})();
