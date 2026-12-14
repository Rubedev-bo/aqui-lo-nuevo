import { apiRequest, makeElement, notify } from "./api.js";

const historyBody = document.querySelector("[data-history]");
const conflictsContainer = document.querySelector("[data-conflicts]");
const substitutionsContainer = document.querySelector("[data-substitutions]");
const status = document.querySelector("[data-report-status]");

function csrfToken() {
  const cookie = document.cookie.split("; ").find(item => item.startsWith("csrf_access_token="));
  return cookie ? decodeURIComponent(cookie.slice("csrf_access_token=".length)) : "";
}

function showStatus(message, tone = "info") {
  status.textContent = message;
  status.className = `alert alert-${tone} mt-4`;
}

function renderHistory(rows) {
  historyBody.replaceChildren();
  for (const row of rows) {
    const tr = document.createElement("tr");
    const values = [
      row.servicio_id,
      row.cliente || "—",
      row.vehiculo_placa || `#${row.vehiculo_id}`,
      row.chofer_nombre || `#${row.chofer_id}`,
      row.estado,
      `${Number(row.distancia_estimada_km).toFixed(2)} km`,
      row.distancia_real_km == null ? "—" : `${Number(row.distancia_real_km).toFixed(2)} km`,
    ];
    for (const value of values) {
      const cell = document.createElement("td");
      cell.textContent = value;
      tr.append(cell);
    }
    historyBody.append(tr);
  }
  if (!rows.length) {
    const row = document.createElement("tr");
    const cell = makeElement("td", "rf-text-muted", "Aún no hay servicios registrados.");
    cell.colSpan = 7;
    row.append(cell);
    historyBody.append(row);
  }
}

function renderConflicts(rows) {
  conflictsContainer.replaceChildren();
  if (!rows.length) {
    conflictsContainer.append(makeElement("p", "rf-text-muted mb-0", "No se detectaron solapamientos activos."));
    return;
  }
  for (const conflict of rows) {
    const item = makeElement("div", "alert alert-warning");
    const resources = [
      conflict.vehiculo_id ? `vehículo #${conflict.vehiculo_id}` : "",
      conflict.chofer_id ? `chofer #${conflict.chofer_id}` : "",
    ].filter(Boolean).join(" · ");
    item.textContent = `Servicios #${conflict.servicios.join(" y ")} · ${resources} · ${conflict.motivo}`;
    conflictsContainer.append(item);
  }
}

function renderSubstitutions(rows) {
  substitutionsContainer.replaceChildren();
  if (!rows.length) {
    substitutionsContainer.append(makeElement("p", "rf-text-muted mb-0", "No se han registrado sustituciones."));
    return;
  }
  for (const item of rows) {
    const line = makeElement(
      "p",
      "mb-2",
      `Servicio #${item.servicio_id}: vehículo #${item.vehiculo_anterior_id} → #${item.vehiculo_nuevo_id}; chofer #${item.chofer_anterior_id} → #${item.chofer_nuevo_id}. Motivo: ${item.motivo}`,
    );
    substitutionsContainer.append(line);
  }
}

async function loadReports() {
  showStatus("Actualizando historial y conflictos…");
  try {
    const [history, conflicts] = await Promise.all([
      apiRequest("/api/reportes/historial"),
      apiRequest("/api/reportes/conflictos"),
    ]);
    renderHistory(history.servicios);
    renderSubstitutions(history.sustituciones);
    renderConflicts(conflicts);
    showStatus("Reportes actualizados.", "success");
  } catch (error) {
    showStatus(error.message, "danger");
  }
}

async function uploadWorkbook(form, endpoint) {
  if (!form.reportValidity()) return;
  const response = await fetch(endpoint, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-TOKEN": csrfToken() },
    body: new FormData(form),
  });
  const result = await response.json();
  if (!response.ok) {
    const details = Array.isArray(result.filas)
      ? ` ${result.filas.map(item => `Fila ${item.fila}: ${item.error}`).join("; ")}`
      : "";
    throw new Error(`${result.error || "No se pudo importar el archivo."}${details}`);
  }
  return result;
}

document.querySelector("[data-refresh-reports]").addEventListener("click", loadReports);

document.querySelector("[data-efficiency-form]").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  try {
    const serviceId = form.elements.servicio_id.value;
    const result = await apiRequest(`/api/reportes/servicios/${serviceId}/eficiencia`, {
      method: "PUT",
      body: JSON.stringify({
        distancia_real_km: Number(form.elements.distancia_real_km.value),
        combustible_real_litros: Number(form.elements.combustible_real_litros.value),
      }),
    });
    const message = `Datos reales guardados. Km estimados ${result.distancia_estimada_km}; combustible estimado ${result.combustible_estimado_litros} L.`;
    notify(result.alerta_desviacion ? `${message} Desviación ${result.desviacion_porcentaje}% (>10%).` : message,
      result.alerta_desviacion ? "warning" : "success");
    await loadReports();
  } catch (error) {
    notify(error.message, "danger");
  }
});

document.querySelector("[data-extra-expense-form]").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  try {
    const serviceId = form.elements.servicio_id.value;
    await apiRequest(`/api/reportes/servicios/${serviceId}/gastos-adicionales`, {
      method: "POST",
      body: JSON.stringify({
        tipo: form.elements.tipo.value.trim(),
        descripcion: form.elements.descripcion.value.trim(),
        monto: Number(form.elements.monto.value),
        subcontratado: form.elements.subcontratado.checked,
      }),
    });
    form.reset();
    notify("Gasto adicional registrado.");
  } catch (error) {
    notify(error.message, "danger");
  }
});

document.querySelector("[data-package-import]")?.addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const result = await uploadWorkbook(event.currentTarget, "/api/admin/paquetes/importar");
    event.currentTarget.reset();
    notify(`${result.importados} paquete(s) importado(s).`);
  } catch (error) {
    notify(error.message, "danger");
  }
});

document.querySelector("[data-request-import]").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const result = await uploadWorkbook(event.currentTarget, "/api/operaciones/solicitudes/importar");
    event.currentTarget.reset();
    notify(`${result.importadas} solicitud(es) importada(s).`);
    await loadReports();
  } catch (error) {
    notify(error.message, "danger");
  }
});

loadReports();
