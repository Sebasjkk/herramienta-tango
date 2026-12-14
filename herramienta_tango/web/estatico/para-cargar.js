// Cotizaciones para cargar en Tango: quien arma la cotizacion por fuera de Tango la carga aca (queda en
// la PC de la oficina, a la vista de todos) y quien la pasa a Tango la ve armada, copia los codigos y,
// al terminar, la marca como cargada con el numero que le dio Tango.
// Tango no deja crear cotizaciones por la API con la licencia de Sianco: por eso se cargan a mano, o con el
// robot de la Herramienta de la PC donde esta Tango, que tipea los renglones (robot_tango.py).
// Si la cotizacion ya esta en PDF (hecha fuera de Tango con el formato de Sianco), «Subir PDF» la lee y
// deja el formulario completo para revisar (cotizacion_pdf.py).
(() => {
  const { el, fmt, fmtPrecio, fecha, fechaHora, pedir, textoError, norm } = HT;
  const RUTA = "/api/cotizaciones/para-cargar";

  const estilo = document.createElement("style");
  estilo.textContent = `
  .pc-barra { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 4px 0 12px; }
  .pc-barra .filtros { margin: 0; flex: 1 1 auto; }
  .pc-lista { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
  .pc-cot { border: 1px solid var(--linea); border-radius: 12px; background: var(--papel); }
  .pc-cot.abierta { border-color: var(--patina); }
  .pc-cab { all: unset; box-sizing: border-box; display: grid; grid-template-columns: 1fr auto; gap: 2px 12px; width: 100%; padding: 10px 14px; cursor: pointer; }
  .pc-cab:focus-visible { outline: 2px solid var(--patina); border-radius: 12px; }
  .pc-cli { font-weight: 700; }
  .pc-total { text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; }
  .pc-meta { grid-column: 1 / -1; font-size: .8rem; color: var(--plomo); }
  .pc-cuerpo { padding: 0 14px 14px; }
  .pc-cuerpo .tabla td.der, .pc-cuerpo .tabla th.der { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .pc-cod { all: unset; cursor: copy; font-family: ui-monospace, monospace; font-weight: 600; color: var(--patina); }
  .pc-cod:hover { text-decoration: underline; }
  .pc-datos { display: flex; flex-wrap: wrap; gap: 4px 18px; margin: 4px 0 10px; font-size: .88rem; }
  .pc-datos b { font-weight: 600; }
  .pc-notas { white-space: pre-wrap; background: var(--fondo); border-radius: 8px; padding: 8px 10px; font-size: .88rem; }
  .pc-acc { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  .pc-sug { margin: 8px 0; padding: 8px 10px; border: 1px dashed var(--patina); border-radius: 8px; font-size: .88rem; }
  .pc-estado { font-size: .75rem; font-weight: 700; padding: 1px 8px; border-radius: 99px; background: var(--fondo); }
  .pc-estado.pend { color: var(--ambar); }
  .pc-estado.ok { color: var(--patina); }
  .pc-avisos { margin: 0 0 10px; padding: 8px 10px 8px 26px; border-radius: 8px; background: var(--fondo); border-left: 3px solid var(--ambar); font-size: .88rem; }
  .pc-pasos { margin: 6px 0 10px; padding-left: 22px; font-size: .92rem; }
  .pc-pasos li { margin: 4px 0; }
  .pc-robot details { margin-top: 10px; font-size: .85rem; }
  .pc-robot details input { font: inherit; padding: 4px 6px; border: 1px solid var(--linea); border-radius: 6px; width: 100%; box-sizing: border-box; }
  dialog.pc-form { width: min(900px, calc(100vw - 24px)); max-width: min(900px, calc(100vw - 24px)); }
  .pc-form .fila { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px 12px; }
  .pc-form label.c { display: flex; flex-direction: column; gap: 3px; font-size: .85rem; position: relative; }
  .pc-form input, .pc-form select, .pc-form textarea { font: inherit; padding: 6px 8px; border: 1px solid var(--linea); border-radius: 6px; width: 100%; box-sizing: border-box; }
  .pc-form .ancho { grid-column: 1 / -1; }
  .pc-ren { width: 100%; border-collapse: collapse; margin: 10px 0 4px; font-size: .88rem; }
  .pc-ren th { text-align: left; font-weight: 600; font-size: .78rem; color: var(--plomo); padding: 2px 4px; }
  .pc-ren td { padding: 3px 4px; vertical-align: top; }
  .pc-ren td.art { position: relative; min-width: 220px; }
  .pc-ren td.n input { text-align: right; min-width: 70px; }
  .pc-ren .ref { display: block; font-size: .74rem; color: var(--plomo); margin-top: 2px; }
  .pc-ren .ref button { all: unset; cursor: pointer; color: var(--patina); text-decoration: underline; }
  .pc-ren td.imp { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; padding-top: 9px; }
  .pc-quitar { all: unset; cursor: pointer; color: var(--plomo); padding: 6px; font-size: 1.1rem; }
  .pc-total-form { text-align: right; font-weight: 700; margin: 4px 0 10px; }
  @media (max-width: 700px) {
    .pc-ren thead { display: none; }
    .pc-ren tr { display: grid; grid-template-columns: 1fr 1fr 1fr auto; border-bottom: 1px solid var(--linea); padding: 6px 0; }
    .pc-ren td.art { grid-column: 1 / -1; }
  }`;
  document.head.append(estilo);

  let lista = null, error = null, filtro = "para_cargar", abierta = null;
  let clientes = null, articulos = null, precios = null;
  let alCambiar = () => {}, abrirAlLlegar = null;

  const moneda = m => m === "US$" ? "US$ " : "$ ";
  const pendientes = () => (lista || []).filter(c => c.estado === "para_cargar");
  const quien = q => (q || "").replace(/\s*\([^)]*\)\s*$/, "") || "alguien";     // sin la IP

  async function cargar(forzar) {
    try {
      lista = (await pedir(RUTA, forzar)).datos; error = null;
      if (abrirAlLlegar) { const c = lista.find(x => x.id === abrirAlLlegar); if (c) { abierta = c.id; filtro = c.estado; } abrirAlLlegar = null; }
    }
    catch (e) { error = e; }
    alCambiar();
  }

  // ------------------------------------------------------------------ datos para el formulario
  function traerAuxiliares() {
    if (!clientes) pedir("/api/clientes").then(d => { clientes = d.datos; }, () => { clientes = []; });
    if (!articulos) pedir("/api/articulos").then(d => { articulos = d.datos; }, () => { articulos = []; });
    if (!precios) pedir("/api/precios").then(d => { precios = d.datos; }, () => { precios = []; });
  }
  // Precio de referencia: el especial del cliente o el de su lista
  function referencia(cli, codigo) {
    if (!precios || !codigo) return null;
    const c = cli && cli.codigo && (clientes || []).find(x => x.codigo === cli.codigo);
    const del = precios.filter(p => p.codigo_articulo === codigo);
    const propio = c && del.find(p => p.codigo_cliente && p.codigo_cliente === c.codigo && p.precio > 0);
    if (propio) return { precio: propio.precio, moneda: propio.moneda, de: "precio del cliente" };
    const lista = c && c.lista_precios && del.find(p => !p.codigo_cliente && norm(p.lista) === norm(c.lista_precios) && p.precio > 0);
    if (lista) return { precio: lista.precio, moneda: lista.moneda, de: lista.lista };
    return null;
  }

  // ------------------------------------------------------------------ formulario (nueva / editar)
  // previa con id: editar. Sin id: nueva, ya completa (la que se leyo de un PDF, con sus avisos)
  function formulario(previa) {
    traerAuxiliares();
    const editando = !!(previa && previa.id);
    HT.ventana(editando ? "Editar cotización para cargar" : previa ? "Revisá la cotización leída del PDF" : "Nueva cotización para cargar", (d, cerrar) => {
      d.classList.add("pc-form");
      if (previa && previa.avisos && previa.avisos.length) {
        const ul = el("ul", "pc-avisos");
        for (const a of previa.avisos) ul.append(el("li", "", a));
        d.append(ul);
      }
      const f = el("form"); f.noValidate = true; d.append(f);
      let cli = previa ? { ...previa.cliente } : { codigo: "", nombre: "" };

      const fila = el("div", "fila");
      const lCli = el("label", "c ancho"); lCli.append(el("span", "", "Cliente *"));
      const iCli = el("input"); iCli.placeholder = "Buscá por nombre o código; si es nuevo, escribí el nombre";
      iCli.value = cli.codigo ? `${cli.nombre} (${cli.codigo})` : cli.nombre; iCli.autocomplete = "off";
      lCli.append(iCli);
      const nCli = el("span", "nota", cli.codigo ? "" : cli.nombre ? "No está en Tango: se carga como cliente nuevo." : "");
      lCli.append(nCli);
      HT.autocompletar(iCli, () => (clientes || []).filter(c => c.habilitado !== false)
        .map(c => ({ t: c.razon_social || c.codigo, c: c.codigo, s: c.lista_precios || "", cli: c })), {
        alElegir: it => { cli = { codigo: it.cli.codigo, nombre: it.cli.razon_social || it.cli.codigo }; iCli.value = `${cli.nombre} (${cli.codigo})`; nCli.textContent = it.cli.lista_precios ? "Lista: " + it.cli.lista_precios : ""; refrescarRefs(); },
      });
      iCli.addEventListener("input", () => { cli = { codigo: "", nombre: iCli.value.trim() }; nCli.textContent = cli.nombre ? "No está en Tango: se carga como cliente nuevo." : ""; });

      const lMon = el("label", "c"); lMon.append(el("span", "", "Moneda"));
      const sMon = el("select"); sMon.append(new Option("Pesos", "$"), new Option("Dólares", "US$")); sMon.value = previa ? previa.moneda : "$";
      lMon.append(sMon);
      const lVig = el("label", "c"); lVig.append(el("span", "", "Vigencia hasta"));
      const iVig = el("input"); iVig.type = "date";
      iVig.value = previa ? previa.vigencia || "" : new Date(Date.now() + 15 * 864e5).toISOString().slice(0, 10);
      lVig.append(iVig);
      const lOc = el("label", "c"); lOc.append(el("span", "", "Referencia del cliente"));
      const iOc = el("input"); iOc.maxLength = 40; iOc.placeholder = "Pedido de cotización, mail…"; iOc.value = previa ? previa.orden_compra || "" : "";
      lOc.append(iOc);
      const lObs = el("label", "c ancho"); lObs.append(el("span", "", "Observaciones (van al campo Observaciones de Tango)"));
      const iObs = el("input"); iObs.maxLength = 120; iObs.placeholder = "FC $ con leyenda de ajuste NC o ND"; iObs.value = previa ? previa.observaciones || "" : "";
      lObs.append(iObs);
      fila.append(lCli, lMon, lVig, lOc, lObs);

      // Renglones
      const tabla = el("table", "pc-ren");
      const th = el("tr"); for (const t of ["Artículo", "Cantidad", "Precio unit.", "Bonif. %", "Importe", ""]) th.append(el("th", "", t));
      const thead = el("thead"); thead.append(th); const tb = el("tbody"); tabla.append(thead, tb);
      const filas = [];
      const totalEl = el("p", "pc-total-form");
      const leerN = i => { const n = Number(String(i.value).replace(",", ".")); return isFinite(n) ? n : 0; };
      function recalcular() {
        let t = 0;
        for (const x of filas) {
          const imp = leerN(x.cant) * leerN(x.precio) * (1 - leerN(x.bonif) / 100);
          x.imp.textContent = imp ? fmtPrecio.format(imp) : "—"; t += imp;
        }
        totalEl.textContent = "Total: " + moneda(sMon.value) + fmtPrecio.format(t)
          + (previa && previa.total_pdf != null && !editando ? ` (en el PDF: ${fmtPrecio.format(previa.total_pdf)})` : "");
      }
      function refrescarRefs() { for (const x of filas) x.mostrarRef(); }
      function agregar(r) {
        const x = { codigo: r ? r.codigo : "", tr: el("tr") };
        const tdA = el("td", "art"); const iA = el("input"); iA.autocomplete = "off"; iA.placeholder = "Código o descripción";
        iA.value = r ? (r.codigo ? `${r.codigo} · ${r.descripcion}` : r.descripcion) : "";
        const ref = el("span", "ref"); tdA.append(iA, ref);
        const num = (v, paso) => { const td = el("td", "n"); const i = el("input"); i.inputMode = "decimal"; i.value = v ?? ""; if (paso) i.placeholder = paso; i.addEventListener("input", recalcular); td.append(i); return [td, i]; };
        const [tdC, iC] = num(r ? r.cantidad : "", "0");
        const [tdP, iP] = num(r ? r.precio : "", "0,00");
        const [tdB, iB] = num(r && r.bonificacion ? r.bonificacion : "", "0");
        const tdI = el("td", "imp"); const tdQ = el("td");
        const q = el("button", "pc-quitar", "×"); q.type = "button"; q.title = "Quitar renglón";
        q.addEventListener("click", () => { x.tr.remove(); filas.splice(filas.indexOf(x), 1); if (!filas.length) agregar(); recalcular(); });
        tdQ.append(q);
        x.tr.append(tdA, tdC, tdP, tdB, tdI, tdQ); tb.append(x.tr);
        Object.assign(x, { art: iA, cant: iC, precio: iP, bonif: iB, imp: tdI, descripcion: r ? r.descripcion : "" });
        x.mostrarRef = () => {
          const rf = referencia(cli, x.codigo);
          ref.replaceChildren();
          if (!rf) return;
          const b = el("button", "", "usar"); b.type = "button";
          b.addEventListener("click", () => { iP.value = rf.precio; recalcular(); });
          ref.append(`${rf.de}: ${rf.moneda} ${fmtPrecio.format(rf.precio)} · `, b);
          if (iP.value) return;
          // se completa solo si la moneda coincide; con el primer precio, la cotizacion toma la moneda de la lista
          const sinPrecios = filas.every(o => o === x || !o.precio.value);
          if (rf.moneda !== sMon.value && sinPrecios) { sMon.value = rf.moneda; HT.avisar(`La cotización pasó a ${rf.moneda === "US$" ? "dólares" : "pesos"}, como la lista del cliente`); }
          if (rf.moneda === sMon.value) { iP.value = rf.precio; recalcular(); }
        };
        HT.autocompletar(iA, () => (articulos || []).map(a => ({ t: a.descripcion, c: a.codigo, s: a.descripcion_adicional || "", a })), {
          alElegir: it => { x.codigo = it.a.codigo; x.descripcion = it.a.descripcion; iA.value = `${it.a.codigo} · ${it.a.descripcion}`; x.mostrarRef(); iC.focus(); },
        });
        iA.addEventListener("input", () => { x.codigo = ""; x.descripcion = iA.value.trim(); ref.replaceChildren(); });
        filas.push(x); recalcular();
        return x;
      }
      (previa ? previa.renglones : [null]).forEach(agregar);
      const masR = el("button", "boton chico", "+ Agregar renglón"); masR.type = "button";
      masR.addEventListener("click", () => agregar().art.focus());
      sMon.addEventListener("change", recalcular);

      const lNot = el("label", "c ancho"); lNot.append(el("span", "", "Notas para quien la carga (condiciones, plazo de entrega, lo que haga falta)"));
      const tNot = el("textarea"); tNot.rows = 3; tNot.maxLength = 1000; tNot.value = previa ? previa.notas || "" : ""; lNot.append(tNot);

      const err = el("p", "mensaje-error"); err.hidden = true;
      const acc = el("div", "acciones");
      const no = el("button", "boton", "Cancelar"); no.type = "button"; no.addEventListener("click", cerrar);
      const si = el("button", "boton primario", editando ? "Guardar cambios" : "Guardar para cargar"); si.type = "submit";
      acc.append(no, si);
      f.append(fila, tabla, masR, totalEl, lNot, err, acc);

      f.addEventListener("submit", async e => {
        e.preventDefault();
        const renglones = filas.filter(x => x.art.value.trim() || x.cant.value).map(x => ({
          codigo: x.codigo, descripcion: x.codigo ? x.descripcion : x.art.value.trim(),
          cantidad: x.cant.value, precio: x.precio.value, bonificacion: x.bonif.value }));
        const datos = { cliente: cli, moneda: sMon.value, vigencia: iVig.value, orden_compra: iOc.value, observaciones: iObs.value, notas: tNot.value, renglones };
        err.hidden = true; si.disabled = true;
        try {
          const r = (await HT.escribir(RUTA + "/guardar", { id: editando ? previa.id : null, datos })).datos;
          cerrar(); abierta = r.id; filtro = "para_cargar";
          HT.avisar(editando ? "Cambios guardados" : "Guardada: queda para cargar en Tango");
          cargar(true);
        } catch (e2) { err.textContent = textoError(e2); err.hidden = false; si.disabled = false; }
      });
      setTimeout(() => iCli.focus(), 50);
    });
  }

  // ------------------------------------------------------------------ subir el PDF de una cotizacion hecha fuera de Tango
  function subirPdf() {
    const i = el("input"); i.type = "file"; i.accept = ".pdf,application/pdf";
    i.addEventListener("change", async () => {
      const f = i.files && i.files[0];
      if (!f) return;
      HT.avisar("Leyendo el PDF… puede tardar unos segundos");
      try {
        const archivo = await new Promise((ok, mal) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] || ""); r.onerror = () => mal(new Error("No se pudo leer el archivo.")); r.readAsDataURL(f); });
        const datos = (await HT.escribir(RUTA + "/leer-pdf", { nombre: f.name, archivo })).datos;
        formulario(datos);
      } catch (e) { HT.avisar(textoError(e)); }
    });
    i.click();
  }

  // ------------------------------------------------------------------ robot: escribe los renglones en Tango
  // Solo anda en la Herramienta de la PC donde esta Tango (la direccion empieza con localhost o 127.0.0.1)
  const enEstaPc = () => ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  function robot(c, cotsTango) {
    HT.ventana("Escribir los renglones en Tango", (d, cerrar) => {
      d.classList.add("pc-robot");
      if (!enEstaPc()) {
        d.append(el("p", "", "El robot escribe en el Tango de la PC donde está abierta la Herramienta. Abrila desde el acceso directo "
          + "«Herramienta Sianco» de la PC donde vas a cargar la cotización (la dirección empieza con localhost) y tocá este botón ahí."));
        const acc = el("div", "acciones"); const b = el("button", "boton", "Cerrar"); b.type = "button"; b.addEventListener("click", cerrar); acc.append(b); d.append(acc);
        return;
      }
      const sin = c.renglones.filter(r => !r.codigo).length;
      // Con el cliente: arranca en Talonario (recien tocado Agregar). Sin el (cliente nuevo): desde el primer Artículo.
      const lCli = el("label", "c"); const chk = el("input"); chk.type = "checkbox"; chk.checked = !!c.cliente.codigo; chk.disabled = !c.cliente.codigo;
      lCli.style.flexDirection = "row"; lCli.style.alignItems = "center"; lCli.style.gap = "8px";
      lCli.append(chk, c.cliente.codigo ? `Completar también el cliente (${c.cliente.codigo})` : "El cliente no está en Tango: cargalo a mano");
      const pasos = el("ol", "pc-pasos");
      function dibujarPasos() {
        pasos.replaceChildren();
        if (chk.checked) {
          pasos.append(el("li", "", "En Tango abrí Generación de cotizaciones y tocá Agregar (el cursor queda en Talonario). No toques nada más."));
          pasos.append(el("li", "", `Tocá «Escribir». Tango pasa adelante y se carga el cliente ${c.cliente.codigo} (Tango pone su lista de precios)`
            + (c.observaciones ? ", las observaciones" : "") + ` y los ${c.renglones.length} renglones. Abajo a la derecha aparece una ventanita con el avance. `
            + "No toques el teclado ni el mouse hasta que termine (para frenarlo, hacé clic en otra ventana)."));
        } else {
          pasos.append(el("li", "", "En Tango abrí Generación de cotizaciones, tocá Agregar y completá el encabezado (cliente, moneda)."));
          pasos.append(el("li", "", "Dejá el cursor en la columna Artículo del primer renglón."));
          pasos.append(el("li", "", `Tocá «Escribir»: se escriben los ${c.renglones.length} renglones, con el avance en una ventanita abajo a la derecha. No toques el teclado ni el mouse hasta que termine.`));
        }
        const rev = el("li"); rev.append("Revisá la moneda (", el("b", "", c.moneda === "US$" ? "extranjera, dólares" : "corriente, pesos"), ")",
          c.vigencia ? ", la vigencia (" : "", c.vigencia ? el("b", "", fecha(c.vigencia)) : "", c.vigencia ? ")" : "",
          !chk.checked && c.observaciones ? `, poné en Observaciones «${c.observaciones}»` : "",
          ` y que el subtotal sea ${moneda(c.moneda)}${fmtPrecio.format(c.total)}. Grabá en Tango.`);
        pasos.append(rev);
      }
      chk.addEventListener("change", dibujarPasos); dibujarPasos();
      d.append(lCli, pasos);
      if (sin) d.append(el("p", "mensaje-error", `${sin === 1 ? "Un renglón no tiene" : sin + " renglones no tienen"} código de Tango: editá la cotización y elegí el artículo antes.`));

      // Ajustes: las teclas de cada renglon dependen de como recorre la grilla este Tango
      const det = el("details"); det.append(el("summary", "", "Ajustes del robot (si escribe en la columna equivocada)"));
      const opc = { robot_encabezado_teclas: "", robot_cotizacion_teclas: "", robot_decimal: ".", robot_pausa_ms: 500 };
      const iE = el("input"); const iT = el("input"); const iD = el("input"); iD.maxLength = 1; const iP = el("input"); iP.inputMode = "numeric";
      const lab = (t, i) => { const l = el("label", "c"); l.append(el("span", "", t), i); return l; };
      det.append(el("p", "nota", "{cliente}, {observaciones}, {codigo}, {cantidad}, {precio} y {bonificacion} se reemplazan; {ENTER} y {TAB} son esas teclas "
        + "({ENTER 5}: cinco veces); {AVISO} acepta el cartel «Atención» de Tango si aparece. Probá primero con una cotización de un renglón."),
        lab("Teclas del encabezado (desde Talonario)", iE), lab("Teclas por renglón", iT), lab("Separador decimal que espera Tango", iD), lab("Pausa entre renglones (milisegundos)", iP));
      const gAj = el("button", "boton chico", "Guardar ajustes"); gAj.type = "button"; det.append(gAj);
      pedir("/api/opciones", true).then(r => { Object.assign(opc, r.datos); iE.value = opc.robot_encabezado_teclas; iT.value = opc.robot_cotizacion_teclas; iD.value = opc.robot_decimal; iP.value = opc.robot_pausa_ms; }).catch(() => {});
      gAj.addEventListener("click", async () => {
        try {
          for (const [k, v] of [["robot_encabezado_teclas", iE.value.trim()], ["robot_cotizacion_teclas", iT.value.trim()], ["robot_decimal", iD.value || "."], ["robot_pausa_ms", Math.round(Number(iP.value) || 500)]])
            if (v !== opc[k]) { await HT.escribir("/api/opciones", { clave: k, valor: v }); opc[k] = v; }
          HT.avisar("Ajustes del robot guardados");
        } catch (e) { HT.avisar(textoError(e)); }
      });
      // Diagnostico: que ve Windows de la pantalla de Tango (para que el robot deje de contar Enter)
      const diag = el("details"); diag.append(el("summary", "", "Diagnóstico de la pantalla de Tango"));
      diag.append(el("p", "nota", "Con la cotización abierta en Tango (Agregar, con el cliente y un renglón cargados a mano), tocá «Diagnosticar». "
        + "Solo mira la pantalla: no escribe nada. Después tocá «Descargar el detalle» y mandá ese archivo."));
      const bDiag = el("button", "boton chico", "Diagnosticar"); bDiag.type = "button";
      const res = el("div");
      diag.append(bDiag, res);
      bDiag.addEventListener("click", async () => {
        bDiag.disabled = true; bDiag.textContent = "Mirando la pantalla de Tango…"; res.replaceChildren();
        try {
          const r = (await HT.escribir("/api/robot/diagnostico", {})).datos;
          const z = r.resumen;
          res.append(el("p", "", z.veredicto),
            el("p", "nota", `${z.proceso || ""} · ${z.elementos} elementos · ${z.campos} campos (${z.campos_con_valor} con valor) · ${z.win32} controles internos`
              + (z.rotulos.length ? " · ve: " + z.rotulos.join(", ") : "")));
          const bajar = el("button", "boton chico", "Descargar el detalle"); bajar.type = "button";
          bajar.addEventListener("click", () => {
            const a = el("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 1)], { type: "application/json" }));
            a.download = "diagnostico-tango.json"; document.body.append(a); a.click(); a.remove();
          });
          res.append(bajar);
        } catch (e) { res.append(el("p", "mensaje-error", textoError(e))); }
        bDiag.disabled = false; bDiag.textContent = "Diagnosticar";
      });
      d.append(det, diag);

      const f = el("form"); d.append(f);
      const { ok, error } = HT.botones(f, "Escribir", cerrar);
      if (sin) ok.disabled = true;
      f.addEventListener("submit", async e => {
        e.preventDefault(); ok.disabled = true; error("");
        ok.textContent = "Escribiendo…";
        try {
          const r = (await HT.escribir("/api/robot/cotizacion", { renglones: c.renglones, con_cliente: chk.checked, cliente: c.cliente.codigo,
            observaciones: c.observaciones || "", subtotal: moneda(c.moneda) + fmtPrecio.format(c.total) })).datos;
          cerrar();
          HT.avisar(`Listo: ${r.escritos} renglones escritos en Tango. Revisá y grabá allá.`);
          marcarCargada(c, cotsTango);
        } catch (e2) { error(textoError(e2)); ok.disabled = false; ok.textContent = "Escribir"; }
      });
    });
  }

  // ------------------------------------------------------------------ marcar como cargada
  function marcarCargada(c, cotsTango) {
    const desde = (c.creada || "").slice(0, 10);
    const candidatas = (cotsTango || []).filter(t => c.cliente.codigo && t.codigo_cliente === c.cliente.codigo && (t.fecha || "") >= desde)
      .filter(t => !(lista || []).some(o => o.id_tango === t.id)).slice(0, 5);
    HT.ventana("Marcar como cargada en Tango", (d, cerrar) => {
      d.append(el("p", "", `${c.cliente.nombre} · ${moneda(c.moneda)}${fmtPrecio.format(c.total)}`));
      let elegida = null;
      const i = HT.campo(d, "Número que le dio Tango (opcional)", { placeholder: "BA3250", maxLength: 20 });
      if (candidatas.length) {
        const s = el("div", "pc-sug"); s.append(el("p", "", "En Tango aparecieron estas de este cliente desde que se armó:"));
        for (const t of candidatas) {
          const b = el("button", "boton chico", `${t.numero_corto} · ${fecha(t.fecha)}`); b.type = "button";
          b.addEventListener("click", () => { i.value = t.numero_corto; elegida = t; });
          s.append(b, " ");
        }
        d.append(s);
      }
      i.addEventListener("input", () => { elegida = null; });
      const f = el("form"); d.append(f);
      const { ok, error } = HT.botones(f, "Marcar como cargada", cerrar);
      f.addEventListener("submit", async e => {
        e.preventDefault(); ok.disabled = true;
        const t = elegida || (cotsTango || []).find(x => norm(x.numero_corto) === norm(i.value));
        try {
          await HT.escribir(RUTA + "/cargada", { id: c.id, numero: i.value.trim(), id_tango: t ? t.id : null });
          cerrar(); HT.avisar("Marcada como cargada"); cargar(true);
        } catch (e2) { error(textoError(e2)); ok.disabled = false; }
      });
      setTimeout(() => i.focus(), 50);
    });
  }

  async function accion(ruta, c, texto) {
    try { await HT.escribir(RUTA + ruta, { id: c.id }); HT.avisar(texto); cargar(true); }
    catch (e) { HT.avisar(textoError(e)); }
  }

  function copiar(texto, aviso) {
    navigator.clipboard.writeText(texto).then(() => HT.avisar(aviso), () => HT.avisar("No se pudo copiar"));
  }

  // ------------------------------------------------------------------ vista
  function detalle(c, cotsTango) {
    const cu = el("div", "pc-cuerpo");
    const datos = el("div", "pc-datos");
    const dato = (k, v) => { if (!v) return; const s = el("span"); s.append(el("b", "", k + ": "), v); datos.append(s); };
    dato("Cliente", c.cliente.codigo ? `${c.cliente.codigo} · ${c.cliente.nombre}` : `${c.cliente.nombre} (nuevo, no está en Tango)`);
    dato("Moneda", c.moneda === "US$" ? "Dólares" : "Pesos");
    dato("Vigencia", c.vigencia ? fecha(c.vigencia) : "");
    dato("Referencia", c.orden_compra);
    dato("Observaciones", c.observaciones);
    cu.append(datos);
    const t = el("table", "tabla"); const th = el("tr");
    for (const [x, cl] of [["Código", ""], ["Descripción", ""], ["Cantidad", "der"], ["Precio unit.", "der"], ["Bonif.", "der"], ["Importe", "der"]]) th.append(el("th", cl, x));
    const thead = el("thead"); thead.append(th); const tb = el("tbody");
    for (const r of c.renglones) {
      const tr = el("tr"); const tdc = el("td");
      if (r.codigo) {
        const b = el("button", "pc-cod", r.codigo); b.type = "button"; b.title = "Copiar el código";
        b.addEventListener("click", () => copiar(r.codigo, `Código ${r.codigo} copiado`)); tdc.append(b);
      } else tdc.append(el("span", "nota", "sin código"));
      tr.append(tdc, el("td", "", r.descripcion), el("td", "der", fmt.format(r.cantidad)), el("td", "der", fmtPrecio.format(r.precio)),
                el("td", "der", r.bonificacion ? fmt.format(r.bonificacion) + " %" : "—"), el("td", "der", fmtPrecio.format(r.importe)));
      tb.append(tr);
    }
    const tf = el("tr"); const tdt = el("td", "der", "Total"); tdt.colSpan = 5;
    const tdTot = el("td", "der"); tdTot.append(el("b", "", moneda(c.moneda) + fmtPrecio.format(c.total)));
    tf.append(tdt, tdTot);
    tb.append(tf);
    t.append(thead, tb);
    const env = el("div", "tabla-envoltura"); env.append(t); cu.append(env);
    if (c.notas) cu.append(el("p", "pc-notas", c.notas));
    const acc = el("div", "pc-acc");
    const boton = (txt, clase, f) => { const b = el("button", "boton chico " + (clase || ""), txt); b.type = "button"; b.addEventListener("click", f); acc.append(b); return b; };
    boton("Copiar renglones", "", () => copiar(c.renglones.map(r => [r.codigo, r.descripcion, String(r.cantidad).replace(".", ","),
      String(r.precio).replace(".", ","), String(r.bonificacion || 0).replace(".", ",")].join("\t")).join("\n"),
      "Renglones copiados (código, descripción, cantidad, precio, bonificación)"));
    if (c.estado === "para_cargar") {
      boton("Escribir en Tango", "primario", () => robot(c, cotsTango));
      boton("Ya la cargué en Tango", "", () => marcarCargada(c, cotsTango));
      boton("Editar", "", () => formulario(c));
      boton("Borrar", "peligro", async () => {
        if (await HT.confirmar({ titulo: "Borrar cotización para cargar", texto: `${c.cliente.nombre} · ${moneda(c.moneda)}${fmtPrecio.format(c.total)}. No se puede deshacer.`, ok: "Borrar", peligro: true }))
          accion("/borrar", c, "Borrada");
      });
    } else {
      boton("Volver a «para cargar»", "", () => { filtro = "para_cargar"; accion("/reabrir", c, "Vuelve a estar para cargar"); });
    }
    cu.append(acc);
    return cu;
  }

  function dibujar(cont, cotsTango) {
    if (!lista) { cont.replaceChildren(error ? HT.cajaError(error, () => cargar(true)) : HT.esqueleto(4)); return; }
    const barra = el("div", "pc-barra");
    const nueva = el("button", "boton primario", "+ Nueva para cargar"); nueva.type = "button";
    nueva.addEventListener("click", () => formulario(null));
    const pdf = el("button", "boton", "Subir PDF"); pdf.type = "button"; pdf.title = "Cotización hecha fuera de Tango, con el formato de Sianco";
    pdf.addEventListener("click", subirPdf);
    const fs = el("div", "filtros");
    const cargadas = lista.filter(c => c.estado === "cargada");
    for (const [id, tit, n] of [["para_cargar", "Para cargar", pendientes().length], ["cargada", "Ya cargadas", cargadas.length]]) {
      const b = el("button", "filtro", tit); b.type = "button"; b.append(el("b", "", fmt.format(n)));
      b.setAttribute("aria-pressed", String(filtro === id));
      b.addEventListener("click", () => { filtro = id; abierta = null; dibujar(cont, cotsTango); });
      fs.append(b);
    }
    barra.append(fs, pdf, nueva);
    const vis = lista.filter(c => c.estado === filtro);
    if (filtro === "para_cargar") vis.sort((a, b) => a.id - b.id);    // la mas vieja primero
    const frag = [barra];
    if (!vis.length) frag.push(el("p", "aviso", filtro === "para_cargar"
      ? "No hay cotizaciones esperando. Si alguien armó una por fuera de Tango, subí el PDF con «Subir PDF» (o cargala con «Nueva para cargar») y aparece acá."
      : "Todavía no se marcó ninguna como cargada."));
    else {
      const ul = el("ul", "pc-lista");
      for (const c of vis.slice(0, filtro === "cargada" ? 50 : 500)) {
        const li = el("li", "pc-cot" + (abierta === c.id ? " abierta" : ""));
        const cab = el("button", "pc-cab"); cab.type = "button"; cab.setAttribute("aria-expanded", String(abierta === c.id));
        const est = c.estado === "cargada"
          ? el("span", "pc-estado ok", "Cargada" + (c.numero_tango ? " · " + c.numero_tango : ""))
          : el("span", "pc-estado pend", "Para cargar");
        const izq = el("span", "pc-cli"); izq.append(c.cliente.nombre, " ", est);
        const n = c.renglones.length;
        const meta = c.estado === "cargada"
          ? `Armada por ${quien(c.creada_por)} ${fechaHora(c.creada, true)} · cargada por ${quien(c.cargada_por)} ${fechaHora(c.cargada, true)}`
          : `Armada por ${quien(c.creada_por)} ${fechaHora(c.creada, true)} · ${n} ${n === 1 ? "renglón" : "renglones"}${c.vigencia ? " · vigencia " + fecha(c.vigencia) : ""}`;
        cab.append(izq, el("span", "pc-total", moneda(c.moneda) + fmtPrecio.format(c.total)), el("span", "pc-meta", meta));
        cab.addEventListener("click", () => { abierta = abierta === c.id ? null : c.id; dibujar(cont, cotsTango); });
        li.append(cab);
        if (abierta === c.id) {
          li.append(detalle(c, cotsTango));
          if (c.estado === "cargada" && c.id_tango) {
            const a = el("a", "", "Ver la cotización " + (c.numero_tango || "") + " en la lista"); a.href = "/cotizaciones?ver=" + c.id_tango;
            const pa = el("p"); pa.append(a); li.querySelector(".pc-cuerpo").prepend(pa);
          }
        }
        ul.append(li);
      }
      frag.push(ul);
    }
    cont.replaceChildren(...frag);
  }

  HT.paraCargar = {
    cargar, dibujar, formulario,
    cuenta: () => pendientes().length,
    alCambiar: f => { alCambiar = f; },
    abrir: id => { abrirAlLlegar = id; },
  };
})();
