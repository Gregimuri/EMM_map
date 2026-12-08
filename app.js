const SHEET_ID = "1SLLDFAm20Fmg0O4HGklP6kvK4FWdfd3_lFK95dZkxFA";
const SHEET_GID = "624998739";
const SHEET_URL = `https://docs.google.com/spreadsheets/d/${SHEET_ID}/edit?gid=${SHEET_GID}#gid=${SHEET_GID}`;

const PRIORITY = {
  "1": { label: "Приоритет 1", color: "#e11d2e" },
  "2": { label: "Приоритет 2", color: "#f5c518" },
  rest: { label: "Остальные", color: "#22c55e" },
};

const EQUIPMENT = [
  { key: "video", label: "Видеопанель" },
  { key: "menu", label: "Цифровое меню" },
  { key: "display", label: "Дисплей покупателя" },
  { key: "price", label: "Прайсчекер" },
];

const state = {
  points: [],
  priority: "all",
  equipment: "all",
  query: "",
  markersById: new Map(),
  fitted: false,
};

const map = L.map("map", { zoomControl: true }).setView([55.75, 37.62], 4);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  maxZoom: 19,
}).addTo(map);

const cluster = L.markerClusterGroup({
  showCoverageOnHover: false,
  maxClusterRadius: 48,
  spiderfyOnMaxZoom: true,
  iconCreateFunction(group) {
    const rank = group.getAllChildMarkers().reduce((worst, marker) => {
      const priority = marker.options.priority;
      if (priority === "1" || worst === "1") return "1";
      if (priority === "2" || worst === "2") return "2";
      return worst;
    }, "rest");
    const count = group.getChildCount();
    const size = count > 40 ? 54 : count > 12 ? 46 : 38;
    const cls = rank === "1" ? "p1" : rank === "2" ? "p2" : "rest";
    return L.divIcon({
      html: `<div class="cluster cluster-${cls}" style="width:${size}px;height:${size}px">${count}</div>`,
      className: "",
      iconSize: [size, size],
    });
  },
});
map.addLayer(cluster);

document.getElementById("sheetLink").href = SHEET_URL;
document.getElementById("refreshBtn").addEventListener("click", () => loadData(true));
document.getElementById("fitBtn").addEventListener("click", () => fitAll(true));
document.getElementById("search").addEventListener("input", (event) => {
  state.query = event.target.value.trim().toLowerCase();
  render();
});
document.getElementById("priorityFilters").addEventListener("click", (event) => {
  const button = event.target.closest("[data-priority]");
  if (!button) return;
  state.priority = button.dataset.priority;
  render(true);
});
document.getElementById("equipFilters").addEventListener("click", (event) => {
  const button = event.target.closest("[data-equip]");
  if (!button) return;
  state.equipment = state.equipment === button.dataset.equip ? "all" : button.dataset.equip;
  render(true);
});
document.getElementById("legend").addEventListener("click", (event) => {
  const button = event.target.closest("[data-priority]");
  if (!button) return;
  state.priority = state.priority === button.dataset.priority ? "all" : button.dataset.priority;
  render(true);
});
document.getElementById("resetFilters").addEventListener("click", () => {
  document.getElementById("search").value = "";
  state.query = "";
  state.priority = "all";
  state.equipment = "all";
  render(true);
});

loadData(false);

function priorityOf(point) {
  return point.priority === "1" || point.priority === "2" ? point.priority : "rest";
}

function colorOf(point) {
  return PRIORITY[priorityOf(point)].color;
}

function pointKey(point) {
  return [point.objectNumber, point.name, point.address].join("|");
}

function cellValue(cell) {
  if (!cell) return "";
  if (cell.f != null && String(cell.f).trim() !== "") return String(cell.f).trim();
  if (cell.v == null) return "";
  return String(cell.v).trim();
}

function asCount(value) {
  const number = Number(String(value || "0").replace(",", "."));
  return Number.isFinite(number) ? Math.round(number) : 0;
}

function parseCoords(raw) {
  const match = String(raw || "").match(/(-?\d+[.,]\d+)\s*[,;]\s*(-?\d+[.,]\d+)/);
  if (!match) return null;
  const lat = Number(match[1].replace(",", "."));
  const lon = Number(match[2].replace(",", "."));
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
  return { lat, lon, precision: "sheet" };
}

function parseLivePoint(row, index) {
  const cols = (row && row.c) || [];
  const priority = cellValue(cols[4]);
  return {
    id: `live-${index}`,
    objectNumber: cellValue(cols[0]),
    name: cellValue(cols[1]) || `Точка ${index + 1}`,
    region: cellValue(cols[2]),
    address: cellValue(cols[3]),
    priority: priority === "1" || priority === "2" ? priority : "",
    video: asCount(cellValue(cols[8])),
    menu: asCount(cellValue(cols[9])),
    display: asCount(cellValue(cols[10])),
    price: asCount(cellValue(cols[11])),
    sheetCoords: parseCoords(cellValue(cols[12])),
  };
}

function fetchGviz() {
  return new Promise((resolve, reject) => {
    const callback = `sheetCb_${Date.now()}_${Math.random().toString(36).slice(2)}`;
    const timeout = setTimeout(() => {
      cleanup();
      reject(new Error("Таймаут таблицы"));
    }, 20000);
    function cleanup() {
      clearTimeout(timeout);
      delete window[callback];
      if (script.parentNode) script.parentNode.removeChild(script);
    }
    window[callback] = (payload) => {
      cleanup();
      if (!payload || payload.status !== "ok" || !payload.table) {
        reject(new Error("Таблица недоступна"));
        return;
      }
      resolve(payload.table);
    };
    const script = document.createElement("script");
    const tqx = encodeURIComponent(`out:json;responseHandler:${callback}`);
    script.src = `https://docs.google.com/spreadsheets/d/${SHEET_ID}/gviz/tq?tqx=${tqx}&gid=${SHEET_GID}`;
    script.onerror = () => {
      cleanup();
      reject(new Error("Нет доступа к таблице"));
    };
    document.body.appendChild(script);
  });
}

function mergeLive(bundled, rows) {
  const liveRows = rows.map(parseLivePoint).filter((point) => point.objectNumber || point.name);
  const aligned = liveRows.length === bundled.length
    && liveRows.every((point, index) => point.objectNumber === bundled[index].objectNumber);
  if (aligned) {
    return liveRows.map((live, index) => attachCoords(live, bundled[index]));
  }
  const byKey = new Map();
  bundled.forEach((point) => {
    const key = pointKey(point);
    if (!byKey.has(key)) byKey.set(key, []);
    byKey.get(key).push(point);
  });
  return liveRows.map((live) => {
    const bucket = byKey.get(pointKey(live)) || [];
    return attachCoords(live, bucket.shift());
  });
}

function attachCoords(live, saved) {
  const coords = live.sheetCoords || (saved && saved.lat != null ? saved : null);
  return {
    ...live,
    id: saved ? saved.id : live.id,
    lat: coords ? coords.lat : null,
    lon: coords ? coords.lon : null,
    precision: live.sheetCoords ? "sheet" : saved ? saved.precision : "",
  };
}

async function loadData(manual) {
  const status = document.getElementById("status");
  const live = document.getElementById("liveDot");
  status.textContent = manual ? "Обновление…" : "Загрузка точек…";
  live.classList.remove("is-error");
  try {
    const response = await fetch(`data/points.json?v=${Date.now()}`);
    if (!response.ok) throw new Error("Нет файла точек");
    const bundled = await response.json();
    let source = "файл";
    try {
      const table = await fetchGviz();
      state.points = mergeLive(bundled, table.rows || []);
      source = "таблица";
    } catch (error) {
      state.points = bundled;
      live.classList.add("is-error");
      source = "файл";
    }
    document.body.classList.remove("is-loading");
    render(!state.fitted);
    const now = new Date().toLocaleString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    const missing = state.points.filter((point) => point.lat == null).length;
    status.textContent = missing
      ? `${source} · ${now} · без координат: ${missing}`
      : `${source} · ${now}`;
  } catch (error) {
    live.classList.add("is-error");
    status.textContent = error.message;
  }
}

function visiblePoints() {
  return state.points.filter((point) => {
    const rank = priorityOf(point);
    if (state.priority === "1" && rank !== "1") return false;
    if (state.priority === "2" && rank !== "2") return false;
    if (state.priority === "rest" && rank !== "rest") return false;
    if (state.equipment !== "all" && !(point[state.equipment] > 0)) return false;
    if (!state.query) return true;
    const hay = `${point.name} ${point.address} ${point.region} ${point.objectNumber}`.toLowerCase();
    return hay.includes(state.query);
  });
}

function render(fit) {
  renderFilters();
  renderLegend();
  renderList();
  drawMarkers();
  if (fit) fitAll(false);
}

function renderFilters() {
  document.querySelectorAll("#priorityFilters [data-priority]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.priority === state.priority);
  });
  const counts = { video: 0, menu: 0, display: 0, price: 0 };
  state.points.forEach((point) => {
    EQUIPMENT.forEach((item) => {
      if (point[item.key] > 0) counts[item.key] += 1;
    });
  });
  document.getElementById("equipFilters").innerHTML = EQUIPMENT.map((item) => {
    const active = state.equipment === item.key ? " is-active" : "";
    return `<button class="chip${active}" data-equip="${item.key}" type="button">${item.label} <em>${counts[item.key]}</em></button>`;
  }).join("");
  const filtered = state.priority !== "all" || state.equipment !== "all" || state.query;
  document.getElementById("resetFilters").hidden = !filtered;
}

function renderLegend() {
  document.getElementById("legend").innerHTML = ["1", "2", "rest"].map((key) => {
    const active = state.priority === key ? " is-active" : "";
    return `<button class="${active.trim()}" data-priority="${key}" type="button"><i style="background:${PRIORITY[key].color}"></i>${PRIORITY[key].label}</button>`;
  }).join("");
}

function renderList() {
  const counts = { "1": 0, "2": 0, rest: 0 };
  state.points.forEach((point) => { counts[priorityOf(point)] += 1; });
  document.getElementById("countAll").textContent = String(state.points.length);
  document.getElementById("countP1").textContent = String(counts["1"]);
  document.getElementById("countP2").textContent = String(counts["2"]);
  document.getElementById("countRest").textContent = String(counts.rest);

  const items = visiblePoints().slice().sort((a, b) => {
    const order = { "1": 0, "2": 1, rest: 2 };
    const byPriority = order[priorityOf(a)] - order[priorityOf(b)];
    if (byPriority) return byPriority;
    return a.name.localeCompare(b.name, "ru");
  });
  document.getElementById("listCount").textContent = String(items.length);
  const list = document.getElementById("list");
  if (!items.length) {
    list.innerHTML = '<li class="empty">Ничего не найдено</li>';
    return;
  }
  list.innerHTML = items.map((point) => {
    const equipment = EQUIPMENT.filter((item) => point[item.key] > 0)
      .map((item) => `${item.label} ${point[item.key]}`)
      .join(" · ");
    const missing = point.lat == null ? '<span class="badge miss">нет координат</span>' : "";
    return `<li class="item" data-id="${esc(point.id)}">
      <span class="dot" style="background:${colorOf(point)}"></span>
      <div>
        <h3>${esc(point.name)}</h3>
        <p>${esc(point.address || "Адрес не указан")}</p>
        <div class="meta"><span class="badge">№ ${esc(point.objectNumber)}</span>${missing}${equipment ? `<span class="badge">${esc(equipment)}</span>` : ""}</div>
      </div>
    </li>`;
  }).join("");
  list.querySelectorAll(".item").forEach((element) => {
    element.addEventListener("click", () => focusPoint(element.dataset.id));
  });
}

function drawMarkers() {
  cluster.clearLayers();
  state.markersById.clear();
  visiblePoints().filter((point) => point.lat != null).forEach((point) => {
    const marker = L.circleMarker([point.lat, point.lon], {
      radius: priorityOf(point) === "1" ? 9 : priorityOf(point) === "2" ? 8 : 7,
      color: "#ffffff",
      weight: 2,
      fillColor: colorOf(point),
      fillOpacity: 0.95,
      priority: priorityOf(point),
    });
    marker.bindPopup(popupHtml(point), { maxWidth: 320, minWidth: 280 });
    marker.on("click", () => highlightList(point.id, true));
    cluster.addLayer(marker);
    state.markersById.set(point.id, marker);
  });
}

function popupHtml(point) {
  const rank = priorityOf(point);
  const equipment = EQUIPMENT.map((item) => {
    const count = point[item.key] || 0;
    return `<div class="${count ? "" : "is-zero"}"><span>${esc(item.label)}</span><b>${count}</b></div>`;
  }).join("");
  const note = point.precision === "street" || point.precision === "locality"
    ? '<p class="note">Точный дом в справочнике не найден, точка стоит на улице или населённом пункте.</p>'
    : "";
  return `<article class="popup" style="border-top-color:${PRIORITY[rank].color}">
    <header>
      <div>
        <h3>${esc(point.name)}</h3>
        <p class="sub">№ ${esc(point.objectNumber)}${point.region ? ` · ${esc(point.region)}` : ""}</p>
      </div>
      <span class="prio" style="background:${PRIORITY[rank].color}">${esc(PRIORITY[rank].label)}</span>
    </header>
    <p class="addr">${esc(point.address || "Адрес не указан")}</p>
    <div class="equip">${equipment}</div>
    ${note}
  </article>`;
}

function fitAll(force) {
  if (!cluster.getLayers().length) return;
  map.fitBounds(cluster.getBounds().pad(0.12), { animate: true });
  state.fitted = true;
  if (force) map.invalidateSize();
}

function highlightList(id, scroll) {
  document.querySelectorAll(".item").forEach((element) => {
    const active = element.dataset.id === id;
    element.classList.toggle("is-active", active);
    if (active && scroll) element.scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
}

function focusPoint(id) {
  highlightList(id, false);
  const marker = state.markersById.get(id);
  if (!marker) return;
  cluster.zoomToShowLayer(marker, () => {
    map.panTo(marker.getLatLng(), { animate: true });
    marker.openPopup();
  });
}

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
