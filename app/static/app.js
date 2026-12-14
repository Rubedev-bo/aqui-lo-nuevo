const DB_NAME = "rutafacil-offline";
const DB_VERSION = 2;
const SYNC_STORE = "sync";
const ROUTE_STORE = "routes";
let selectedRoute = null;

function openDb() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(SYNC_STORE)) {
        db.createObjectStore(SYNC_STORE, { keyPath: "idempotency_key" });
      }
      if (!db.objectStoreNames.contains(ROUTE_STORE)) {
        db.createObjectStore(ROUTE_STORE, { keyPath: "id" });
      }
    };
    request.onerror = () => reject(request.error);
    request.onsuccess = () => resolve(request.result);
  });
}

async function storeValue(storeName, value) {
  const db = await openDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).put(value);
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error);
  });
}

async function readValues(storeName) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readonly");
    const request = tx.objectStore(storeName).getAll();
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function deleteValue(storeName, key) {
  const db = await openDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).delete(key);
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error);
  });
}

function csrfToken() {
  const cookie = document.cookie.split("; ").find(item => item.startsWith("csrf_access_token="));
  return cookie ? decodeURIComponent(cookie.split("=").slice(1).join("=")) : "";
}

function refreshToken() {
  const cookie = document.cookie.split("; ").find(item => item.startsWith("csrf_refresh_token="));
  return cookie ? decodeURIComponent(cookie.slice("csrf_refresh_token=".length)) : "";
}

async function refreshSession() {
  const token = refreshToken();
  if (!token) return false;
  const response = await fetch("/api/auth/refresh", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-TOKEN": token },
  });
  return response.ok;
}

async function authenticatedFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const method = (options.method || "GET").toUpperCase();
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-CSRF-TOKEN", csrfToken());
  }
  let response = await fetch(url, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
  });
  if (response.status === 401 && await refreshSession()) {
    headers.set("X-CSRF-TOKEN", csrfToken());
    response = await fetch(url, { ...options, method, headers, credentials: "same-origin" });
  }
  return response;
}

function uuidV4() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map(value => value.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function setStatus(message, tone = "info") {
  const status = document.getElementById("estado");
  status.className = `alert alert-${tone}`;
  status.textContent = message;
}

async function flushSync() {
  const queued = await readValues(SYNC_STORE);
  let sent = 0;
  for (const item of queued) {
    const response = await authenticatedFetch("/api/chofer/sync", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(item),
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(result.error || `No se pudo sincronizar (${response.status})`);
    }
    await deleteValue(SYNC_STORE, item.idempotency_key);
    sent += 1;
  }
  setStatus(sent ? `${sent} evento(s) sincronizado(s).` : "No hay eventos pendientes.", "success");
}

function addDetailRow(parent, label, value) {
  const row = document.createElement("p");
  row.className = "mb-2";
  const strong = document.createElement("strong");
  strong.textContent = `${label}: `;
  row.append(strong, document.createTextNode(value || "No informado"));
  parent.append(row);
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function renderRoute(route) {
  selectedRoute = route;
  const wrapper = document.getElementById("hoja-ruta");
  const detail = document.getElementById("detalle-ruta");
  const points = [
    { label: `Base: ${route.base.nombre}`, address: route.base.direccion, coords: route.base },
    { label: `Recojo: ${route.recogida.nombre}`, address: route.recogida.direccion, coords: route.recogida },
    ...route.paradas.map(stop => ({ label: stop.nombre, address: stop.direccion, coords: stop })),
    { label: `Destino: ${route.destino.nombre}`, address: "", coords: route.destino },
  ];
  detail.replaceChildren();
  addDetailRow(detail, "Servicio", `#${route.id} · ${route.estado}`);
  addDetailRow(detail, "Salida", new Date(route.salida).toLocaleString());
  addDetailRow(detail, "Retorno", new Date(route.retorno).toLocaleString());
  addDetailRow(detail, "Cliente", route.cliente);
  addDetailRow(detail, "Teléfono", route.telefono);
  addDetailRow(detail, "Pasajeros", route.pasajeros);
  addDetailRow(detail, "Distancia estimada", `${(route.distancia_a_km + route.distancia_b_km).toFixed(2)} km`);
  const list = document.createElement("ol");
  list.className = "mt-3";
  for (const point of points) {
    const item = document.createElement("li");
    item.className = "mb-2";
    item.append(document.createTextNode(point.label));
    if (point.address) item.append(document.createTextNode(` — ${point.address}`));
    if (Number.isFinite(point.coords.latitud) && Number.isFinite(point.coords.longitud)) {
      item.append(document.createElement("br"));
      item.append(document.createTextNode(`${point.coords.latitud}, ${point.coords.longitud}`));
    }
    list.append(item);
  }
  detail.append(list);
  wrapper.classList.remove("d-none");
  document.querySelector('#gasto-form [name="servicio_id"]').value = route.id;
  document.querySelector('#finalizar-form [name="servicio_id"]').value = route.id;
  document.getElementById("gasto-form").classList.remove("d-none");
  document.getElementById("finalizar-form").classList.toggle("d-none", route.estado === "Finalizado");
}

async function selectRoute(serviceId) {
  try {
    const response = await authenticatedFetch(`/api/chofer/servicios/${serviceId}/hoja-ruta`);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || `No se pudo cargar la hoja (${response.status})`);
    }
    const route = await response.json();
    await storeValue(ROUTE_STORE, route);
    renderRoute(route);
    setStatus(navigator.onLine ? "Hoja de ruta cargada y guardada para uso offline." : "Hoja de ruta disponible sin conexión.", "success");
  } catch (error) {
    const cached = (await readValues(ROUTE_STORE)).find(route => route.id === serviceId);
    if (cached) {
      renderRoute(cached);
      setStatus("Sin conexión: se muestra la última hoja de ruta guardada.", "warning");
      return;
    }
    setStatus(error.message, "danger");
  }
}

function renderServices(services) {
  const list = document.getElementById("servicios");
  list.replaceChildren();
  for (const service of services) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "list-group-item list-group-item-action";
    button.textContent = `Servicio #${service.id} · ${service.estado}`;
    button.addEventListener("click", () => selectRoute(service.id));
    list.append(button);
  }
  if (!services.length) {
    const message = document.createElement("p");
    message.className = "p-3 mb-0 text-body-secondary";
    message.textContent = "No tienes servicios asignados.";
    list.append(message);
  }
}

async function loadServices() {
  try {
    const response = await authenticatedFetch("/api/chofer/servicios");
    if (!response.ok) throw new Error(`No se pudieron cargar los servicios (${response.status})`);
    const services = await response.json();
    renderServices(services);
    setStatus("Servicios actualizados.", "success");
  } catch (error) {
    const cachedRoutes = await readValues(ROUTE_STORE);
    renderServices(cachedRoutes.map(route => ({ id: route.id, estado: route.estado })));
    setStatus(cachedRoutes.length ? "Sin conexión: usa las hojas de ruta guardadas." : error.message, cachedRoutes.length ? "warning" : "danger");
  }
}

function fileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error || new Error("No se pudo leer la fotografía"));
    reader.onload = () => resolve(reader.result);
    reader.readAsDataURL(file);
  });
}

document.getElementById("gasto-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const amount = Number(form.elements.monto.value);
  const photo = form.elements.fotografia.files[0];
  if (amount > 50 && !photo) {
    form.elements.fotografia.setCustomValidity("La fotografía es obligatoria para gastos mayores a Bs 50.");
    form.elements.fotografia.reportValidity();
    return;
  }
  form.elements.fotografia.setCustomValidity("");
  if (!form.reportValidity()) return;
  try {
    const payload = {
      servicio_id: Number(form.elements.servicio_id.value),
      tipo: form.elements.tipo.value.trim(),
      monto: amount,
      idempotency_key: uuidV4(),
    };
    if (photo) {
      payload.fotografia_base64 = await fileAsDataUrl(photo);
      payload.fotografia_content_type = photo.type;
    }
    await storeValue(SYNC_STORE, {
      idempotency_key: payload.idempotency_key,
      tipo: "gasto",
      payload,
    });
    form.reset();
    if (navigator.onLine) await flushSync();
    else setStatus("Gasto guardado en el dispositivo y pendiente de sincronización.", "warning");
  } catch (error) {
    setStatus(error.message, "danger");
  }
});

document.getElementById("finalizar-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  const idempotencyKey = uuidV4();
  const payload = {
    servicio_id: Number(form.elements.servicio_id.value),
    distancia_real_km: Number(form.elements.distancia_real_km.value),
    combustible_real_litros: form.elements.combustible_real_litros.value
      ? Number(form.elements.combustible_real_litros.value)
      : null,
  };
  await storeValue(SYNC_STORE, { idempotency_key: idempotencyKey, tipo: "finalizar", payload });
  if (!navigator.onLine) {
    setStatus("Finalización guardada offline; se sincronizará al recuperar conexión.", "warning");
    return;
  }
  try {
    await flushSync();
    const routeResponse = await authenticatedFetch(
      `/api/chofer/servicios/${payload.servicio_id}/hoja-ruta`,
    );
    if (!routeResponse.ok) throw new Error("No se pudo actualizar la hoja de ruta.");
    const result = await routeResponse.json();
    await storeValue(ROUTE_STORE, result);
    renderRoute(result);
    const estimated = result.distancia_a_km + result.distancia_b_km;
    const deviation = estimated
      ? Math.abs(payload.distancia_real_km - estimated) / estimated * 100
      : 0;
    const warning = document.getElementById("desviacion");
    if (deviation > 10) {
      warning.textContent = `Alerta: la desviación entre km reales y estimados es ${deviation.toFixed(1)}% (mayor al 10%).`;
      warning.classList.remove("d-none");
    } else {
      warning.classList.add("d-none");
    }
  } catch (error) {
    setStatus(error.message, "danger");
  }
});

document.getElementById("exportar-ruta").addEventListener("click", () => {
  if (!selectedRoute) return;
  const stops = [
    selectedRoute.base,
    selectedRoute.recogida,
    ...selectedRoute.paradas,
    selectedRoute.destino,
  ].map(point => `<li>${escapeHtml(point.nombre)}: ${escapeHtml(point.direccion || "")} (${escapeHtml(point.latitud)}, ${escapeHtml(point.longitud)})</li>`).join("");
  const html = `<!doctype html><html lang="es"><meta charset="utf-8"><title>Hoja de ruta ${selectedRoute.id}</title><h1>Servicio #${selectedRoute.id}</h1><p>${escapeHtml(selectedRoute.salida)} - ${escapeHtml(selectedRoute.retorno)}</p><p>Cliente: ${escapeHtml(selectedRoute.cliente || "")} · Teléfono: ${escapeHtml(selectedRoute.telefono || "")}</p><p>Pasajeros: ${escapeHtml(selectedRoute.pasajeros)}</p><ol>${stops}</ol><p>Distancia estimada: ${(selectedRoute.distancia_a_km + selectedRoute.distancia_b_km).toFixed(2)} km</p></html>`;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  link.download = `hoja-ruta-${selectedRoute.id}.html`;
  link.click();
  URL.revokeObjectURL(link.href);
});

document.getElementById("sync-button").addEventListener("click", async () => {
  try {
    await flushSync();
    await loadServices();
  } catch (error) {
    setStatus(error.message, "danger");
  }
});

window.addEventListener("online", () => {
  flushSync().then(loadServices).catch(error => setStatus(error.message, "danger"));
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/static/sw.js").catch(error => {
    setStatus(`No se pudo activar el modo offline: ${error.message}`, "warning");
  });
}
loadServices();
