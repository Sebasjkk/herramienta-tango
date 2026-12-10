// Formulario para modificar o dar de alta una ficha de Tango (clientes, articulos), como el ABM del Tango web:
// los campos agrupados en solapas y lo que sale de una tabla en desplegables. El servidor manda la lista de
// campos ({campo, etiqueta, tipo, solapa, valor, largo|minimo|maximo|opciones, obligatorio}).
// Al modificar se mandan solo los campos tocados (quedan marcados «modificado»); en el alta, todos los cargados.
(() => {
  const { el, pedir, textoError } = HT;
  const CODIGOS = new Set(["COD_GVA14", "COD_STA11", "MODELO"]);   // codigos: en mayusculas y sin espacios

  const estilo = document.createElement("style");
  estilo.textContent = `
  .form-ficha { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 14px; margin: 8px 0; }
  .campo-ficha { display: flex; flex-direction: column; gap: 3px; font-size: .85rem; }
  .campo-ficha input:not([type=checkbox]), .campo-ficha textarea, .campo-ficha select { font: inherit; padding: 6px 8px; border: 1px solid var(--linea); border-radius: 6px; width: 100%; box-sizing: border-box; }
  .campo-ficha.ancho { grid-column: 1 / -1; }
  .campo-ficha.cambiado > span { color: var(--patina); font-weight: 600; }
  .campo-ficha.cambiado > span::after { content: " · modificado"; font-weight: 400; font-size: .75rem; }
  .campo-ficha.casilla { flex-direction: row; align-items: center; gap: 8px; }
  .campo-ficha.casilla input { width: 17px; height: 17px; accent-color: var(--patina-fondo); margin: 0; }
  .dias-ficha { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 6px 16px; border: 1px solid var(--linea); border-radius: 8px; padding: 8px 12px; margin: 0; }
  .dias-ficha legend { font-size: .85rem; padding: 0 4px; }
  dialog.editar-ficha { width: min(760px, calc(100vw - 24px)); max-width: min(760px, calc(100vw - 24px)); }
  .editar-ficha .filtros { margin: 4px 0 6px; }
  .editar-ficha .solapa-ficha[hidden] { display: none; }`;
  document.head.append(estilo);

  // titulo; origen: URL que devuelve {campos}; nuevo: alta o modificacion; enviar(datos): promesa que guarda;
  // nota: texto al pie (opcional); antes(ficha, cuerpo): para agregar algo arriba de las solapas (opcional)
  HT.formularioFicha = function ({ titulo, origen, nuevo, enviar, nota, antes }) {
    return HT.ventana(titulo, async (d, cerrar) => {
      const cuerpo = el("div"); cuerpo.append(HT.esqueleto(6, "plano")); d.append(cuerpo);
      let ficha;
      try { ficha = (await pedir(origen, true)).datos; }
      catch (e) { cuerpo.replaceChildren(el("p", "mensaje-error", textoError(e))); return; }

      const entradas = new Map();
      const leer = (f, inp) => f.tipo === "si_no" || f.tipo === "sn" ? inp.checked
        : f.tipo === "opcion" ? (inp.value === "" ? null : Number(inp.value))
        : f.tipo === "numero" ? Number(String(inp.value).replace(",", ".") || 0)
        : CODIGOS.has(f.campo) ? inp.value.trim().toUpperCase() : inp.value.trim();
      const distinto = (f, inp) => leer(f, inp) !== f.valor;
      const marcar = () => { if (nuevo) return; for (const [, [f, inp, lab]] of entradas) lab.classList.toggle("cambiado", distinto(f, inp)); };

      function control(f) {
        let inp;
        if (f.tipo === "si_no" || f.tipo === "sn") { inp = el("input"); inp.type = "checkbox"; inp.checked = f.valor; }
        else if (f.tipo === "opcion") {
          inp = el("select");
          inp.append(new Option("(ninguno)", ""));
          for (const o of f.opciones) inp.append(new Option(o.texto, o.id));
          inp.value = f.valor === null ? "" : String(f.valor);
        } else if (f.tipo === "numero") {
          inp = el("input"); inp.type = "number"; inp.step = "any"; inp.inputMode = "decimal"; inp.value = f.valor;
          if (f.minimo !== null && f.minimo !== undefined) inp.min = f.minimo;
          if (f.maximo !== null && f.maximo !== undefined) inp.max = f.maximo;
        } else {
          inp = el(f.tipo === "largo" ? "textarea" : "input"); inp.value = f.valor;
          if (f.largo) inp.maxLength = f.largo; if (f.tipo === "largo") inp.rows = 6;
          if (f.campo.includes("MAIL")) { inp.type = "email"; inp.autocomplete = "off"; }
        }
        inp.name = f.campo;
        if (f.obligatorio) inp.required = true;
        if (CODIGOS.has(f.campo)) {
          inp.autocapitalize = "characters"; inp.spellcheck = false; inp.style.textTransform = "uppercase";
          inp.pattern = "[^\\s]+"; inp.title = "Sin espacios";
        }
        inp.addEventListener(inp.tagName === "SELECT" || inp.type === "checkbox" ? "change" : "input", marcar);
        return inp;
      }

      // solapas en el orden en que vienen los campos
      const solapas = [];
      for (const f of ficha.campos) if (!solapas.includes(f.solapa)) solapas.push(f.solapa);
      const barra = el("div", "filtros"); barra.setAttribute("role", "tablist");
      const paneles = new Map();
      for (const s of solapas) {
        const b = el("button", "filtro", s); b.type = "button"; b.setAttribute("aria-pressed", "false");
        b.addEventListener("click", () => mostrar(s));
        barra.append(b);
        paneles.set(s, [b, el("div", "form-ficha solapa-ficha")]);
      }
      function mostrar(s) { for (const [k, [b, p]] of paneles) { b.setAttribute("aria-pressed", String(k === s)); p.hidden = k !== s; } }
      if (solapas.length < 2) barra.hidden = true;

      let dias = null;
      for (const f of ficha.campos) {
        const panel = paneles.get(f.solapa)[1];
        const inp = control(f);
        if (f.campo.startsWith("COBRA_")) {          // días de cobranza del cliente: casillas juntas
          if (!dias) { dias = el("fieldset", "dias-ficha"); dias.append(el("legend", "", "Días de cobranza")); panel.append(dias); }
          const lab = el("label", "campo-ficha casilla"); lab.append(inp, el("span", "", f.etiqueta.replace(/^Cobranza: /, "")));
          dias.append(lab); entradas.set(f.campo, [f, inp, lab]); continue;
        }
        const casilla = f.tipo === "si_no" || f.tipo === "sn";
        const lab = el("label", "campo-ficha" + (casilla ? " casilla" : "") + (f.tipo === "largo" ? " ancho" : ""));
        if (casilla) lab.append(inp, el("span", "", f.etiqueta));
        else lab.append(el("span", "", f.etiqueta + (f.obligatorio ? " *" : "")), inp);
        panel.append(lab); entradas.set(f.campo, [f, inp, lab]);
      }
      d.classList.add("editar-ficha");
      mostrar(solapas[0]);

      const err = el("p", "mensaje-error"); err.hidden = true;
      const acc = el("div", "acciones");
      const no = el("button", "boton", "Cancelar"); no.type = "button"; no.addEventListener("click", cerrar);
      const textoBoton = nuevo ? "Crear en Tango" : "Guardar en Tango";
      const si = el("button", "boton primario", textoBoton); si.type = "button";
      si.addEventListener("click", async () => {
        const datos = {};
        for (const [k, [f, inp]] of entradas) {
          if (inp.reportValidity && !inp.checkValidity()) { mostrar(f.solapa); inp.reportValidity(); return; }
          const v = leer(f, inp);
          if (nuevo ? v !== null && v !== "" : distinto(f, inp)) datos[k] = v;
        }
        if (!Object.keys(datos).length) { cerrar(); return; }
        err.hidden = true; si.disabled = true; si.textContent = "Guardando…";
        try {
          await enviar(datos);
          cerrar();
        } catch (e) { err.textContent = textoError(e); err.hidden = false; si.disabled = false; si.textContent = textoBoton; }
      });
      acc.append(no, si);
      const arriba = antes ? antes(ficha) : null;
      cuerpo.replaceChildren(...(arriba ? [arriba] : []), barra, ...[...paneles.values()].map(x => x[1]), err,
        el("p", "nota", nota || (nuevo ? "Los campos con * son obligatorios."
          : "Se cambia en Tango solo lo que modifiques (queda marcado como «modificado»); la ficha anterior queda guardada en el registro.")),
        acc);
    });
  };
})();
