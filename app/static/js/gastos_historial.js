(() => {
  const inputSrv = document.getElementById("hist-servicio-id");
  const btnBuscar = document.getElementById("btn-hist-buscar");
  const tbody = document.getElementById("tabla-historial-gastos");
  const totalEl = document.getElementById("hist-total-bs");

  if (!inputSrv || !tbody) return;

  const formatBs = (val) => `Bs ${Number(val || 0).toFixed(2)}`;

  const escapeHtml = (val) =>
    String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const renderComprobante = (url) => {
    if (!url) return `<span class="rf-text-muted small">Sin comprobante</span>`;
    if (url.startsWith("data:image/")) {
      return `<span class="badge bg-info text-dark">Imagen adjunta</span>`;
    }
    const safeUrl = escapeHtml(url);
    return `<a href="${safeUrl}" target="_blank" rel="noopener" class="rf-text-link">Ver archivo</a>`;
  };

  const cargarHistorial = async () => {
    const srvId = Number(inputSrv.value || 1);
    if (!srvId || srvId < 1) {
      tbody.innerHTML = `<tr><td colspan="6" class="text-center text-danger py-3">Ingresa un ID de servicio válido.</td></tr>`;
      return;
    }

    tbody.innerHTML = `<tr><td colspan="6" class="text-center rf-text-muted py-4">Cargando gastos...</td></tr>`;

    try {
      const resp = await fetch(`/api/chofer/servicios/${srvId}/gastos`);
      if (!resp.ok) {
        tbody.innerHTML = `<tr><td colspan="6" class="text-center text-danger py-3">No se pudieron cargar los gastos (${resp.status})</td></tr>`;
        return;
      }

      const data = await resp.json();
      const lista = Array.isArray(data.gastos) ? data.gastos : [];
      if (totalEl) {
        totalEl.textContent = formatBs(data.total_bs);
      }

      if (!lista.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="text-center rf-text-muted py-4">Sin gastos registrados para el servicio #${srvId}.</td></tr>`;
        return;
      }

      tbody.innerHTML = lista
        .map(
          (g) => `
          <tr>
            <td><strong>#${escapeHtml(g.id)}</strong></td>
            <td>${escapeHtml(g.tipo)}</td>
            <td class="text-end fw-semibold">${formatBs(g.monto)}</td>
            <td>
              <span class="badge ${g.sincronizado ? "bg-success" : "bg-warning text-dark"}">
                ${g.sincronizado ? "Sincronizado" : "Pendiente"}
              </span>
            </td>
            <td>${renderComprobante(g.fotografia_url)}</td>
            <td><code class="rf-idempotency-key small">${escapeHtml((g.idempotency_key || "").slice(0, 13))}${g.idempotency_key && g.idempotency_key.length > 13 ? "…" : ""}</code></td>
          </tr>
        `
        )
        .join("");
    } catch {
      tbody.innerHTML = `<tr><td colspan="6" class="text-center text-danger py-3">Error de conexión al consultar el historial.</td></tr>`;
    }
  };

  btnBuscar?.addEventListener("click", cargarHistorial);
  inputSrv.addEventListener("change", cargarHistorial);

  cargarHistorial();
})();