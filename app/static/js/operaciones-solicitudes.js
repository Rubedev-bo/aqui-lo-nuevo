import { apiRequest, makeElement, notify, setBusy } from "./api.js";

const requestForm = document.getElementById("solicitud-form");
const requestList = document.querySelector("[data-request-list]");
const packageSelect = requestForm.elements.paquete_id;
const status = document.querySelector("[data-request-status]");
const alternativesPanel = document.querySelector("[data-alternatives-panel]");
const alternativesList = document.querySelector("[data-alternatives]");
const substitutionForm = document.querySelector("[data-substitution]");
const stopList = document.querySelector("[data-stop-list]");
const serviceActions = document.querySelector("[data-service-actions]");
let currentRequestId = null;
let currentAlternatives = [];

function addStopField() {
  if (stopList.children.length >= 24) {
    notify("Una solicitud admite hasta 24 paradas adicionales.", "warning");
    return;
  }
  const row = makeElement("div", "col-12 row g-2 align-items-end");
  const definitions = [
    ["nombre", "Nombre", "text", 150],
    ["direccion", "Dirección", "text", 250],
    ["latitud", "Latitud", "number", null],
    ["longitud", "Longitud", "number", null],
  ];
  for (const [name, label, type, maxLength] of definitions) {
    const column = makeElement("div", name === "nombre" || name === "direccion" ? "col-md-3" : "col-5 col-md-2");
    const inputId = `stop-${stopList.children.length}-${name}`;
    const inputLabel = makeElement("label", "form-label", label);
    inputLabel.htmlFor = inputId;
    const input = document.createElement("input");
    input.id = inputId;
    input.name = name;
    input.type = type;
    input.className = "form-control";
    input.required = name !== "direccion";
    if (maxLength) input.maxLength = maxLength;
    if (name === "latitud") {
      input.min = "-90";
      input.max = "90";
      input.step = "any";
    } else if (name === "longitud") {
      input.min = "-180";
      input.max = "180";
      input.step = "any";
    }
    column.append(inputLabel, input);
    row.append(column);
  }
  const action = makeElement("div", "col-2 col-md-1");
  const remove = makeElement("button", "btn btn-outline-danger w-100", "×");
  remove.type = "button";
  remove.setAttribute("aria-label", "Quitar parada adicional");
  remove.addEventListener("click", () => row.remove());
  action.append(remove);
  row.append(action);
  stopList.append(row);
}

function csrfToken() {
  const cookie = document.cookie.split("; ").find(item => item.startsWith("csrf_access_token="));
  return cookie ? decodeURIComponent(cookie.slice("csrf_access_token=".length)) : "";
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-TOKEN": csrfToken(),
    },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  return { response, result };
}

async function loadPackages() {
  const packages = await apiRequest("/api/admin/paquetes");
  packageSelect.replaceChildren(new Option("Selecciona un paquete", ""));
  for (const item of packages) {
    const option = new Option(
      `${item.nombre} · ${Number(item.distancia_estimada_km).toFixed(2)} km estimados`,
      item.id,
    );
    packageSelect.add(option);
  }
}

function formatLocalDate(value) {
  return new Date(value).toLocaleString();
}

async function loadRequests() {
  const rows = await apiRequest("/api/operaciones/solicitudes");
  requestList.replaceChildren();
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const value of [
      row.cliente_nombre || "Sin nombre",
      row.hotel_nombre,
      formatLocalDate(row.salida),
      row.pasajeros,
      row.estado,
    ]) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(td);
    }
    const action = document.createElement("td");
    const button = makeElement("button", "btn btn-sm btn-outline-primary", "Ver Top 3");
    button.type = "button";
    button.addEventListener("click", () => loadAlternatives(row.id));
    action.append(button);
    tr.append(action);
    requestList.append(tr);
  }
}

function renderAlternative(alternative, index, serviceId = null) {
  const card = makeElement("article", "col-12 col-md-6 col-xl-4");
  const body = makeElement("div", "rf-card h-100 p-3");
  body.append(
    makeElement("p", "rf-eyebrow rf-eyebrow--blue", `ALTERNATIVA #${index + 1}`),
    makeElement("h3", "h5", `Bs ${Number(alternative.costo_estimado).toFixed(2)}`),
    makeElement("p", "rf-text-muted", alternative.justificacion_ranking),
  );
  const breakdown = makeElement("dl", "small");
  const rows = [
    ["Vehículo", `#${alternative.vehiculo_id}`],
    ["Chofer", `#${alternative.chofer_id}`],
    ["Tramo A · vacío", `${Number(alternative.distancia_a_km).toFixed(2)} km`],
    ["Tramo B · tour", `${Number(alternative.distancia_b_km).toFixed(2)} km`],
    ["Combustible", `Bs ${Number(alternative.costo_desglosado.combustible).toFixed(2)}`],
    ["Viáticos", `Bs ${Number(alternative.costo_desglosado.viaticos).toFixed(2)}`],
    ["Peajes", `Bs ${Number(alternative.costo_desglosado.peajes).toFixed(2)}`],
    ["Penalización km vacío", `Bs ${Number(alternative.costo_desglosado.penalizacion_km_vacio).toFixed(2)}`],
    ["Fuente", alternative.fuente_distancia === "osrm" ? "OSRM Bolivia" : "Estimación del catálogo"],
  ];
  for (const [label, value] of rows) {
    const term = makeElement("dt", "text-body-secondary", label);
    const description = makeElement("dd", "mb-2", value);
    breakdown.append(term, description);
  }
  body.append(breakdown);
  const button = makeElement("button", `btn ${serviceId ? "btn-outline-warning" : "btn-primary"} w-100`,
    serviceId ? "Elegir para sustitución" : "Asignar");
  button.type = "button";
  button.addEventListener("click", async () => {
    if (serviceId) {
      document.getElementById("replacement-choice").value = String(index);
      return;
    }
    button.disabled = true;
    try {
      const response = await apiRequest(`/api/operaciones/solicitudes/${currentRequestId}/asignar`, {
        method: "POST",
        body: JSON.stringify({
          vehiculo_id: alternative.vehiculo_id,
          chofer_id: alternative.chofer_id,
        }),
      });
      substitutionForm.elements.servicio_id.value = response.id;
      serviceActions.querySelector("[data-service-id]").value = response.id;
      serviceActions.hidden = false;
      substitutionForm.hidden = false;
      renderAlternatives(currentAlternatives, response.id);
      notify(`Asignación creada: servicio #${response.id}.`);
    } catch (error) {
      notify(error.message, "danger");
      button.disabled = false;
    }
  });
  body.append(button);
  card.append(body);
  return card;
}

function renderAlternatives(items, serviceId = null) {
  alternativesList.replaceChildren();
  if (!items.length) {
    alternativesList.append(makeElement("p", "rf-text-muted", "No se encontraron combinaciones elegibles."));
    return;
  }
  items.forEach((item, index) => {
    alternativesList.append(renderAlternative(item, index, serviceId));
  });
  const select = document.getElementById("replacement-choice");
  if (serviceId) {
    select.replaceChildren(new Option("Selecciona combinación", ""));
    items.forEach((item, index) => {
      const option = new Option(
        `Vehículo #${item.vehiculo_id} · Chofer #${item.chofer_id} · Bs ${Number(item.costo_estimado).toFixed(2)}`,
        index,
      );
      select.add(option);
    });
  }
}

async function loadAlternatives(requestId) {
  currentRequestId = requestId;
  substitutionForm.hidden = true;
  alternativesPanel.hidden = false;
  alternativesList.replaceChildren(makeElement("p", "rf-text-muted", "Calculando disponibilidad y costos…"));
  try {
    currentAlternatives = await apiRequest(
      `/api/operaciones/solicitudes/${requestId}/alternativas`,
      { method: "POST", body: JSON.stringify({}) },
    );
    renderAlternatives(currentAlternatives);
  } catch (error) {
    alternativesList.replaceChildren(makeElement("p", "text-danger", error.message));
  }
}

requestForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!requestForm.reportValidity()) return;
  const button = requestForm.querySelector('[type="submit"]');
  const values = new FormData(requestForm);
  const payload = {
    cliente_nombre: values.get("cliente_nombre").trim(),
    cliente_telefono: values.get("cliente_telefono").trim(),
    hotel_hospedaje_nombre: values.get("hotel_hospedaje_nombre").trim(),
    hotel_direccion_texto: values.get("hotel_direccion_texto").trim(),
    hotel_latitud: Number(values.get("hotel_latitud")),
    hotel_longitud: Number(values.get("hotel_longitud")),
    paquete_id: Number(values.get("paquete_id")),
    fecha_hora_salida: new Date(values.get("fecha_hora_salida")).toISOString(),
    fecha_hora_retorno: new Date(values.get("fecha_hora_retorno")).toISOString(),
    cantidad_pasajeros: Number(values.get("cantidad_pasajeros")),
    personas_derecho_viatico: Number(values.get("personas_derecho_viatico")),
    confirmar_limite: false,
    paradas: [...stopList.children].map(row => ({
      nombre: row.querySelector('[name="nombre"]').value.trim(),
      direccion: row.querySelector('[name="direccion"]').value.trim(),
      latitud: Number(row.querySelector('[name="latitud"]').value),
      longitud: Number(row.querySelector('[name="longitud"]').value),
    })),
  };
  setBusy(button, true, "Guardando…");
  try {
    let result = await postJson("/api/operaciones/solicitudes", payload);
    if (result.response.status === 409 && result.result.confirmacion_requerida) {
      const confirmed = window.confirm(result.result.error);
      if (!confirmed) return;
      payload.confirmar_limite = true;
      result = await postJson("/api/operaciones/solicitudes", payload);
    }
    if (!result.response.ok) {
      throw new Error(result.result.error?.message || result.result.error || "No se pudo crear la solicitud.");
    }
    requestForm.reset();
    stopList.replaceChildren();
    notify(`Solicitud #${result.result.id} creada.`);
    await loadRequests();
    await loadAlternatives(result.result.id);
  } catch (error) {
    status.textContent = error.message;
    status.className = "alert alert-danger";
  } finally {
    setBusy(button, false);
  }
});

substitutionForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!substitutionForm.reportValidity()) return;
  const index = Number(substitutionForm.elements.combinacion.value);
  const chosen = currentAlternatives[index];
  if (!chosen) {
    notify("Selecciona una combinación elegible.", "danger");
    return;
  }
  const button = substitutionForm.querySelector('[type="submit"]');
  setBusy(button, true, "Sustituyendo…");
  try {
    await apiRequest(`/api/operaciones/servicios/${substitutionForm.elements.servicio_id.value}/sustituir`, {
      method: "POST",
      body: JSON.stringify({
        vehiculo_id: chosen.vehiculo_id,
        chofer_id: chosen.chofer_id,
        motivo_sustitucion: substitutionForm.elements.motivo_sustitucion.value.trim(),
      }),
    });
    notify("Sustitución registrada con motivo para auditoría.");
    substitutionForm.reset();
    substitutionForm.hidden = true;
  } catch (error) {
    notify(error.message, "danger");
  } finally {
    setBusy(button, false, "Sustituyendo…");
  }
});

document.querySelector("[data-refresh-requests]").addEventListener("click", () => {
  loadRequests().catch(error => notify(error.message, "danger"));
});

document.querySelector("[data-add-stop]").addEventListener("click", addStopField);

document.querySelector("[data-optimize-service]").addEventListener("click", async event => {
  const serviceId = serviceActions.querySelector("[data-service-id]").value;
  const result = serviceActions.querySelector("[data-service-result]");
  const button = event.currentTarget;
  setBusy(button, true, "Optimizando…");
  try {
    const route = await apiRequest(`/api/operaciones/servicios/${serviceId}/optimizar-ruta`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    result.textContent = `Orden optimizado · ${route.distancia_total_km.toFixed(2)} km · ${route.duracion_min.toFixed(1)} min`;
  } catch (error) {
    result.textContent = error.message;
  } finally {
    setBusy(button, false, "Optimizando…");
  }
});

document.querySelector("[data-whatsapp-service]").addEventListener("click", async () => {
  const serviceId = serviceActions.querySelector("[data-service-id]").value;
  try {
    const result = await apiRequest(`/api/reportes/servicios/${serviceId}/whatsapp`);
    if (!result.url_whatsapp) {
      await navigator.clipboard.writeText(result.mensaje);
      notify("No hay teléfono de cliente; el itinerario se copió para compartir manualmente.");
      return;
    }
    window.open(result.url_whatsapp, "_blank", "noopener,noreferrer");
  } catch (error) {
    notify(error.message, "danger");
  }
});

Promise.all([loadPackages(), loadRequests()])
  .then(() => {
    status.textContent = "Catálogo y solicitudes cargados. Los límites de recojo son aproximados y no oficiales.";
    status.className = "alert alert-info";
  })
  .catch(error => {
    status.textContent = error.message;
    status.className = "alert alert-danger";
  });
