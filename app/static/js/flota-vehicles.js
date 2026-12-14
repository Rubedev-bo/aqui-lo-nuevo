import { apiRequest, makeCell, makeElement, notify, setBusy } from "./api.js";

const pageSize = 10;
const state = { vehicles: [], alerts: [], page: 1, sort: "placa", ascending: true };
const tableBody = document.querySelector("[data-table-body]");
const mobileList = document.querySelector("[data-mobile-list]");
const skeleton = document.querySelector("[data-skeleton]");
const emptyState = document.querySelector("[data-empty]");
const errorPanel = document.querySelector("[data-error]");
const loading = document.querySelector("[data-loading]");
const form = document.getElementById("vehicle-form");
const modal = document.getElementById("vehicle-modal");
const docsForm = document.getElementById("vehicle-doc-form");
const docsModal = document.getElementById("vehicle-docs-modal");

function documentAlert(vehicleId) {
  return state.alerts
    .filter(item => item.vehiculo_id === vehicleId)
    .sort((a, b) => a.vence.localeCompare(b.vence))[0];
}

function vehicleStatus(vehicle) {
  const alert = documentAlert(vehicle.id);
  if (alert?.estado === "Vencido") return { label: "Documento vencido", tone: "danger" };
  if (alert) return { label: "Documento por vencer", tone: "warning" };
  return vehicle.operativo
    ? { label: "Operativo", tone: "ok" }
    : { label: "Fuera de servicio", tone: "danger" };
}

function statusBadge(vehicle) {
  const { label, tone } = vehicleStatus(vehicle);
  const badge = makeElement("span", `rf-badge-semaforo rf-semaforo--${tone}`);
  const icon = makeElement("span", "", tone === "ok" ? "●" : tone === "warning" ? "▲" : "●");
  icon.setAttribute("aria-hidden", "true");
  badge.append(icon, document.createTextNode(` ${label}`));
  return badge;
}

function actionButton(label, action, id, style = "outline-primary") {
  const button = makeElement("button", `btn btn-sm btn-${style}`, label);
  button.type = "button";
  button.dataset[action] = String(id);
  button.setAttribute("aria-label", `${label} vehículo ${id}`);
  return button;
}

function matchesSearch(vehicle, search, filter) {
  const text = `${vehicle.placa} ${vehicle.marca || ""} ${vehicle.tipo}`.toLowerCase();
  const status = vehicleStatus(vehicle);
  const statusMatches = !filter
    || (filter === "operativo" && vehicle.operativo && status.tone === "ok")
    || (filter === "fuera" && !vehicle.operativo)
    || (filter === "alerta" && status.tone !== "ok");
  return text.includes(search) && statusMatches;
}

function currentRows() {
  const search = document.getElementById("vehicle-search").value.trim().toLowerCase();
  const filter = document.getElementById("vehicle-status-filter").value;
  const rows = state.vehicles.filter(item => matchesSearch(item, search, filter));
  rows.sort((a, b) => {
    const left = state.sort === "operativo" ? Number(a.operativo) : String(a[state.sort] ?? "");
    const right = state.sort === "operativo" ? Number(b.operativo) : String(b[state.sort] ?? "");
    const comparison = typeof left === "number" ? left - right : left.localeCompare(right, "es");
    return state.ascending ? comparison : -comparison;
  });
  return rows;
}

function makeVehicleCard(vehicle) {
  const card = makeElement("article", "rf-card rf-mobile-card");
  const head = makeElement("div", "rf-mobile-card-head");
  const titleWrap = makeElement("div");
  const plate = makeElement("h2", "rf-mobile-card-title");
  const plateBadge = makeElement("span", "rf-badge-placa", vehicle.placa);
  plate.append(plateBadge);
  titleWrap.append(
    plate,
    makeElement("p", "rf-text-muted mb-0 mt-2", [vehicle.marca, vehicle.tipo].filter(Boolean).join(" · ")),
  );
  head.append(titleWrap, statusBadge(vehicle));
  const meta = makeElement("div", "rf-mobile-card-meta");
  for (const [label, value] of [
    ["Capacidad", `${vehicle.capacidad} pasajeros`],
    ["Rendimiento", `${Number(vehicle.rendimiento_km_l).toFixed(1)} km/L`],
    ["Combustible", vehicle.combustible],
    ["Base", vehicle.base_longitud == null ? "No definida" : `${vehicle.base_longitud}, ${vehicle.base_latitud}`],
  ]) {
    const item = makeElement("div");
    item.append(makeElement("span", "", label), makeElement("strong", "", value));
    meta.append(item);
  }
  card.append(head, meta);
  const actions = makeElement("div", "rf-mobile-card-actions");
  actions.append(actionButton("Documentos", "vehicleDocs", vehicle.id, "outline-secondary"));
  if (form) actions.append(actionButton("Editar", "editVehicle", vehicle.id), actionButton("Desactivar", "disableVehicle", vehicle.id, "outline-danger"));
  card.append(actions);
  return card;
}

function makeVehicleRow(vehicle) {
  const row = document.createElement("tr");
  const plateCell = makeCell("");
  const plate = makeElement("span", "rf-badge-placa", vehicle.placa);
  const type = makeElement(
    "small",
    "d-block text-body-secondary mt-1",
    [vehicle.marca, vehicle.tipo].filter(Boolean).join(" · "),
  );
  plateCell.append(plate, type);
  row.append(
    plateCell,
    makeCell(`${vehicle.capacidad} pasajeros`),
    makeCell(`${Number(vehicle.rendimiento_km_l).toFixed(1)} km/L`),
    makeCell(vehicle.combustible),
  );
  const statusCell = makeCell("");
  statusCell.append(statusBadge(vehicle));
  row.append(statusCell);
  const actionCell = makeCell("", "text-end");
  actionCell.append(actionButton("Documentos", "vehicleDocs", vehicle.id, "outline-secondary"), document.createTextNode(" "));
  if (form) {
    actionCell.append(actionButton("Editar", "editVehicle", vehicle.id), document.createTextNode(" "), actionButton("Desactivar", "disableVehicle", vehicle.id, "outline-danger"));
  }
  row.append(actionCell);
  return row;
}

function renderDocuments(documents) {
  const list = document.querySelector("[data-vehicle-doc-list]");
  if (!documents.length) {
    list.replaceChildren(makeElement("p", "rf-text-muted mb-0", "No hay documentos registrados para esta unidad."));
    return;
  }
  list.replaceChildren(...documents.map(document => {
    const row = makeElement("div", "rf-parameter-row");
    const copy = makeElement("div");
    copy.append(makeElement("strong", "", document.tipo), makeElement("small", "", `Vence ${document.vence}`));
    const days = Math.ceil((new Date(`${document.vence}T00:00:00`).getTime() - new Date().setHours(0, 0, 0, 0)) / 86400000);
    const status = days < 0
      ? { text: "Vencido", tone: "danger" }
      : days <= 30
        ? { text: "Por vencer", tone: "warning" }
        : { text: "Vigente", tone: "ok" };
    const badge = makeElement("span", `rf-badge-semaforo rf-semaforo--${status.tone}`, status.text);
    row.append(copy, badge);
    return row;
  }));
}

async function openDocuments(vehicle) {
  document.getElementById("vehicle-docs-title").textContent = `Documentos · ${vehicle.placa}`;
  if (docsForm) docsForm.elements.vehiculo_id.value = vehicle.id;
  document.querySelector("[data-vehicle-doc-error]")?.classList.add("d-none");
  document.querySelector("[data-vehicle-doc-list]").replaceChildren(makeElement("div", "rf-inline-skeleton"));
  bootstrap.Modal.getOrCreateInstance(docsModal).show();
  try {
    const documents = await apiRequest(`/api/flota/vehiculos/${vehicle.id}/documentacion`);
    renderDocuments(documents);
  } catch (error) {
    const panel = document.querySelector("[data-vehicle-doc-error]");
    panel.textContent = error.message;
    panel.classList.remove("d-none");
    document.querySelector("[data-vehicle-doc-list]").replaceChildren();
  }
}

function render() {
  const rows = currentRows();
  if (mobileList) {
    mobileList.replaceChildren(...rows.map(makeVehicleCard));
    mobileList.hidden = rows.length === 0;
  }
  if (tableBody) {
    const pages = Math.max(1, Math.ceil(rows.length / pageSize));
    state.page = Math.min(state.page, pages);
    const visible = rows.slice((state.page - 1) * pageSize, state.page * pageSize);
    tableBody.replaceChildren(...visible.map(makeVehicleRow));
    const summary = document.querySelector("[data-page-summary]");
    if (summary) {
      const start = rows.length ? (state.page - 1) * pageSize + 1 : 0;
      summary.textContent = `${start}–${Math.min(state.page * pageSize, rows.length)} de ${rows.length} vehículos`;
    }
    const previous = document.querySelector("[data-page-prev]");
    const next = document.querySelector("[data-page-next]");
    if (previous) previous.disabled = state.page <= 1;
    if (next) next.disabled = state.page >= pages;
  }
  if (emptyState) emptyState.hidden = rows.length !== 0;
}

async function load() {
  if (loading) {
    loading.hidden = false;
    loading.textContent = "Cargando vehículos…";
  }
  skeleton?.classList.remove("d-none");
  if (errorPanel) errorPanel.classList.add("d-none");
  try {
    const [vehicles, alerts] = await Promise.all([
      apiRequest("/api/flota/vehiculos"),
      apiRequest("/api/flota/documentacion/alertas"),
    ]);
    state.vehicles = vehicles;
    state.alerts = alerts.vehiculos || [];
    if (skeleton) skeleton.classList.add("d-none");
    if (loading) loading.hidden = true;
    render();
  } catch (error) {
    if (skeleton) skeleton.classList.add("d-none");
    if (loading) loading.hidden = true;
    if (errorPanel) {
      errorPanel.classList.remove("d-none");
      const message = errorPanel.querySelector("[data-error-message]");
      if (message) message.textContent = ` ${error.message}`;
    }
  }
}

function formPayload() {
  const values = new FormData(form);
  const payload = {
    placa: values.get("placa").trim().toUpperCase(),
    marca: values.get("marca").trim(),
    tipo: values.get("tipo").trim(),
    capacidad: Number(values.get("capacidad")),
    rendimiento_km_l: Number(values.get("rendimiento_km_l")),
    combustible: values.get("combustible"),
    operativo: values.get("operativo") === "true",
  };
  for (const key of ["base_latitud", "base_longitud"]) {
    payload[key] = values.get(key) === "" ? null : Number(values.get(key));
  }
  return payload;
}

function openForEdit(vehicle) {
  form.elements.id.value = vehicle.id;
  form.elements.placa.value = vehicle.placa;
  form.elements.marca.value = vehicle.marca || "";
  form.elements.tipo.value = vehicle.tipo;
  form.elements.capacidad.value = vehicle.capacidad;
  form.elements.rendimiento_km_l.value = vehicle.rendimiento_km_l;
  form.elements.combustible.value = vehicle.combustible;
  form.elements.operativo.value = String(vehicle.operativo);
  form.elements.base_latitud.value = vehicle.base_latitud ?? "";
  form.elements.base_longitud.value = vehicle.base_longitud ?? "";
  document.getElementById("vehicle-modal-title").textContent = "Editar vehículo";
  bootstrap.Modal.getOrCreateInstance(modal).show();
}

document.querySelector("[data-refresh]")?.addEventListener("click", load);
document.querySelector("[data-retry]")?.addEventListener("click", load);
document.getElementById("vehicle-search")?.addEventListener("input", () => { state.page = 1; render(); });
document.getElementById("vehicle-status-filter")?.addEventListener("change", () => { state.page = 1; render(); });
document.querySelectorAll("[data-sort]").forEach(button => button.addEventListener("click", () => {
  state.ascending = state.sort === button.dataset.sort ? !state.ascending : true;
  state.sort = button.dataset.sort;
  render();
}));
document.querySelector("[data-page-prev]")?.addEventListener("click", () => { state.page -= 1; render(); });
document.querySelector("[data-page-next]")?.addEventListener("click", () => { state.page += 1; render(); });

document.addEventListener("click", async event => {
  const edit = event.target.closest("[data-edit-vehicle]");
  const disable = event.target.closest("[data-disable-vehicle]");
  const docs = event.target.closest("[data-vehicle-docs]");
  if (docs) {
    const vehicle = state.vehicles.find(item => item.id === Number(docs.dataset.vehicleDocs));
    if (vehicle) await openDocuments(vehicle);
  } else if (edit) {
    const vehicle = state.vehicles.find(item => item.id === Number(edit.dataset.editVehicle));
    if (vehicle) openForEdit(vehicle);
  } else if (disable && window.confirm("¿Desactivar este vehículo?")) {
    try {
      await apiRequest(`/api/flota/vehiculos/${disable.dataset.disableVehicle}`, { method: "DELETE" });
      notify("Vehículo desactivado.");
      await load();
    } catch (error) {
      notify(error.message, "danger");
    }
  }
});

form?.addEventListener("submit", async event => {
  event.preventDefault();
  if (!form.checkValidity()) {
    form.classList.add("was-validated");
    return;
  }
  const button = form.querySelector('[type="submit"]');
  const error = form.querySelector("[data-form-error]");
  setBusy(button, true);
  error.classList.add("d-none");
  try {
    const id = form.elements.id.value;
    await apiRequest(id ? `/api/flota/vehiculos/${id}` : "/api/flota/vehiculos", {
      method: id ? "PATCH" : "POST",
      body: JSON.stringify(formPayload()),
    });
    bootstrap.Modal.getOrCreateInstance(modal).hide();
    form.reset();
    form.elements.id.value = "";
    form.classList.remove("was-validated");
    document.getElementById("vehicle-modal-title").textContent = "Añadir vehículo";
    notify(id ? "Vehículo actualizado." : "Vehículo registrado.");
    await load();
  } catch (requestError) {
    error.textContent = requestError.message;
    error.classList.remove("d-none");
  } finally {
    setBusy(button, false, "Guardando…");
  }
});

docsForm?.addEventListener("submit", async event => {
  event.preventDefault();
  if (!docsForm.reportValidity()) return;
  const button = docsForm.querySelector('[type="submit"]');
  const payload = {
    tipo: docsForm.elements.tipo.value.trim(),
    vence: docsForm.elements.vence.value,
  };
  const vehicleId = docsForm.elements.vehiculo_id.value;
  setBusy(button, true, "Añadiendo…");
  try {
    await apiRequest(`/api/flota/vehiculos/${vehicleId}/documentacion`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    docsForm.reset();
    notify("Documento añadido.");
    await load();
    const vehicle = state.vehicles.find(item => item.id === Number(vehicleId));
    if (vehicle) await openDocuments(vehicle);
  } catch (error) {
    const panel = document.querySelector("[data-vehicle-doc-error]");
    panel.textContent = error.message;
    panel.classList.remove("d-none");
  } finally {
    setBusy(button, false, "Añadiendo…");
  }
});

modal?.addEventListener("hidden.bs.modal", () => {
  form.reset();
  form.elements.id.value = "";
  form.classList.remove("was-validated");
});

load();
