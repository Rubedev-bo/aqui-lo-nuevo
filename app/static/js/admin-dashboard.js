import { apiRequest, makeElement } from "./api.js";

const errorPanel = document.querySelector("[data-error]");
const alertList = document.querySelector("[data-dashboard-alerts]");
const loading = document.querySelector("[data-loading]");

function alertRow(record, name) {
  const row = makeElement("article", "rf-alert-row");
  const expired = record.estado === "Vencido";

  const mainIcon = makeElement("i", "bi bi-person-vcard rf-alert-mark");
  const statusIcon = makeElement(
    "i",
    `bi ${expired ? "bi-exclamation-circle-fill text-danger" : "bi-clock-history text-warning"}`
  );

  row.append(mainIcon, statusIcon);

  const copy = makeElement("div");
  copy.append(
    makeElement("strong", "", `${record.tipo} · ${name}`),
    makeElement("small", "", `${expired ? "Vencido" : "Vence"} ${record.vence}`),
  );
  row.append(copy);
  return row;
}

// function alertRow(record, name) {
//   const row = makeElement("article", "rf-alert-row");
//   const expired = record.estado === "Vencido";
//   row.append(makeElement("i", `bi bi-person-vcard rf-alert-mark${expired ? " is-danger" : ""}`, expired ? "!" : "◷"));
//   const copy = makeElement("div");
//   copy.append(
//     makeElement("strong", "", `${record.tipo} · ${name}`),
//     makeElement("small", "", `${expired ? "Vencido" : "Vence"} ${record.vence}`),
//   );
//   row.append(copy);
//   return row;
// }

async function load() {
  loading.hidden = false;
  errorPanel.classList.add("d-none");
  try {
    const [vehicles, drivers, alerts, users] = await Promise.all([
      apiRequest("/api/flota/vehiculos"),
      apiRequest("/api/flota/choferes"),
      apiRequest("/api/flota/documentacion/alertas"),
      apiRequest("/api/admin/usuarios"),
    ]);
    document.querySelector('[data-kpi="vehicles"]').textContent = String(vehicles.length);
    document.querySelector('[data-kpi="drivers"]').textContent = String(drivers.filter(driver => driver.activo).length);
    document.querySelector('[data-kpi="documents"]').textContent = String(alerts.vehiculos.length + alerts.choferes.length);
    document.querySelector('[data-kpi="users"]').textContent = String(users.length);
    const vehicleNames = new Map(vehicles.map(vehicle => [vehicle.id, vehicle.placa]));
    const driverNames = new Map(drivers.map(driver => [driver.id, driver.nombre]));
    const rows = [
      ...alerts.vehiculos.map(item => alertRow(item, vehicleNames.get(item.vehiculo_id) || "Vehículo")),
      ...alerts.choferes.map(item => alertRow(item, driverNames.get(item.chofer_id) || "Chofer")),
    ].slice(0, 5);
    alertList.replaceChildren(...(rows.length ? rows : [makeElement("p", "rf-text-muted mb-0", "No hay documentos próximos a vencer.")]));
    loading.hidden = true;
  } catch (error) {
    loading.hidden = true;
    errorPanel.classList.remove("d-none");
    errorPanel.textContent = `No se pudo cargar el resumen: ${error.message} `;
    const retry = makeElement("button", "btn btn-sm btn-outline-danger", "Reintentar");
    retry.type = "button";
    retry.addEventListener("click", load);
    errorPanel.append(retry);
  }
}

const date = new Intl.DateTimeFormat("es-BO", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "America/La_Paz",
}).format(new Date());
document.querySelector("[data-local-date]").textContent = `· ${date}`;
document.querySelector("[data-retry]")?.addEventListener("click", load);
load();
