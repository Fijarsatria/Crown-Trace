"use strict";

const byId = id => document.getElementById(id);
const form = byId("plan-form");
const field = name => form.elements.namedItem(name);
const statuses = {
  changed: ["Luas berubah", "#a76113"],
  missing: ["Tajuk belum terlihat", "#ab4039"],
  ambiguous: ["Pasangan meragukan", "#7450a4"],
  coverage: ["Cakupan kurang", "#56666e"],
  new: ["Kandidat baru", "#207a86"],
  stable: ["Stabil", "#4d8759"],
};
const strategies = {
  time_aware: "Prioritas per menit",
  priority_only: "Skor prioritas",
  without_coverage: "Kontrol tanpa filter cakupan",
};
const surveys = {before: [], after: []};
const format = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 2});
const num = value => value == null ? "—" : format.format(value);
const map = byId("plan-map");
const bytesLimit = 24 * 1024 ** 2;
const pageSize = 40;
let result, page = 0, screenPoints = [];
let selectedPoint = null;
let drag = null;
let mapView = {zoom: 1, x: 0, y: 0};
let basemap = null;
let layerRequest = 0;
let uploadMode = false;
let projectCount = 0;
let pending = false;
const resultPanels = ["map", "inventory", "fieldwork"];
const profileLabels = {
  roboflow_fast: "CrownPrompt Fast",
  roboflow_prompt: "CrownPrompt Detail",
  general_recall: "CrownTrace General Recall",
  mopad_recall: "CrownTrace MOPAD Recall",
};

async function json(url, options) {
  const response = await fetch(url, options).catch(() => {
    throw new Error("Koneksi terputus. Periksa apakah jendela CrownTrace masih terbuka.");
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || `Gagal (${response.status})`);
  return data;
}

function status(message, error = false) {
  const el = byId("plan-status");
  el.textContent = message;
  el.dataset.error = error;
  byId("plan-live").textContent = byId("plan-setup").hidden ? message : "";
  if (error && !byId("plan-setup").hidden) el.focus();
}

function option(value, label) {
  const node = document.createElement("option");
  node.value = value;
  node.textContent = label;
  return node;
}

async function loadAreas(epoch, preferredArea) {
  const project = byId("project-" + epoch).value;
  const area = byId("area-" + epoch);
  surveys[epoch] = [];
  area.replaceChildren();
  showSourceProfile(epoch);
  if (!project) return;
  try {
    const data = await json("/api/projects/" + project + "/result");
    if (project !== byId("project-" + epoch).value) return;
    surveys[epoch] = data.areas.filter(item => item.mode === "geotiff" && item.files["crowns.geojson"]);
    if (!surveys[epoch].length) {
      if (!uploadMode) status("Proyek ini belum memiliki area GeoTIFF. Pilih hasil analisis lain.", true);
      return;
    }
    area.replaceChildren(...surveys[epoch].map((item, index) =>
      option(String(index), item.name + " · " + item.source_files.join(", "))));
    const index = surveys[epoch].findIndex(item => item.id === preferredArea);
    area.value = String(Math.max(0, index));
    if (!uploadMode) updateSourceDate(epoch);
  } catch (error) {
    if (!uploadMode && project === byId("project-" + epoch).value) {
      status("Area gagal dimuat. Coba pilih ulang survei.", true);
    }
  }
}

function sourceDate(names) {
  if (!names.length) return "";
  const dates = new Set(names.map(name => name.match(/(?:^|\D)(\d{4}-\d{2}-\d{2})(?!\d)/)?.[1] || ""));
  return dates.size === 1 ? dates.values().next().value : "";
}

function updateSourceDate(epoch) {
  const area = surveys[epoch][byId("area-" + epoch).value];
  const file = field(epoch).files[0];
  field("date_" + epoch).value = sourceDate(uploadMode ? (file ? [file.name] : []) : (area?.source_files || []));
  showSourceProfile(epoch);
}

function showSourceProfile(epoch) {
  const entry = surveys[epoch][byId("area-" + epoch).value];
  const text = byId("model-" + epoch);
  byId("label-area-" + epoch).hidden = uploadMode || surveys[epoch].length < 2;
  byId("date-label-" + epoch).hidden = !uploadMode && !entry;
  text.hidden = uploadMode || !entry?.profile;
  text.textContent = entry?.profile ? modelLabel(entry.profile) : "";
  const before = surveys.before[byId("area-before").value]?.profile;
  const after = surveys.after[byId("area-after").value]?.profile;
  const comparison = byId("comparison-profile");
  const different = !uploadMode && Boolean(before && after && before !== after);
  comparison.dataset.error = different;
  comparison.textContent = different ? "Profil kedua survei berbeda. Perbedaan model dapat memengaruhi luas tajuk." : "";
}

function modelLabel(profile) {
  return profileLabels[profile] || profile || "Profil model tidak tercatat";
}

async function readFile(input) {
  const file = input.files[0];
  if (!file) throw new Error(`Lengkapi berkas ${input.closest("label").firstChild.textContent.trim()}.`);
  if (file.size > bytesLimit) throw new Error(`Berkas ${file.name} melebihi 24 MiB. Pisahkan survei per blok.`);
  try {
    return JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
  } catch (error) {
    throw new Error(`GeoJSON tidak dapat dibaca dari ${file.name}.`);
  }
}

async function layers(epoch) {
  if (uploadMode) {
    const [crowns, coverage] = await Promise.all([readFile(field(epoch)), readFile(field("coverage_" + epoch))]);
    return {crowns, coverage, source: {name: field(epoch).files[0].name}};
  }
  const area = surveys[epoch][byId("area-" + epoch).value];
  if (!area) throw new Error(epoch === "before" ? "Pilih hasil survei awal yang sudah diproses." : "Pilih hasil survei terbaru yang sudah diproses.");
  const crownsUrl = area.files["crowns.geojson"];
  const gridUrl = area.files["grid.geojson"] || crownsUrl.replace(/crowns\.geojson$/, "grid.geojson");
  const [crowns, coverage, summary] = await Promise.all([
    json(crownsUrl), json(gridUrl), area.survey_model || json(area.files["summary.json"]),
  ]);
  const {detector, segmenter, tile_size, threshold, overlap} = summary;
  return {crowns, coverage, area, source: {
    name: area.source_files.join(", ").slice(0, 200), profile: area.profile, survey_id: area.id,
    detector, segmenter, tile_size, threshold, overlap,
  }};
}

function makeRow(cells) {
  const tr = document.createElement("tr");
  cells.forEach((value, index) => {
    const item = document.createElement(index === 0 ? "th" : "td");
    if (index === 0) item.scope = "row";
    item.textContent = value;
    tr.append(item);
  });
  return tr;
}

function activePlan() {
  return result.plans[byId("strategy").value];
}

function renderCases() {
  const wanted = byId("status-filter").value;
  const verification = byId("verification-filter").value;
  const search = byId("case-search").value.trim().toLocaleLowerCase("id-ID");
  const all = result.points.features.filter(({properties: p}) =>
    (!wanted || p.status === wanted) && (!verification || FieldWork.status(p.case_key) === verification) &&
    (!search || `${p.id} ${p.block}`.toLocaleLowerCase("id-ID").includes(search)));
  page = Math.min(page, Math.max(0, Math.ceil(all.length / pageSize) - 1));
  const start = page * pageSize;
  const end = Math.min(start + pageSize, all.length);
  byId("cases-note").textContent = all.length ? `${num(start + 1)}–${num(end)} dari ${num(all.length)} tajuk` : "Tidak ada tajuk pada filter ini.";
  byId("cases").replaceChildren(...all.slice(start, end).map(({properties: p}) => FieldWork.cell(makeRow([
    p.id, p.block || "—", statuses[p.status][0], num(p.area_before_m2), num(p.area_after_m2), num(p.change_pct),
  ]), p.case_key)));
  byId("cases-prev").disabled = page === 0;
  byId("cases-next").disabled = end === all.length;
}

function drawMap() {
  if (!result) return;
  const plan = activePlan();
  const geometry = [...result.paths.map(path => path.coordinates), ...result.points.features.map(point => [point.geometry.coordinates])];
  if (basemap) geometry.push(basemap.corners);
  if (result.route_mode === "network" || !geometry.length) geometry.push([result.start]);
  const latitudeScale = Math.cos(result.start[1] * Math.PI / 180);
  const project = ([lon, lat]) => {
    const x = (lon - result.start[0] + 540) % 360 - 180;
    return [x * latitudeScale, lat - result.start[1]];
  };
  let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
  for (const line of geometry) {
    for (const position of line) {
      const [x, y] = project(position);
      xMin = Math.min(xMin, x); xMax = Math.max(xMax, x);
      yMin = Math.min(yMin, y); yMax = Math.max(yMax, y);
    }
  }
  const width = map.clientWidth, height = map.clientHeight;
  if (width <= 48 || height <= 48) return;
  const pixelRatio = window.devicePixelRatio || 1;
  map.width = width * pixelRatio;
  map.height = height * pixelRatio;
  const context = map.getContext("2d");
  context.scale(pixelRatio, pixelRatio);
  const scale = mapView.zoom * Math.min(
    (width - 56) / Math.max(xMax - xMin, 0.00002), (height - 86) / Math.max(yMax - yMin, 0.00002),
  );
  const xy = position => {
    const [x, y] = project(position);
    return [width / 2 + mapView.x + (x - (xMin + xMax) / 2) * scale,
      height / 2 + mapView.y - (y - (yMin + yMax) / 2) * scale];
  };
  if (basemap) {
    const [topLeft, topRight, bottomLeft] = basemap.corners.map(xy);
    const image = basemap.image;
    context.save();
    context.globalAlpha = .68;
    context.transform((topRight[0] - topLeft[0]) / image.naturalWidth,
      (topRight[1] - topLeft[1]) / image.naturalWidth,
      (bottomLeft[0] - topLeft[0]) / image.naturalHeight,
      (bottomLeft[1] - topLeft[1]) / image.naturalHeight, topLeft[0], topLeft[1]);
    context.drawImage(image, 0, 0);
    context.restore();
  }
  function line(points, color, size) {
    context.beginPath();
    points.forEach((point, i) => i ? context.lineTo(...xy(point)) : context.moveTo(...xy(point)));
    context.strokeStyle = color;
    context.lineWidth = size;
    context.lineJoin = "round";
    context.stroke();
  }
  for (const path of result.paths) line(path.coordinates, "#9ba99b", 2);
  if (plan.geometry) {
    if (basemap) line(plan.geometry.coordinates, "#f5fbef", 7);
    line(plan.geometry.coordinates, "#285842", 4);
  }
  screenPoints = result.points.features.map(point => ({point, xy: xy(point.geometry.coordinates)}));
  const order = new Map(plan.visits.map((visit, i) => [visit.id, i + 1]));
  const labels = [];
  for (const {point, xy: [x, y]} of screenPoints) {
    const p = point.properties;
    const n = p.area_before_m2 !== null ? order.get(p.id) : null;
    context.beginPath();
    const active = p.case_key === selectedPoint?.case_key;
    context.arc(x, y, active ? 8 : n ? 6 : 3.5, 0, 2 * Math.PI);
    context.fillStyle = statuses[p.status][1];
    context.fill();
    if (active || n || basemap) {
      context.strokeStyle = "#fff";
      context.lineWidth = active ? 3 : 1.5;
      context.stroke();
    }
    if (n && (plan.visits.length <= 18 || mapView.zoom > 1.5 || active)) labels.push([n, x, y]);
  }
  context.font = "bold 12px sans-serif";
  context.lineWidth = 3;
  context.strokeStyle = "#fff";
  context.fillStyle = "#173927";
  for (const [n, x, y] of labels) {
    context.strokeText(n, x + 7, y - 5);
    context.fillText(n, x + 7, y - 5);
  }
  if (result.route_mode === "network") {
    const [x, y] = xy(result.start);
    context.fillRect(x - 5, y - 5, 10, 10);
    context.strokeText("Pos", x + 7, y - 5);
    context.fillText("Pos", x + 7, y - 5);
  }
  const metersPerPixel = 111111 / scale;
  const targetMeters = metersPerPixel * 72;
  const magnitude = 10 ** Math.floor(Math.log10(targetMeters));
  const scaleMeters = Math.max(1, Math.floor(targetMeters / magnitude) * magnitude);
  const pixels = scaleMeters / metersPerPixel;
  if (pixels <= 110) {
    context.fillStyle = "#fffffff0";
    context.fillRect(8, height - 42, pixels + 20, 35);
    context.fillStyle = "#173927";
    context.fillRect(17, height - 16, pixels, 2);
    context.fillText(`≈ ${num(scaleMeters)} m`, 17, height - 21);
  }
}

function openPanel(key, focus = false) {
  for (const panel of resultPanels) {
    const active = key === panel;
    const tab = byId("tab-" + panel);
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    byId("panel-" + panel).hidden = !active;
    if (active && focus) tab.focus();
  }
  if (key === "map") drawMap();
}

function renderRoute() {
  const plan = activePlan();
  const strategy = byId("strategy").value;
  byId("map-road-key").hidden = !result.paths.length;
  byId("map-route-key").hidden = !plan.geometry;
  byId("visits").replaceChildren(...plan.visits.map((visit, i) =>
    FieldWork.cell(makeRow([i + 1, visit.block ? `${visit.id} (${visit.block})` : visit.id,
      num(visit.arrival_minutes)]), `before:${visit.id}`, strategy)));
  byId("planned-visits").textContent = num(plan.visits.length);
  byId("planned-time").textContent = num(plan.minutes);
  const state = byId("route-state");
  state.dataset.error = Boolean(plan.required_unvisited.length);
  if (plan.required_unvisited.length) {
    state.textContent = `Heuristik belum menemukan jadwal untuk ID wajib ${plan.required_unvisited.join(", ")}. Tinjau waktu giliran atau daftar kunjungan wajib.`;
  } else if (result.route_mode === "blocks") {
    state.textContent = `${num(plan.visits.length)} kandidat, dikelompokkan menurut blok.`;
  } else {
    state.textContent = plan.visits.length ? `${num(plan.minutes)} menit termasuk kembali ke pos.` : "Tidak ada kunjungan yang dapat dijadwalkan.";
  }
  showPoint(selectedPoint);
}

function render(data) {
  result = data;
  selectedPoint = null;
  mapView = {zoom: 1, x: 0, y: 0};
  basemap = null;
  layerRequest++;
  byId("map-layer-status").textContent = "";
  const selector = byId("map-layer");
  for (const item of selector.options) item.disabled = item.hidden =
    Boolean(item.value && !data.survey_sources?.[item.value]?.survey_id);
  byId("map-layer-label").hidden = !data.survey_sources?.before?.survey_id && !data.survey_sources?.after?.survey_id;
  selector.value = data.survey_sources?.after?.survey_id ? "after" : "";
  FieldWork.attach(data, {
    row: makeRow, num, request: json, notify: planControls,
    changed: () => { renderRoute(); renderCases(); },
    showVerification: () => openPanel("fieldwork"),
  });
  let candidates = 0;
  const priorities = new Map();
  for (const {properties: p} of data.points.features) {
    if (p.status === "changed" || p.status === "missing") candidates++;
    if (p.area_before_m2 !== null) priorities.set(p.id, p.priority);
  }
  const mode = data.route_mode === "blocks" ? "Daftar per blok" : `Giliran ${num(data.settings.budget_min)} menit`;
  byId("result-title").textContent = data.name;
  byId("result-context").textContent = `${data.demo ? "Data sintetis · " : ""}${data.dates.join(" → ")} · ${mode}`;
  const model = byId("result-model");
  const [beforeSource, afterSource] = [data.survey_sources?.before, data.survey_sources?.after];
  const signature = source => ["detector", "segmenter", "tile_size", "threshold", "overlap"].map(key => source?.[key]);
  const recorded = Boolean(beforeSource?.detector && afterSource?.detector);
  const same = recorded && signature(beforeSource).every((value, index) => value === signature(afterSource)[index]);
  model.dataset.error = recorded && !same;
  model.textContent = same ? `${modelLabel(afterSource.profile)} · konfigurasi sama pada kedua survei` :
    recorded ? `${modelLabel(beforeSource.profile)} / ${modelLabel(afterSource.profile)} · konfigurasi survei berbeda` : "";
  byId("candidate-count").textContent = num(candidates);
  byId("planned-label").textContent = data.route_mode === "blocks" ? "Dalam daftar" : "Kunjungan terjadwal";
  byId("planned-time-card").hidden = data.route_mode === "blocks";
  byId("strategy-rows").replaceChildren(...Object.entries(strategies).filter(([key]) => data.plans[key]).map(([key, name]) => {
    const plan = data.plans[key];
    const score = plan.visits.reduce((total, visit) => total + priorities.get(visit.id), 0);
    return makeRow([name, num(plan.visits.length), num(score), num(plan.walking_m), num(plan.minutes)]);
  }));
  for (const opt of byId("strategy").options) opt.disabled = opt.hidden = !data.plans[opt.value];
  byId("strategy").value = data.plans.time_aware ? "time_aware" : "priority_only";
  byId("strategy-details").open = false;
  byId("strategy-details").hidden = Object.keys(data.plans).length < 2;
  byId("visit-list-title").textContent = data.route_mode === "blocks" ? "Daftar prioritas per blok" : "Urutan kunjungan";
  byId("coverage-ablation").hidden = !data.plans.without_coverage;
  byId("plan-results").hidden = false;
  byId("plan-setup").hidden = true;
  byId("saved-plans").open = false;
  byId("status-filter").value = "";
  byId("verification-filter").value = "";
  byId("case-search").value = "";
  page = 0;
  openPanel("map");
  renderRoute();
  renderCases();
  if (selector.value) selector.onchange();
  byId("result-title").focus();
}

function planControls(disabled) {
  pending = disabled;
  for (const id of ["run-plan", "demo", "open-plan"]) byId(id).disabled = disabled;
  byId("toggle-upload").disabled = disabled;
}

async function refreshSavedPlans() {
  const {plans} = await json("/api/field-plan");
  const selector = byId("saved-plan");
  byId("saved-plans").hidden = plans.length === 0;
  const selected = result?.id || selector.value;
  selector.replaceChildren(option("", "Pilih rencana"), ...plans.map(plan => option(plan.id,
    `${plan.name} · ${plan.first_date} – ${plan.second_date}${plan.demo ? " · Simulasi" : ""}`)));
  selector.value = selected;
}

async function run(action, message = "Membandingkan survei…") {
  if (pending) return;
  planControls(true);
  byId("plan-results").hidden = true;
  status(message);
  try {
    render(await action());
    status("");
    refreshSavedPlans().catch(() => status("Rencana aktif tersedia. Riwayat rencana belum dapat dimuat.", true));
  } catch (error) {
    byId("plan-setup").hidden = false;
    status(error.message, true);
  } finally {
    planControls(false);
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  if (byId("plan-options").hidden || pending) return;
  run(async () => {
    const [before, after, network] = await Promise.all([
      layers("before"), layers("after"), field("network").files.length ? readFile(field("network")) : null,
    ]);
    if (before.area && after.area && before.area.id === after.area.id) {
      throw new Error("Pilih dua hasil survei yang berbeda.");
    }
    const first = field("date_before").value, second = field("date_after").value;
    if (!first || !second) throw new Error("Isi tanggal pengambilan citra untuk kedua survei.");
    if (first >= second) throw new Error("Tanggal survei terbaru harus setelah survei awal.");
    const payload = {before: before.crowns, after: after.crowns, coverage_before: before.coverage, coverage_after: after.coverage, network};
    payload.name = field("name").value;
    payload.survey_sources = {before: before.source, after: after.source};
    for (const key of ["date_before", "date_after"]) payload[key] = field(key).value;
    for (const key of ["budget_min", "visit_min", "walk_kmh", "match_m", "change_pct", "access_m"]) payload[key] = field(key).valueAsNumber;
    payload.required_ids = field("required_ids").value.split(",").map(value => value.trim()).filter(Boolean);
    const body = JSON.stringify(payload);
    if (new Blob([body]).size > bytesLimit) throw new Error("Batas total input rencana 24 MiB. Pisahkan survei per blok.");
    return json("/api/field-plan", {method: "POST", headers: {"Content-Type": "application/json"}, body});
  });
});
byId("demo").onclick = () => run(() => json("/api/field-plan/demo", {
  method: "POST", headers: {"Content-Type": "application/json"}, body: "{}",
}), "Memuat contoh inspeksi…");
byId("open-plan-form").onsubmit = event => {
  event.preventDefault();
  const id = byId("saved-plan").value;
  if (id) run(() => json(`/api/field-plan/${id}`), "Membuka rencana…");
};
byId("back-to-setup").onclick = () => {
  byId("plan-results").hidden = true;
  byId("plan-setup").hidden = false;
  byId("plan-title").focus();
};
for (const [index, panel] of resultPanels.entries()) {
  const tab = byId("tab-" + panel);
  tab.onclick = () => openPanel(panel);
  tab.onkeydown = event => {
    const next = {ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: resultPanels.length - 1};
    if (!(event.key in next)) return;
    event.preventDefault();
    openPanel(resultPanels[(next[event.key] + resultPanels.length) % resultPanels.length], true);
  };
}
byId("strategy").onchange = renderRoute;
byId("status-filter").onchange = () => { page = 0; renderCases(); };
byId("verification-filter").onchange = () => { page = 0; renderCases(); };
byId("case-search").oninput = () => { page = 0; renderCases(); };
byId("cases-prev").onclick = () => { page--; renderCases(); };
byId("cases-next").onclick = () => { page++; renderCases(); };
function showPoint(point) {
  selectedPoint = point;
  byId("map-record").hidden = !point;
  byId("map-detail").textContent = point ?
    `${point.id} · ${statuses[point.status][0]} · ${FieldWork.label(point.case_key)}${point.change_pct == null ? "" : " · " + num(point.change_pct) + "%"}` :
    "Pilih titik untuk melihat rincian tajuk.";
  drawMap();
}

function zoomMap(multiplier) {
  const zoom = Math.max(1, Math.min(8, mapView.zoom * multiplier));
  mapView = {zoom, x: mapView.x * zoom / mapView.zoom, y: mapView.y * zoom / mapView.zoom};
  drawMap();
}

byId("map-record").onclick = () => {
  if (selectedPoint) FieldWork.edit(selectedPoint.case_key, byId("strategy").value);
};
byId("map-in").onclick = () => zoomMap(1.5);
byId("map-out").onclick = () => zoomMap(1 / 1.5);
byId("map-fit").onclick = () => { mapView = {zoom: 1, x: 0, y: 0}; drawMap(); };
byId("map-layer").onchange = async () => {
  const selected = byId("map-layer").value;
  const source = result.survey_sources?.[selected];
  const token = ++layerRequest;
  const feedback = byId("map-layer-status");
  basemap = null;
  mapView = {zoom: 1, x: 0, y: 0};
  feedback.textContent = "";
  drawMap();
  if (!source?.survey_id) return;
  feedback.textContent = "Memuat citra survei…";
  try {
    const url = `/api/surveys/${source.survey_id}`;
    const image = new Image();
    image.src = url + "/preview.png";
    const [{corners}] = await Promise.all([json(url + "/preview_georef.json"), image.decode()]);
    if (token !== layerRequest) return;
    basemap = {image, corners};
    feedback.textContent = source.name;
    drawMap();
  } catch (error) {
    if (token !== layerRequest) return;
    byId("map-layer").value = "";
    feedback.textContent = "Citra survei gagal ditempatkan. Peta vektor tersedia.";
  }
};
map.addEventListener("keydown", event => {
  const directions = {ArrowUp: [0, 28], ArrowDown: [0, -28], ArrowLeft: [28, 0], ArrowRight: [-28, 0]};
  if (!(event.key in directions)) return;
  event.preventDefault();
  const [x, y] = directions[event.key];
  mapView.x += x;
  mapView.y += y;
  drawMap();
});
map.addEventListener("pointerdown", event => {
  if (event.pointerType !== "mouse" || event.button !== 0) return;
  drag = {x: event.clientX, y: event.clientY, moved: false};
});
map.addEventListener("pointermove", event => {
  if (!drag || !event.buttons) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (drag.moved || Math.hypot(dx, dy) > 4) {
    mapView.x += dx;
    mapView.y += dy;
    drag = {x: event.clientX, y: event.clientY, moved: true};
    drawMap();
  }
});
map.addEventListener("pointerleave", () => { drag = null; });
map.addEventListener("click", event => {
  const wasDragged = drag?.moved;
  drag = null;
  if (wasDragged) return;
  const box = map.getBoundingClientRect();
  const x = event.clientX - box.left, y = event.clientY - box.top;
  let distance = 15, match;
  for (const item of screenPoints) {
    const d = Math.hypot(x - item.xy[0], y - item.xy[1]);
    if (d < distance) { distance = d; match = item.point.properties; }
  }
  showPoint(match || null);
});
new ResizeObserver(drawMap).observe(map);

byId("export-plan").onclick = () => {
  const strategy = byId("strategy").value;
  const plan = activePlan();
  const visits = new Map(plan.visits.map((visit, i) => [visit.id, {order: i + 1, arrival_minutes: visit.arrival_minutes}]));
  const features = result.points.features.map(point => ({
    ...point,
    properties: {...point.properties, field_status: FieldWork.status(point.properties.case_key),
      field_observations: FieldWork.entry(point.properties.case_key)?.observations || 0,
      ...(point.properties.area_before_m2 == null ? {} : visits.get(point.properties.id))},
  }));
  if (plan.geometry) features.push({
    type: "Feature", geometry: plan.geometry,
    properties: {strategy, minutes: plan.minutes, walking_m: plan.walking_m, required_unvisited: plan.required_unvisited},
  });
  if (result.route_mode === "network") features.push({
    type: "Feature", geometry: {type: "Point", coordinates: result.start}, properties: {role: "depot"},
  });
  const data = {type: "FeatureCollection", features, dates: result.dates, demo: result.demo,
    plan_id: result.id, inventory_id: result.inventory_id, settings: result.settings,
    survey_sources: result.survey_sources};
  const url = URL.createObjectURL(new Blob([JSON.stringify(data)], {type: "application/geo+json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = `crowntrace-${result.demo ? "simulasi" : "inspeksi"}-${strategy}.geojson`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
};

for (const epoch of ["before", "after"]) {
  byId("project-" + epoch).onchange = () => {
    status("");
    field("date_" + epoch).value = "";
    return loadAreas(epoch);
  };
  byId("area-" + epoch).onchange = () => updateSourceDate(epoch);
  field(epoch).onchange = () => updateSourceDate(epoch);
}
field("budget_min").oninput = () => {
  const value = field("budget_min").valueAsNumber;
  byId("budget-caption").textContent = Number.isFinite(value) ? `${num(value)} menit` : "";
};
form.addEventListener("invalid", event => {
  for (let node = event.target.parentElement; node && node !== form; node = node.parentElement) {
    if (node.tagName === "DETAILS") node.open = true;
  }
}, true);

function renderSetup() {
  const canCompare = uploadMode || projectCount > 0;
  byId("survey-empty").hidden = canCompare;
  byId("survey-pair").hidden = !canCompare;
  byId("plan-options").hidden = !canCompare;
  byId("prepare-link").hidden = uploadMode || !projectCount;
  byId("survey-intro").textContent = uploadMode ?
    "Untuk tiap tanggal, tambahkan poligon tajuk dan layer cakupan GeoJSON WGS84." :
    "Pilih hasil survei dari kebun yang sama.";
  const toggle = byId("toggle-upload");
  toggle.setAttribute("aria-pressed", String(uploadMode));
  toggle.textContent = uploadMode ? "Kembali ke hasil analisis" : "Unggah layer GeoJSON";
  for (const epoch of ["before", "after"]) {
    byId("project-label-" + epoch).hidden = uploadMode;
    byId("files-" + epoch).hidden = !uploadMode;
    showSourceProfile(epoch);
  }
}

byId("toggle-upload").onclick = () => {
  uploadMode = !uploadMode;
  status("");
  for (const epoch of ["before", "after"]) updateSourceDate(epoch);
  renderSetup();
};
for (const [key, [name, color]] of Object.entries(statuses)) {
  byId("status-filter").append(option(key, name));
  const item = document.createElement("span");
  const dot = document.createElement("i");
  dot.style.background = color;
  item.append(dot, name);
  byId("plan-legend").append(item);
}
json("/api/projects").then(({projects}) => {
  const available = projects.filter(item => (item.geotiff_areas ?? item.areas) > 0);
  projectCount = available.length;
  renderSetup();
  for (const epoch of ["before", "after"]) {
    const select = byId("project-" + epoch);
    for (const project of available) select.append(option(project.id, project.name));
  }
  const linked = new URLSearchParams(window.location?.search || "");
  const project = linked.get("project");
  if (!uploadMode && available.some(item => item.id === project) && !byId("project-before").value) {
    byId("project-before").value = project;
    return loadAreas("before", linked.get("area"));
  }
}).catch(() => {
  renderSetup();
  status("Riwayat proyek tidak dapat dimuat. Kamu masih bisa mengunggah layer atau mencoba contoh.", true);
});
refreshSavedPlans().catch(() => status("Riwayat rencana belum dapat dimuat.", true));
