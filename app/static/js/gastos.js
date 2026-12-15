(() => {
  const QUEUE_KEY = "rutafacil_gastos_pendientes_v1";
  const csrf = document.querySelector('form[action*="logout"] input[name="csrf_token"]')?.value || "";

  const form = document.getElementById("form-gasto");
  const servicioInput = document.getElementById("servicio-id");
  const tipoInput = document.getElementById("tipo-gasto");
  const montoInput = document.getElementById("monto-gasto");
  const fotoCamaraInput = document.getElementById("foto-camara");
  const fotoUrlInput = document.getElementById("foto-url");
  const avisoFoto = document.getElementById("aviso-foto");
  const keyInput = document.getElementById("idempotency-key");
  const msgBox = document.getElementById("mensaje-gasto");
  const badgeConn = document.getElementById("estado-conexion");
  const contadorEl = document.getElementById("contador-pendientes");
  const btnSync = document.getElementById("btn-sincronizar");
  const btnNuevaClave = document.getElementById("btn-nueva-clave");

  if (!form) return;

  let fotoDataUrl = null;

  const leerCola = () => {
    try {
      return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
    } catch {
      return [];
    }
  };

  const guardarCola = (items) => {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
    if (contadorEl) contadorEl.textContent = String(items.length);
  };

  const nuevaClave = () => {
    if (!keyInput) return;
    keyInput.value =
      window.crypto && crypto.randomUUID
        ? crypto.randomUUID()
        : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
            const r = (Math.random() * 16) | 0;
            const v = c === "x" ? r : (r & 0x3) | 0x8;
            return v.toString(16);
          });
  };

  const tieneFoto = () => Boolean(fotoDataUrl || (fotoUrlInput && fotoUrlInput.value.trim()));

  const validarFoto = () => {
    const monto = parseFloat(montoInput?.value || "0");
    const requiereFoto = monto > 50;
    if (avisoFoto) avisoFoto.classList.toggle("d-none", !requiereFoto);
    return !requiereFoto || tieneFoto();
  };

  const mostrarMensaje = (texto, tipo) => {
    if (!msgBox) return;
    msgBox.textContent = texto;
    msgBox.className = `alert alert-${tipo} mt-3 mb-0`;
  };

  const limpiarFormulario = () => {
    if (fotoCamaraInput) fotoCamaraInput.value = "";
    fotoDataUrl = null;
    if (fotoUrlInput) fotoUrlInput.value = "";
    if (montoInput) montoInput.value = "";
    nuevaClave();
    validarFoto();
  };

  const subirComprobanteSiBase64 = async (valorFoto) => {
    if (!valorFoto || !valorFoto.startsWith("data:image/")) {
      return { ok: true, url: valorFoto || null };
    }
    const resp = await fetch("/api/chofer/comprobantes", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(csrf ? { "X-CSRF-TOKEN": csrf } : {}),
      },
      body: JSON.stringify({ data_url: valorFoto }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.url) {
      return {
        ok: false,
        error: data.error || `Error al subir comprobante (HTTP ${resp.status})`,
      };
    }
    return { ok: true, url: data.url };
  };

  const enviarAlServidor = async (item) => {
    const subida = await subirComprobanteSiBase64(item.fotografia_url);
    if (!subida.ok) {
      return { ok: false, status: 400, data: { error: subida.error } };
    }

    const resp = await fetch(`/api/chofer/servicios/${item.servicio_id}/gastos`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(csrf ? { "X-CSRF-TOKEN": csrf } : {}),
      },
      body: JSON.stringify({
        tipo: item.tipo,
        monto: item.monto,
        fotografia_url: subida.url,
        idempotency_key: item.idempotency_key,
      }),
    });
    const data = await resp.json().catch(() => ({}));
    return { ok: resp.ok, status: resp.status, data };
  };

  const sincronizarCola = async () => {
    const cola = leerCola();
    if (!cola.length) return;
    const restantes = [];
    let enviados = 0;

    for (const item of cola) {
      try {
        const res = await enviarAlServidor(item);
        if (res.ok) {
          enviados += 1;
        } else {
          restantes.push(item);
        }
      } catch {
        restantes.push(item);
      }
    }
    guardarCola(restantes);
    if (enviados > 0) {
      mostrarMensaje(`Sincronizados ${enviados} gasto(s) pendiente(s).`, "success");
    }
  };

  const actualizarRed = () => {
    const online = navigator.onLine;
    if (badgeConn) {
      badgeConn.textContent = online ? "Online" : "Offline";
      badgeConn.className = `badge px-3 py-2 ${online ? "bg-success" : "bg-warning text-dark"}`;
    }
    if (online && leerCola().length > 0) {
      sincronizarCola();
    }
  };

  fotoCamaraInput?.addEventListener("change", () => {
    const file = fotoCamaraInput.files && fotoCamaraInput.files[0];
    if (!file) {
      fotoDataUrl = null;
      validarFoto();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      fotoDataUrl = typeof reader.result === "string" ? reader.result : null;
      validarFoto();
    };
    reader.readAsDataURL(file);
  });

  nuevaClave();
  guardarCola(leerCola());
  actualizarRed();
  window.addEventListener("online", actualizarRed);
  window.addEventListener("offline", actualizarRed);
  montoInput?.addEventListener("input", validarFoto);
  fotoUrlInput?.addEventListener("input", validarFoto);
  btnNuevaClave?.addEventListener("click", nuevaClave);
  btnSync?.addEventListener("click", sincronizarCola);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const servicioId = Number(servicioInput?.value);
    const monto = parseFloat(montoInput?.value || "0");
    const fotoFinal = fotoDataUrl || fotoUrlInput?.value.trim() || null;

    if (!servicioId || Number.isNaN(monto) || monto <= 0) {
      mostrarMensaje("Completa un ID de servicio y un monto válido mayor a 0.", "danger");
      return;
    }
    if (monto > 50 && !fotoFinal) {
      avisoFoto?.classList.remove("d-none");
      mostrarMensaje("Envío bloqueado: fotografía obligatoria para gastos mayores a Bs 50.00.", "danger");
      return;
    }

    const payload = {
      servicio_id: servicioId,
      tipo: tipoInput?.value || "Combustible",
      monto,
      fotografia_url: fotoFinal,
      idempotency_key: keyInput?.value || "",
    };

    if (!navigator.onLine) {
      const cola = leerCola();
      cola.push(payload);
      guardarCola(cola);
      mostrarMensaje("Sin conexión: gasto guardado en cola local para sincronizar.", "warning");
      limpiarFormulario();
      return;
    }

    try {
      const res = await enviarAlServidor(payload);
      if (!res.ok) {
        mostrarMensaje(
          typeof res.data.error === "string"
            ? res.data.error
            : JSON.stringify(res.data.error || `Error HTTP ${res.status}`),
          "danger"
        );
        return;
      }
      mostrarMensaje(
        res.data.duplicado
          ? `Registro duplicado ignorado por idempotencia (ID #${res.data.id}).`
          : `Gasto registrado correctamente (ID #${res.data.id}).`,
        "success"
      );
      limpiarFormulario();
    } catch {
      const cola = leerCola();
      cola.push(payload);
      guardarCola(cola);
      mostrarMensaje("Error de red: gasto guardado en cola local.", "warning");
      nuevaClave();
    }
  });
})();