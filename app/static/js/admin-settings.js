import { apiRequest, makeElement, notify, setBusy } from "./api.js";

const parameterList = document.querySelector("[data-parameters]");
const fuelList = document.querySelector("[data-fuel-prices]");
const errorPanel = document.querySelector("[data-error]");
const loading = document.querySelector("[data-loading]");
const parameterForm = document.getElementById("parameter-form");
const fuelForm = document.getElementById("fuel-form");
const agencyForm = document.getElementById("agency-form");
const agencyMap = L.map("agency-map").setView([-16.5, -68.1193], 12);
const agencyMarker = L.marker([-16.5, -68.1193], { draggable: true }).addTo(agencyMap);

let geocodeController = null;
let geocodeTimeoutId = null;
let geocodeRequestId = 0;
let lastGeocodeStartedAt = 0;

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(agencyMap);

async function reverseGeocodeAddress(latitude, longitude) {
  const addressInput = agencyForm.elements.direccion_base_agencia;
  if (!addressInput) return;

  const requestId = ++geocodeRequestId;
  if (geocodeTimeoutId) window.clearTimeout(geocodeTimeoutId);
  if (geocodeController) geocodeController.abort();
  const controller = new AbortController();
  geocodeController = controller;
  let timedOut = false;
  addressInput.value = "";
  addressInput.placeholder = "Obteniendo dirección…";
  addressInput.setAttribute("aria-busy", "true");

  try {
    const requestDelay = Math.max(0, 1000 - (Date.now() - lastGeocodeStartedAt));
    if (requestDelay) {
      await new Promise(resolve => window.setTimeout(resolve, requestDelay));
    }
    if (requestId !== geocodeRequestId) return;
    lastGeocodeStartedAt = Date.now();
    geocodeTimeoutId = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 6500);

    const query = new URLSearchParams({ lat: String(latitude), lon: String(longitude) });
    const response = await fetch(`/api/admin/geo/reverse?${query}`, {
      credentials: "same-origin",
      signal: controller.signal,
      headers: { Accept: "application/json" },
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data && data.error || "No se pudo consultar la dirección.");
    }
    if (requestId !== geocodeRequestId) return;
    const address = data && typeof data.direccion === "string" ? data.direccion.trim() : "";
    if (!address) {
      notify("No se encontró una dirección para este punto; puedes ingresarla manualmente.", "warning");
      return;
    }
    const maxLength = addressInput.maxLength > 0 ? addressInput.maxLength : 250;
    addressInput.value = address.slice(0, maxLength);
  } catch (error) {
    if (requestId !== geocodeRequestId || (error.name === "AbortError" && !timedOut)) return;
    console.warn("Reverse geocode falló:", error);
    const message = timedOut
      ? "La consulta de dirección agotó el tiempo; puedes ingresarla manualmente."
      : error.message || "No se pudo consultar la dirección; puedes ingresarla manualmente.";
    notify(message, "warning");
  } finally {
    if (requestId === geocodeRequestId) {
      if (geocodeTimeoutId) window.clearTimeout(geocodeTimeoutId);
      geocodeTimeoutId = null;
      geocodeController = null;
      addressInput.placeholder = "";
      addressInput.removeAttribute("aria-busy");
    }
  }
}

function setAgencyCoordinates(latitude, longitude, { reverseGeocode = true } = {}) {
  agencyForm.elements.latitud.value = latitude.toFixed(7);
  agencyForm.elements.longitud.value = longitude.toFixed(7);
  agencyMarker.setLatLng([latitude, longitude]);
  agencyMap.setView([latitude, longitude], Math.max(agencyMap.getZoom(), 14));

  if (reverseGeocode) {
    reverseGeocodeAddress(latitude, longitude);
  }
}

agencyMap.on("click", event => setAgencyCoordinates(event.latlng.lat, event.latlng.lng));
agencyMarker.on("dragend", event => {
  const { lat, lng } = event.target.getLatLng();
  setAgencyCoordinates(lat, lng);
});

function parameterRow(parameter) {
  const row = makeElement("div", "rf-parameter-row");
  const label = makeElement("div");
  label.append(
    makeElement("strong", "", parameter.clave.replaceAll("_", " ")),
    makeElement("small", "", parameter.clave),
  );
  const value = makeElement("div", "rf-parameter-value", `Bs ${Number(parameter.valor).toFixed(2)}`);
  const actions = makeElement("div", "d-flex align-items-center gap-2");
  const update = makeElement("button", "btn btn-sm btn-outline-primary", "Editar");
  update.type = "button";
  update.dataset.updateParameter = parameter.clave;
  update.dataset.value = String(parameter.valor);
  const remove = makeElement("button", "btn btn-sm btn-outline-danger", "Eliminar");
  remove.type = "button";
  remove.dataset.deleteParameter = parameter.clave;
  remove.setAttribute("aria-label", `Eliminar parámetro ${parameter.clave}`);
  actions.append(value, update, remove);
  row.append(label, actions);
  return row;
}

function fuelRow(item) {
  const row = makeElement("div", "rf-parameter-row");
  const label = makeElement("div");
  label.append(
    makeElement("strong", "", item.combustible),
    makeElement("small", "", `Vigente desde ${item.vigente_desde}`),
  );
  row.append(label, makeElement("span", "rf-parameter-value", `Bs ${Number(item.precio).toFixed(2)}/L`));
  return row;
}

async function load() {
  loading.hidden = false;
  errorPanel.classList.add("d-none");
  try {
    const [parameters, prices, agency] = await Promise.all([
      apiRequest("/api/admin/parametros"),
      apiRequest("/api/admin/combustibles"),
      apiRequest("/api/admin/empresa/base"),
    ]);
    parameterList.replaceChildren(...(parameters.length ? parameters.map(parameterRow) : [makeElement("p", "rf-text-muted", "Aún no hay parámetros configurados.")]));
    fuelList.replaceChildren(...(prices.length ? prices.map(fuelRow) : [makeElement("p", "rf-text-muted", "No hay precios registrados.")]));
    agencyForm.elements.direccion_base_agencia.value = agency.direccion_base_agencia || "";
    agencyForm.elements.nombre_base_agencia.value = agency.nombre_base_agencia || "";
    agencyForm.elements.latitud.value = agency.latitud ?? "";
    agencyForm.elements.longitud.value = agency.longitud ?? "";
    if (agency.latitud !== null && agency.longitud !== null) {
      setAgencyCoordinates(agency.latitud, agency.longitud, { reverseGeocode: false });
    }
    loading.hidden = true;
  } catch (error) {
    loading.hidden = true;
    errorPanel.classList.remove("d-none");
    errorPanel.querySelector("[data-error-message]").textContent = ` ${error.message}`;
  }
}

parameterForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!parameterForm.reportValidity()) return;
  const button = parameterForm.querySelector('[type="submit"]');
  const key = parameterForm.elements.clave.value.trim();
  const value = Number(parameterForm.elements.valor.value);
  setBusy(button, true);
  try {
    await apiRequest(`/api/admin/parametros/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ valor: value }),
    });
    parameterForm.reset();
    notify("Parámetro guardado.");
    await load();
  } catch (error) {
    notify(error.message, "danger");
  } finally {
    setBusy(button, false);
  }
});

fuelForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!fuelForm.reportValidity()) return;
  const button = fuelForm.querySelector('[type="submit"]');
  const payload = {
    combustible: fuelForm.elements.combustible.value,
    precio: Number(fuelForm.elements.precio.value),
    vigente_desde: fuelForm.elements.vigente_desde.value,
  };
  setBusy(button, true, "Registrando…");
  try {
    await apiRequest("/api/admin/combustibles", { method: "POST", body: JSON.stringify(payload) });
    fuelForm.reset();
    notify("Precio de combustible registrado.");
    await load();
  } catch (error) {
    notify(error.message, "danger");
  } finally {
    setBusy(button, false, "Registrando…");
  }
});

agencyForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!agencyForm.reportValidity()) return;
  const button = agencyForm.querySelector('[type="submit"]');
  const payload = {
    direccion_base_agencia: agencyForm.elements.direccion_base_agencia.value.trim(),
    nombre_base_agencia: agencyForm.elements.nombre_base_agencia.value.trim(),
    latitud: Number(agencyForm.elements.latitud.value),
    longitud: Number(agencyForm.elements.longitud.value),
  };
  setBusy(button, true, "Actualizando…");
  try {
    await apiRequest("/api/admin/empresa/base", { method: "PUT", body: JSON.stringify(payload) });
    notify("Base de la agencia actualizada.");
  } catch (error) {
    notify(error.message, "danger");
  } finally {
    setBusy(button, false, "Actualizando…");
  }
});

document.querySelector("[data-agency-location]")?.addEventListener("click", () => {
  if (!navigator.geolocation) {
    notify("Este dispositivo no ofrece geolocalización.", "danger");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    position => setAgencyCoordinates(position.coords.latitude, position.coords.longitude),
    error => notify(`No se pudo obtener la ubicación: ${error.message}`, "danger"),
    { enableHighAccuracy: true, timeout: 10000 },
  );
});

document.addEventListener("click", async event => {
  const update = event.target.closest("[data-update-parameter]");
  const remove = event.target.closest("[data-delete-parameter]");
  if (update) {
    const next = window.prompt(`Nuevo valor para ${update.dataset.updateParameter}`, update.dataset.value);
    if (next === null) return;
    const value = Number(next);
    if (!Number.isFinite(value) || value < 0) {
      notify("Ingresa un monto válido mayor o igual a cero.", "danger");
      return;
    }
    try {
      await apiRequest(`/api/admin/parametros/${encodeURIComponent(update.dataset.updateParameter)}`, {
        method: "PUT",
        body: JSON.stringify({ valor: value }),
      });
      notify("Parámetro actualizado.");
      await load();
    } catch (error) {
      notify(error.message, "danger");
    }
  } else if (remove && window.confirm(`¿Eliminar el parámetro ${remove.dataset.deleteParameter}?`)) {
    try {
      await apiRequest(`/api/admin/parametros/${encodeURIComponent(remove.dataset.deleteParameter)}`, { method: "DELETE" });
      notify("Parámetro eliminado.");
      await load();
    } catch (error) {
      notify(error.message, "danger");
    }
  }
});

document.querySelector("[data-retry]")?.addEventListener("click", load);
load();



































































































































// import { apiRequest, makeElement, notify, setBusy } from "./api.js";

// const parameterList = document.querySelector("[data-parameters]");
// const fuelList = document.querySelector("[data-fuel-prices]");
// const errorPanel = document.querySelector("[data-error]");
// const loading = document.querySelector("[data-loading]");
// const parameterForm = document.getElementById("parameter-form");
// const fuelForm = document.getElementById("fuel-form");
// const agencyForm = document.getElementById("agency-form");
// const agencyMap = L.map("agency-map").setView([-16.5, -68.1193], 12);
// const agencyMarker = L.marker([-16.5, -68.1193], { draggable: true }).addTo(agencyMap);

// L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
//   maxZoom: 19,
//   attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
// }).addTo(agencyMap);





// let geocodeController = null;

// async function reverseGeocodeAddress(latitude, longitude) {
//   const addressInput = agencyForm.elements.direccion_base_agencia;
//   if (!addressInput) return;

//   if (geocodeController) geocodeController.abort();
//   geocodeController = new AbortController();

//   const previousValue = addressInput.value;
//   addressInput.placeholder = "Obteniendo dirección…";

//   try {
//     const url = new URL("https://nominatim.openstreetmap.org/reverse");
//     url.searchParams.set("format", "jsonv2");
//     url.searchParams.set("lat", String(latitude));
//     url.searchParams.set("lon", String(longitude));
//     url.searchParams.set("addressdetails", "1");

//     const response = await fetch(url, {
//       signal: geocodeController.signal,
//       headers: { "Accept-Language": "es" },
//     });
//     if (!response.ok) throw new Error("Error al consultar dirección");

//     const data = await response.json();
//     if (data.display_name) {
//       addressInput.value = data.display_name.slice(0, 250); // respeta maxlength="250"
//     }
//   } catch (error) {
//     if (error.name === "AbortError") return;
//     addressInput.value = previousValue;
//   } finally {
//     addressInput.placeholder = "";
//   }
// }

// function setAgencyCoordinates(latitude, longitude, { reverseGeocode = true } = {}) {
//   agencyForm.elements.latitud.value = latitude.toFixed(7);
//   agencyForm.elements.longitud.value = longitude.toFixed(7);
//   agencyMarker.setLatLng([latitude, longitude]);
//   agencyMap.setView([latitude, longitude], Math.max(agencyMap.getZoom(), 14));

//   if (reverseGeocode) {
//     reverseGeocodeAddress(latitude, longitude);
//   }
// }

// agencyMap.on("click", event => setAgencyCoordinates(event.latlng.lat, event.latlng.lng));
// agencyMarker.on("dragend", event => {
//   const { lat, lng } = event.target.getLatLng();
//   setAgencyCoordinates(lat, lng);
// });








// // function setAgencyCoordinates(latitude, longitude) {
// //   agencyForm.elements.latitud.value = latitude.toFixed(7);
// //   agencyForm.elements.longitud.value = longitude.toFixed(7);
// //   agencyMarker.setLatLng([latitude, longitude]);
// //   agencyMap.setView([latitude, longitude], Math.max(agencyMap.getZoom(), 14));
// // }

// agencyMap.on("click", event => setAgencyCoordinates(event.latlng.lat, event.latlng.lng));
// agencyMarker.on("dragend", event => {
//   const { lat, lng } = event.target.getLatLng();
//   setAgencyCoordinates(lat, lng);
// });

// function parameterRow(parameter) {
//   const row = makeElement("div", "rf-parameter-row");
//   const label = makeElement("div");
//   label.append(
//     makeElement("strong", "", parameter.clave.replaceAll("_", " ")),
//     makeElement("small", "", parameter.clave),
//   );
//   const value = makeElement("div", "rf-parameter-value", `Bs ${Number(parameter.valor).toFixed(2)}`);
//   const actions = makeElement("div", "d-flex align-items-center gap-2");
//   const update = makeElement("button", "btn btn-sm btn-outline-primary", "Editar");
//   update.type = "button";
//   update.dataset.updateParameter = parameter.clave;
//   update.dataset.value = String(parameter.valor);
//   const remove = makeElement("button", "btn btn-sm btn-outline-danger", "Eliminar");
//   remove.type = "button";
//   remove.dataset.deleteParameter = parameter.clave;
//   remove.setAttribute("aria-label", `Eliminar parámetro ${parameter.clave}`);
//   actions.append(value, update, remove);
//   row.append(label, actions);
//   return row;
// }

// function fuelRow(item) {
//   const row = makeElement("div", "rf-parameter-row");
//   const label = makeElement("div");
//   label.append(
//     makeElement("strong", "", item.combustible),
//     makeElement("small", "", `Vigente desde ${item.vigente_desde}`),
//   );
//   row.append(label, makeElement("span", "rf-parameter-value", `Bs ${Number(item.precio).toFixed(2)}/L`));
//   return row;
// }

// async function load() {
//   loading.hidden = false;
//   errorPanel.classList.add("d-none");
//   try {
//     const [parameters, prices, agency] = await Promise.all([
//       apiRequest("/api/admin/parametros"),
//       apiRequest("/api/admin/combustibles"),
//       apiRequest("/api/admin/empresa/base"),
//     ]);
//     parameterList.replaceChildren(...(parameters.length ? parameters.map(parameterRow) : [makeElement("p", "rf-text-muted", "Aún no hay parámetros configurados.")]));
//     fuelList.replaceChildren(...(prices.length ? prices.map(fuelRow) : [makeElement("p", "rf-text-muted", "No hay precios registrados.")]));
//     agencyForm.elements.direccion_base_agencia.value = agency.direccion_base_agencia || "";
//     agencyForm.elements.nombre_base_agencia.value = agency.nombre_base_agencia || "";
//     agencyForm.elements.latitud.value = agency.latitud ?? "";
//     agencyForm.elements.longitud.value = agency.longitud ?? "";

//     if (agency.latitud !== null && agency.longitud !== null) {
//       setAgencyCoordinates(agency.latitud, agency.longitud, { reverseGeocode: false });
//     }
//     // if (agency.latitud !== null && agency.longitud !== null) {
//     //   setAgencyCoordinates(agency.latitud, agency.longitud);
//     // }
//     loading.hidden = true;
//   } catch (error) {
//     loading.hidden = true;
//     errorPanel.classList.remove("d-none");
//     errorPanel.querySelector("[data-error-message]").textContent = ` ${error.message}`;
//   }
// }

// parameterForm.addEventListener("submit", async event => {
//   event.preventDefault();
//   if (!parameterForm.reportValidity()) return;
//   const button = parameterForm.querySelector('[type="submit"]');
//   const key = parameterForm.elements.clave.value.trim();
//   const value = Number(parameterForm.elements.valor.value);
//   setBusy(button, true);
//   try {
//     await apiRequest(`/api/admin/parametros/${encodeURIComponent(key)}`, {
//       method: "PUT",
//       body: JSON.stringify({ valor: value }),
//     });
//     parameterForm.reset();
//     notify("Parámetro guardado.");
//     await load();
//   } catch (error) {
//     notify(error.message, "danger");
//   } finally {
//     setBusy(button, false);
//   }
// });

// fuelForm.addEventListener("submit", async event => {
//   event.preventDefault();
//   if (!fuelForm.reportValidity()) return;
//   const button = fuelForm.querySelector('[type="submit"]');
//   const payload = {
//     combustible: fuelForm.elements.combustible.value,
//     precio: Number(fuelForm.elements.precio.value),
//     vigente_desde: fuelForm.elements.vigente_desde.value,
//   };
//   setBusy(button, true, "Registrando…");
//   try {
//     await apiRequest("/api/admin/combustibles", { method: "POST", body: JSON.stringify(payload) });
//     fuelForm.reset();
//     notify("Precio de combustible registrado.");
//     await load();
//   } catch (error) {
//     notify(error.message, "danger");
//   } finally {
//     setBusy(button, false, "Registrando…");
//   }
// });

// agencyForm.addEventListener("submit", async event => {
//   event.preventDefault();
//   if (!agencyForm.reportValidity()) return;
//   const button = agencyForm.querySelector('[type="submit"]');
//   const payload = {
//     direccion_base_agencia: agencyForm.elements.direccion_base_agencia.value.trim(),
//     nombre_base_agencia: agencyForm.elements.nombre_base_agencia.value.trim(),
//     latitud: Number(agencyForm.elements.latitud.value),
//     longitud: Number(agencyForm.elements.longitud.value),
//   };
//   setBusy(button, true, "Actualizando…");
//   try {
//     await apiRequest("/api/admin/empresa/base", { method: "PUT", body: JSON.stringify(payload) });
//     notify("Base de la agencia actualizada.");
//   } catch (error) {
//     notify(error.message, "danger");
//   } finally {
//     setBusy(button, false, "Actualizando…");
//   }
// });

// document.querySelector("[data-agency-location]")?.addEventListener("click", () => {
//   if (!navigator.geolocation) {
//     notify("Este dispositivo no ofrece geolocalización.", "danger");
//     return;
//   }
//   navigator.geolocation.getCurrentPosition(
//     position => setAgencyCoordinates(position.coords.latitude, position.coords.longitude),
//     error => notify(`No se pudo obtener la ubicación: ${error.message}`, "danger"),
//     { enableHighAccuracy: true, timeout: 10000 },
//   );
// });

// document.addEventListener("click", async event => {
//   const update = event.target.closest("[data-update-parameter]");
//   const remove = event.target.closest("[data-delete-parameter]");
//   if (update) {
//     const next = window.prompt(`Nuevo valor para ${update.dataset.updateParameter}`, update.dataset.value);
//     if (next === null) return;
//     const value = Number(next);
//     if (!Number.isFinite(value) || value < 0) {
//       notify("Ingresa un monto válido mayor o igual a cero.", "danger");
//       return;
//     }
//     try {
//       await apiRequest(`/api/admin/parametros/${encodeURIComponent(update.dataset.updateParameter)}`, {
//         method: "PUT",
//         body: JSON.stringify({ valor: value }),
//       });
//       notify("Parámetro actualizado.");
//       await load();
//     } catch (error) {
//       notify(error.message, "danger");
//     }
//   } else if (remove && window.confirm(`¿Eliminar el parámetro ${remove.dataset.deleteParameter}?`)) {
//     try {
//       await apiRequest(`/api/admin/parametros/${encodeURIComponent(remove.dataset.deleteParameter)}`, { method: "DELETE" });
//       notify("Parámetro eliminado.");
//       await load();
//     } catch (error) {
//       notify(error.message, "danger");
//     }
//   }
// });

// document.querySelector("[data-retry]")?.addEventListener("click", load);
// load();
