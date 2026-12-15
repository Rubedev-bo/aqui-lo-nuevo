(() => {
  const csrf = decodeURIComponent(
    document.cookie
      .split("; ")
      .find((item) => item.startsWith("csrf_access_token="))
      ?.replace("csrf_access_token=", "") || ""
  );
  let liquidacionActualId = null;

  const servicioInput = document.getElementById("liq-servicio-id");
  const btnConciliar = document.getElementById("btn-conciliar");
  const btnCerrar = document.getElementById("btn-cerrar");
  const liqIdEl = document.getElementById("liq-id");
  const liqEstadoEl = document.getElementById("liq-estado");
  const liqTotalEl = document.getElementById("liq-total");
  const msgEl = document.getElementById("liq-mensaje");

  if (!servicioInput || !btnConciliar || !btnCerrar || !msgEl) return;

  const mostrarMsg = (texto, tipo) => {
    msgEl.textContent = texto;
    msgEl.className = `alert alert-${tipo} mt-3 mb-0`;
  };

  btnConciliar.addEventListener("click", async () => {
    const id = Number(servicioInput.value);
    if (!id || id < 1) {
      mostrarMsg("Ingresa un ID de servicio válido.", "danger");
      return;
    }

    btnConciliar.disabled = true;
    try {
      const resp = await fetch(`/api/operaciones/servicios/${id}/liquidacion`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(csrf ? { "X-CSRF-TOKEN": csrf } : {}),
        },
      });
      const data = await resp.json();
      if (!resp.ok) {
        mostrarMsg(data.error || `Error HTTP ${resp.status} al conciliar.`, "danger");
        return;
      }

      liquidacionActualId = data.id;
      liqIdEl.textContent = `#${data.id}`;
      liqTotalEl.textContent = `Bs ${Number(data.monto_total || 0).toFixed(2)}`;
      liqEstadoEl.textContent = data.cerrado ? "Cerrada" : "Conciliada";
      liqEstadoEl.className = `badge ${data.cerrado ? "bg-dark" : "bg-info text-dark"}`;
      btnCerrar.disabled = Boolean(data.cerrado);
      mostrarMsg("Liquidación conciliada correctamente.", "success");
    } catch {
      mostrarMsg("Error de conexión al conciliar.", "danger");
    } finally {
      btnConciliar.disabled = false;
    }
  });

  btnCerrar.addEventListener("click", async () => {
    if (!liquidacionActualId) return;

    btnCerrar.disabled = true;
    try {
      const resp = await fetch(`/api/operaciones/liquidaciones/${liquidacionActualId}/cerrar`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(csrf ? { "X-CSRF-TOKEN": csrf } : {}),
        },
      });
      const data = await resp.json();
      if (!resp.ok) {
        mostrarMsg(data.error || `Error HTTP ${resp.status} al cerrar.`, "danger");
        btnCerrar.disabled = false;
        return;
      }

      liqEstadoEl.textContent = "Cerrada";
      liqEstadoEl.className = "badge bg-dark";
      btnCerrar.disabled = true;
      mostrarMsg("Liquidación aprobada y cerrada de forma inmutable.", "success");
    } catch {
      mostrarMsg("Error de conexión al cerrar la liquidación.", "danger");
      btnCerrar.disabled = false;
    }
  });
})();