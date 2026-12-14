import { apiRequest, makeElement, setBusy, setStatus } from "./api.js";

const MAX_POINTS = 25;
const modeSelect = document.getElementById("route-mode");
const pointList = document.querySelector("[data-route-points]");
const pointCount = document.querySelector("[data-route-point-count]");
const calculateButton = document.querySelector("[data-route-calculate]");
const clearButton = document.querySelector("[data-route-clear]");
const locationButton = document.querySelector("[data-route-location]");
const status = document.querySelector("[data-route-status]");
const summary = document.querySelector("[data-route-summary]");
const markers = L.layerGroup();
const routeLayer = L.geoJSON(null, {
  style: { color: "#1e3a8a", weight: 5, opacity: 0.85 },
});
const map = L.map("route-map").setView([-16.5, -68.1193], 12);
const points = [];
let mode = modeSelect.value;

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(map);
markers.addTo(map);
routeLayer.addTo(map);

function pointLabel(index) {
  if (mode === "tramos") return ["Base", "Hotel", "Destino"][index] || `Punto ${index + 1}`;
  return `Parada ${index + 1}`;
}

function renderPoints() {
  markers.clearLayers();
  pointList.replaceChildren();
  points.forEach((point, index) => {
    const marker = L.marker([point.lat, point.lng], { title: point.label });
    marker.bindTooltip(`${index + 1}. ${point.label}`);
    markers.addLayer(marker);

    const item = document.createElement("li");
    const row = makeElement("div", "rf-route-point-row");
    const copy = makeElement("span", "rf-route-point-copy");
    copy.append(
      makeElement("strong", "", point.label),
      makeElement("small", "", `${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}`),
    );
    const remove = makeElement("button", "btn btn-sm btn-outline-danger", "Quitar");
    remove.type = "button";
    remove.setAttribute("aria-label", `Quitar ${point.label}`);
    remove.addEventListener("click", () => {
      points.splice(index, 1);
      clearRoute();
      renderPoints();
      setStatus(status, `${point.label} quitado. Ajusta los puntos y vuelve a calcular.`, "info");
    });
    row.append(copy, remove);
    item.append(row);
    pointList.append(item);
  });
  pointCount.textContent = `${points.length} ${points.length === 1 ? "punto" : "puntos"}`;
  calculateButton.disabled = mode === "tramos" ? points.length !== 3 : points.length < 2;
}

function clearRoute() {
  routeLayer.clearLayers();
  summary.hidden = true;
  document.querySelector("[data-route-legs]").replaceChildren();
}

function addPoint(latitude, longitude) {
  const maximum = mode === "tramos" ? 3 : MAX_POINTS;
  if (points.length >= maximum) {
    setStatus(
      status,
      mode === "tramos"
        ? "El modo A/B acepta Base, Hotel y Destino. Cambia a Paradas múltiples para agregar más puntos."
        : `El máximo permitido es ${MAX_POINTS} puntos por ruta.`,
      "warning",
    );
    return;
  }
  points.push({
    lat: latitude,
    lng: longitude,
    label: pointLabel(points.length),
  });
  clearRoute();
  renderPoints();
  if (mode === "tramos" && points.length === 3) {
    setStatus(status, "Ya están marcados Base, Hotel y Destino. Puedes calcular la ruta.", "success");
  } else if (mode === "paradas") {
    setStatus(status, `${points.length} puntos marcados. Puedes agregar más paradas antes de calcular.`, "info");
  } else {
    setStatus(status, `${points.length} de 3 puntos marcados.`, "info");
  }
}

map.on("click", event => addPoint(event.latlng.lat, event.latlng.lng));

modeSelect.addEventListener("change", () => {
  mode = modeSelect.value;
  points.splice(0, points.length);
  clearRoute();
  renderPoints();
  setStatus(
    status,
    mode === "tramos"
      ? "Marca en orden la Base, el Hotel y el Destino."
      : "Haz clic en el mapa para agregar de 2 a 25 puntos en el orden del recorrido.",
    "info",
  );
  document.querySelector("[data-route-help]").textContent = mode === "tramos"
    ? "Haz clic en el mapa para marcar, en orden, la base, el hotel y el destino."
    : `Haz clic en el mapa para añadir de 2 a ${MAX_POINTS} paradas. El orden de los puntos define el recorrido.`;
});

clearButton.addEventListener("click", () => {
  points.splice(0, points.length);
  clearRoute();
  renderPoints();
  setStatus(status, "Puntos eliminados. Haz clic en el mapa para comenzar otra ruta.", "info");
});

locationButton.addEventListener("click", () => {
  if (!navigator.geolocation) {
    setStatus(status, "Este navegador no permite geolocalización.", "danger");
    return;
  }
  setBusy(locationButton, true, "Buscando ubicación…");
  navigator.geolocation.getCurrentPosition(
    position => {
      addPoint(position.coords.latitude, position.coords.longitude);
      map.setView([position.coords.latitude, position.coords.longitude], 15);
      setBusy(locationButton, false);
    },
    error => {
      const message = error.code === error.PERMISSION_DENIED
        ? "Permite el acceso a la ubicación para usar esta función."
        : "No se pudo obtener la ubicación. Puedes marcar el punto en el mapa.";
      setStatus(status, message, "danger");
      setBusy(locationButton, false);
    },
    { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
  );
});

function renderLegs(route) {
  const list = document.querySelector("[data-route-legs]");
  list.replaceChildren();
  route.legs.forEach((leg, index) => {
    const row = makeElement("div", "rf-route-leg");
    const from = route.points[index].label;
    const to = route.points[index + 1].label;
    row.append(
      makeElement("strong", "", mode === "tramos" ? `Tramo ${index === 0 ? "A" : "B"}` : `${from} → ${to}`),
      makeElement("small", "", `${leg.distance_km.toFixed(2)} km · ${leg.duration_min.toFixed(1)} min`),
    );
    list.append(row);
  });
}

calculateButton.addEventListener("click", async () => {
  setBusy(calculateButton, true, "Calculando…");
  clearRoute();
  setStatus(status, "Consultando el motor de rutas OSRM…", "info");
  try {
    const result = await apiRequest("/api/operaciones/rutas/calcular", {
      method: "POST",
      body: JSON.stringify({ mode, points }),
    });
    routeLayer.addData(result.geometry);
    if (routeLayer.getBounds().isValid()) map.fitBounds(routeLayer.getBounds(), { padding: [28, 28] });
    document.querySelector("[data-route-distance]").textContent = `${result.distance_km.toFixed(2)} km`;
    document.querySelector("[data-route-duration]").textContent = `${result.duration_min.toFixed(1)} min`;
    renderLegs(result);
    summary.hidden = false;
    setStatus(status, "Ruta calculada correctamente con OSRM.", "success");
  } catch (error) {
    setStatus(status, error.message, "danger");
  } finally {
    setBusy(calculateButton, false, "Calculando…");
    renderPoints();
  }
});

renderPoints();
window.requestAnimationFrame(() => map.invalidateSize());
