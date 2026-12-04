"use strict";

const $ = id => document.getElementById(id);
const canvas = $("map");
const context = canvas.getContext("2d");
const activeStates = new Set(["queued", "running", "mapping", "pausing"]);
const format = new Intl.NumberFormat("id-ID");
const fractional = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 3});
const percent = new Intl.NumberFormat("id-ID", {style: "percent", maximumFractionDigits: 1});
const visualLabels = {Healthy: "Tampak sehat", Yellow: "Tampak menguning", Dead: "Tampak mati",
  Small: "Tajuk kecil", Unassigned: "Belum dinilai"};
const labels = Object.keys(visualLabels);
let project = null, areas = [], staged = [], view = null, area = null, mapImage = null, maskImage = null;
let busy = false, ready = false, jobTimer, epoch = 0, mapRequest = 0, previewUrl = "";
let selected = null, mode = "select", road = [], cursor = null, zoom = 1;
let lastInput = "";
let demo = null;
let surveyDemo = null, surveyLayer = null, readingLayer = false;
let drag = null;
let savedProjects = [], areaCounts = {};
let areaStats = {}, chartLabel = null;
let resultRevision = 0;
let initializing = true;
let uploading = false, loadingMap = false;
let ringMotion, zoomMotion;

function notice(message, error = false) {
  $("message").hidden = !message;
  $("message").textContent = message;
  $("message").dataset.error = String(error);
}

async function api(url, options) {
  const res = await fetch(url, options);
  const value = await res.json().catch(() => ({}));
  if (!res.ok) throw Error(value.detail || "Terjadi kesalahan saat memuat data CrownTrace.");
  return value;
}

function post(url, data = {}) {
  return api(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)});
}

const base = () => "/api/projects/" + project.id;
const descriptor = file => ({name: file.name, size: file.size});
const imageFile = file => /\.(jpg|jpeg|png|avif)$/i.test(file.name);
const processing = () => project && activeStates.has(project.status);
const singleRaster = () => !project && staged.length === 1 && /\.tiff?$/i.test(staged[0].name);
const readyRaster = () => project?.status === "ready" && project.files.length === 1 &&
  project.files[0].kind === "geotiff" && project.files[0].status === "uploaded";
const drawScope = () => singleRaster() ? !surveyLayer :
  project?.files.length === 1 && project.files[0].kind === "geotiff" && !project.files[0].has_blocks;

function formatDuration(milliseconds, live = false) {
  if (!Number.isFinite(milliseconds)) return "Belum tercatat";
  const seconds = Math.floor(milliseconds / 1000);
  if (!live && milliseconds < 1000) return (milliseconds < 1 ? "<1" : format.format(milliseconds)) + " ms";
  if (seconds < 60) return (live ? format.format(seconds) : fractional.format(milliseconds / 1000)) + " dtk";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return format.format(minutes) + " mnt " + format.format(seconds % 60) + " dtk";
  return format.format(Math.floor(minutes / 60)) + " jam " + format.format(minutes % 60) + " mnt";
}

function choice(icon, title, detail, current, action) {
  const button = document.createElement("button");
  const text = document.createElement("span");
  const heading = document.createElement("strong");
  const description = document.createElement("small");
  button.type = "button";
  button.className = "choice";
  button.setAttribute("aria-current", String(current));
  button.onclick = action;
  heading.textContent = title;
  description.textContent = detail;
  text.append(heading, description);
  button.append(traceIcon(icon), text);
  return button;
}

function updateProject(next) {
  project = next;
  const url = new URL(location.href);
  if (next) url.searchParams.set("project", next.id);
  else url.searchParams.delete("project");
  history.replaceState(null, "", url);
  $("project-title").textContent = next ? next.name : "Dashboard";
  $("project-detail").textContent = next
    ? format.format(next.succeeded) + " citra selesai · " + format.format(next.duplicates) + " duplikat berkas"
    : "Unggah citra untuk mulai menghitung pohon.";
  $("uploaded").replaceChildren(...(next?.files || []).map(file => {
    const li = document.createElement("li");
    const status = {
      done: format.format(file.trees ?? 0) + " kandidat", duplicate: "duplikat",
      error: file.error || "gagal", waiting: "unggahan belum lengkap",
      uploaded: "siap diproses", processing: "sedang diproses",
    }[file.status];
    const duration = Number.isFinite(file.analysis_ms) && file.status === "done" ? " · " + formatDuration(file.analysis_ms) : "";
    li.textContent = file.name + " · " + (status || file.status) + duration;
    return li;
  }));
  const time = $("result-time");
  time.textContent = formatDuration(next?.analysis_ms);
  time.title = Number.isFinite(next?.analysis_ms) ? fractional.format(next.analysis_ms) + " ms" : "Durasi belum tercatat untuk proyek ini";
  controls();
}

function controls() {
  const working = busy || processing();
  const uploadedRaster = readyRaster();
  $("new-project").disabled = Boolean(busy);
  $("open-projects").disabled = Boolean(busy);
  $("areas").querySelectorAll("button").forEach(button => { button.disabled = Boolean(busy); });
  $("files").disabled = Boolean(working || uploadedRaster);
  $("drop").hidden = Boolean(uploadedRaster);
  $("pick-from-map").hidden = Boolean(working || uploadedRaster || loadingMap || staged.length || view);
  $("picker-label").textContent = project?.waiting ? "Pilih sisa citra" : project ? "Tambah citra" : "Pilih citra";
  $("run").disabled = Boolean(working || !ready || (!staged.length && !uploadedRaster) || readingLayer ||
    (surveyLayer && !surveyLayer.selected.size));
  $("run").setAttribute("aria-busy", String(initializing || Boolean(processing()) || (busy && project?.status === "uploading")));
  $("run").textContent = initializing ? "Menyiapkan Dashboard…" : processing() ? "Memproses citra…" :
    project?.waiting ? "Lanjutkan unggahan" : drawScope() && (singleRaster() || uploadedRaster) ? "Pratinjau & pilih area" :
    project && !uploadedRaster ? "Analisis tambahan" : "Hitung pohon";
  $("name-row").hidden = Boolean(project);
  $("example").hidden = !demo || Boolean(project) || staged.length > 0;
  $("example").disabled = Boolean(working);
  $("orthomosaic-example").hidden = !surveyDemo || Boolean(project) || staged.length > 0;
  $("orthomosaic-example").disabled = Boolean(working);
  $("survey-scope").hidden = !singleRaster();
  $("survey-layer").disabled = Boolean(working || readingLayer);
  $("survey-selection").disabled = Boolean(working || readingLayer);
  $("job").hidden = !project;
  $("file-history").hidden = !project?.total;
  $("retry").hidden = !project || Boolean(uploadedRaster) || !["partial", "paused", "ready"].includes(project.status) || Boolean(project.waiting);
  $("retry").disabled = Boolean(working || !ready);
  $("discard").hidden = !project?.waiting;
  $("discard").disabled = Boolean(working);
  $("job-progress").max = Math.max(project?.total || 1, 1);
  $("job-progress").value = project?.processed || 0;
  $("job-status").textContent = project
    ? (project.current ? project.phase + " · " + project.current : project.phase)
    : "";
  updateMapLoading();
  for (const id of ["select-mode", "add-mode", "road-mode", "move-mode", "remove-point", "gis-file"]) $(id).disabled = Boolean(working);
  $("undo").disabled = Boolean(working || !view?.can_undo);
  $("save-road").disabled = Boolean(working || road.length < 2);
  $("editor").hidden = !view || $("map-scroll").hidden;
  $("jump-to-results").hidden = $("result-overview").hidden || mode === "road";
  const inspector = $("point-inspector");
  inspector.inert = inspector.hidden = $("editor").hidden || !selected || Boolean(processing()) || uploading || loadingMap;
  $("edit-rail").hidden = $("layer-panel").hidden = $("editor").hidden;
  const index = areas.indexOf(area);
  $("area-navigation").hidden = index < 0 || areas.length < 2 || $("map-scroll").hidden;
  $("area-position").textContent = index < 0 ? "" : (index + 1) + " / " + areas.length;
  $("previous-area").disabled = Boolean(busy || index <= 0);
  $("next-area").disabled = Boolean(busy || index >= areas.length - 1);
  $("zoom-out").disabled = zoom === 1;
  $("zoom-in").disabled = zoom >= 6;
  $("zoom-level").textContent = format.format(Math.round(zoom * 100)) + "%";
}

function updateMapLoading() {
  const analyzing = Boolean(processing());
  const visible = uploading || analyzing || loadingMap;
  const overlay = $("map-loading");
  overlay.inert = overlay.hidden = !visible;
  $("map-frame").setAttribute("aria-busy", String(visible));
  $("map-scroll").inert = visible;
  if (!visible) return;
  const title = uploading ? "Mengunggah citra" : analyzing ? "Menganalisis kebun" : "Memuat peta hasil";
  const stage = uploading ? "Menyiapkan berkas untuk analisis" : analyzing ? project.phase : "Menyiapkan layer dan hitungan";
  $("loading-title").textContent = title;
  $("loading-stage").textContent = analyzing && project.current ? stage + " · " + project.current : stage;
  const time = $("loading-time");
  time.hidden = !analyzing || !Number.isFinite(project.analysis_elapsed_ms);
  if (!time.hidden) time.textContent = "Waktu berjalan " + formatDuration(project.analysis_elapsed_ms, true);
  const progress = $("loading-progress");
  progress.max = Math.max(project?.total || 1, 1);
  if (analyzing && project.status === "running") {
    progress.value = project.processed;
    $("loading-count").textContent = project.processed + " dari " + project.total + " citra selesai";
  } else if (uploading && project?.total) {
    progress.value = project.uploaded;
    $("loading-count").textContent = project.uploaded + " dari " + project.total + " citra terunggah";
  } else {
    progress.removeAttribute("value");
    $("loading-count").textContent = "";
  }
}

function choose(files) {
  if (busy || processing() || readyRaster()) return;
  const rejected = [];
  const remaining = project?.waiting || (300 - (project?.total || 0));
  for (const file of files) {
    const limit = imageFile(file) ? 32 * 1024 ** 2 : 12 * 1024 ** 3;
    const matches = !project?.waiting || project.files.some(slot => slot.status === "waiting" && slot.name === file.name && slot.size === file.size);
    // Identically named files can be legitimate outputs from different flights. SHA-256 is checked on the server.
    if (!matches || !(/\.(jpg|jpeg|png|avif|tiff?)$/i.test(file.name)) || !file.size || file.size > limit || staged.length >= remaining) {
      rejected.push(file.name);
    } else {
      staged.push(file);
      lastInput = file.name;
    }
  }
  renderStaged();
  if (staged.length) preview(staged[staged.length - 1]);
  if (rejected.length) notice(rejected.length + " berkas dilewati. Periksa format, ukuran, dan slot unggahan.", true);
  else notice("");
}

function renderStaged() {
  if (surveyLayer && (!singleRaster() || surveyLayer.raster !== staged[0])) {
    surveyLayer = null;
    renderSurveyLayer();
  }
  $("pending-list").replaceChildren(...staged.map((file, index) => {
    const row = document.createElement("div");
    row.className = "pending-item";
    const name = document.createElement("span");
    name.textContent = file.name;
    const see = document.createElement("button");
    see.className = "button quiet";
    see.type = "button";
    see.textContent = "Lihat";
    see.onclick = () => preview(file);
    const remove = document.createElement("button");
    remove.className = "button quiet";
    remove.type = "button";
    remove.textContent = "Hapus";
    remove.setAttribute("aria-label", "Lepas " + file.name + " dari pilihan");
    remove.onclick = () => {
      if (busy) return;
      staged.splice(index, 1);
      renderStaged();
      if (staged.length) preview(staged[staged.length - 1]);
      else if (view && mapImage) showMap();
      else emptyMap();
    };
    row.append(name, see, remove);
    return row;
  }));
  controls();
}

function renderSurveyLayer() {
  $("survey-selection").hidden = !surveyLayer;
  const choices = $("survey-options");
  choices.replaceChildren();
  if (!surveyLayer) {
    $("survey-layer-name").textContent = "Pilihan area tersedia setelah pratinjau dimuat.";
    controls();
    return;
  }
  const layer = surveyLayer;
  const updateSelection = () => {
    $("survey-layer-name").textContent = layer.selected.size
      ? layer.name + " · " + layer.selected.size + " dari " + layer.features.length + " blok dipilih"
      : "Pilih minimal satu blok untuk mulai.";
    controls();
  };
  layer.features.forEach((feature, index) => {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = layer.selected.has(index);
    box.onchange = () => {
      if (box.checked) layer.selected.add(index);
      else layer.selected.delete(index);
      updateSelection();
    };
    label.append(box, feature.properties.name);
    choices.append(label);
  });
  updateSelection();
}

async function readSurveyLayer(file) {
  const raster = staged[0];
  if (!singleRaster()) return;
  readingLayer = true;
  controls();
  try {
    if (file.size > 240000) throw Error("Sederhanakan layer GeoJSON hingga di bawah 240 kB.");
    const data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
    if (data?.type !== "FeatureCollection" || data.crs || !Array.isArray(data.features) ||
        data.features.length < 1 || data.features.length > 500) {
      throw Error("Gunakan GeoJSON WGS84 dengan 1–500 poligon blok.");
    }
    const features = data.features.map((feature, index) => {
      if (feature?.type !== "Feature" || !["Polygon", "MultiPolygon"].includes(feature.geometry?.type)) {
        throw Error("Setiap batas blok harus berupa poligon.");
      }
      const name = feature.properties?.name || feature.properties?.nama || feature.id || ("Blok " + (index + 1));
      return {type: "Feature", properties: {name: String(name)}, geometry: feature.geometry};
    });
    if (!singleRaster() || staged[0] !== raster) return;
    surveyLayer = {raster, name: file.name, features, selected: new Set(features.map((_, index) => index))};
    renderSurveyLayer();
    notice("");
  } catch (error) {
    if (singleRaster() && staged[0] === raster) notice(error.message, true);
  } finally {
    readingLayer = false;
    controls();
  }
}

function releasePreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = "";
  $("user-preview").removeAttribute("src");
}

function emptyMap() {
  zoomMotion?.cancel();
  releasePreview();
  $("map-title").textContent = "Pratinjau citra";
  $("map-caption").textContent = "Pilih citra di panel unggahan.";
  $("map-caption").removeAttribute("title");
  $("map-help").textContent = "Citra yang kamu pilih akan tampil di sini.";
  $("map-empty").hidden = false;
  $("user-preview").hidden = $("show-result").hidden = true;
  $("map-scroll").hidden = $("map-tools").hidden = true;
  controls();
}

function preview(file) {
  zoomMotion?.cancel();
  releasePreview();
  $("map-title").textContent = file.name;
  $("map-caption").textContent = "Citra asli · menunggu hasil analisis";
  $("map-caption").removeAttribute("title");
  $("map-scroll").hidden = $("map-tools").hidden = true;
  $("show-result").hidden = !view || !mapImage;
  $("user-preview").hidden = !imageFile(file);
  $("map-empty").hidden = imageFile(file);
  $("map-help").textContent = singleRaster()
    ? "Buka pratinjau untuk melihat ortomosaik sebelum analisis."
    : "Pratinjau GeoTIFF tersedia setelah analisis.";
  if (imageFile(file)) {
    previewUrl = URL.createObjectURL(file);
    $("user-preview").src = previewUrl;
  }
  controls();
}

function readImage(url) {
  const img = new Image();
  img.src = url;
  return img.decode().then(() => img);
}

$("user-preview").onerror = () => {
  if (!previewUrl) return;
  $("user-preview").hidden = true;
  $("map-empty").hidden = false;
  $("map-help").textContent = "Pratinjau tidak bisa dibuka. Periksa format citra atau lihat hasil setelah dianalisis.";
};

function renderProjects() {
  const query = $("project-search").value.trim().toLocaleLowerCase("id");
  const matches = savedProjects.filter(item => item.name.toLocaleLowerCase("id").includes(query));
  const buttons = matches.map(item => {
    const status = {
      done: "Selesai", partial: "Selesai sebagian", paused: "Dijeda", ready: "Siap diproses",
      uploading: "Menunggu unggahan", running: "Sedang diproses", queued: "Dalam antrean",
      mapping: "Menyusun peta", pausing: "Menjeda",
    }[item.status] || "Tersimpan";
    const button = choice("folder", item.name, format.format(item.total) + " citra · " + status,
      project?.id === item.id, () => {
        $("project-dialog").close();
        openProject(item.id);
      });
    button.append(traceIcon("right"));
    return button;
  });
  if (!buttons.length) {
    const empty = document.createElement("p");
    empty.textContent = query ? "Tidak ada proyek yang cocok." : "Proyek yang sudah menerima citra akan tampil di sini.";
    buttons.push(empty);
  }
  $("projects").replaceChildren(...buttons);
}

async function refreshProjects() {
  const {projects} = await api("/api/projects");
  savedProjects = projects.filter(item => item.total > 0);
  renderProjects();
}

function schedule() {
  clearTimeout(jobTimer);
  if (processing()) jobTimer = setTimeout(() => poll(epoch), 1050);
}

async function poll(token) {
  try {
    const current = await api(base());
    if (token !== epoch) return;
    updateProject(current);
    if (!processing()) {
      await loadResults(token, true);
      if (token === epoch) await refreshProjects();
    }
    if (token === epoch) schedule();
  } catch (error) {
    if (token !== epoch) return;
    notice("Koneksi lokal terganggu. Mencoba memuat progres kembali.", true);
    jobTimer = setTimeout(() => poll(token), 2500);
  }
}

async function run() {
  if ($("run").disabled) return;
  const pickScope = drawScope() && (singleRaster() || readyRaster() || project?.waiting);
  busy = true;
  uploading = !readyRaster();
  $("completion-status").textContent = "";
  controls();
  notice("");
  if (matchMedia("(max-width: 760px)").matches) $("result-map").scrollIntoView({block: "start"});
  try {
    if (!project) {
      const payload = {name: $("name").value, files: staged.map(descriptor)};
      if (surveyLayer) payload.blocks = {type: "FeatureCollection",
        features: surveyLayer.features.filter((_, index) => surveyLayer.selected.has(index))};
      updateProject(await post("/api/projects", payload));
    }
    else if (!project.waiting && !readyRaster()) updateProject(await post(base() + "/append", {files: staged.map(descriptor)}));
    for (const slot of project.files.filter(file => file.status === "waiting")) {
      const index = staged.findIndex(file => file.name === slot.name && file.size === slot.size);
      if (index < 0) continue;
      updateProject(await api(base() + "/files/" + slot.id, {
        method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: staged[index],
      }));
      staged.splice(index, 1);
      renderStaged();
    }
    if (project.waiting) throw Error("Pilih ulang berkas yang tersisa untuk melanjutkan unggahan.");
    uploading = false;
    if (pickScope) {
      loadingMap = true;
      controls();
      await scopeEditor.open(base() + "/ortho.png");
      return;
    }
    updateProject(await post(base() + "/start"));
    if (processing()) schedule();
    else await loadResults(epoch, true);
  } catch (error) {
    notice(error.message, true);
  } finally {
    uploading = false;
    loadingMap = false;
    busy = false;
    controls();
  }
}

const scopeEditor = createScopeEditor(async rings => {
  busy = true;
  controls();
  try {
    updateProject(await post(base() + "/scope", {rings}));
    schedule();
  } finally {
    busy = false;
    controls();
  }
});

async function projectAction(action) {
  if (busy || !project) return;
  busy = true;
  controls();
  try {
    updateProject(await post(base() + "/" + action));
    notice("");
    if (processing()) schedule();
    else await loadResults(epoch, true);
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    controls();
  }
}

async function openProject(id) {
  const token = ++epoch;
  clearTimeout(jobTimer);
  staged = [];
  surveyLayer = null;
  renderSurveyLayer();
  lastInput = "";
  areas = [];
  areaCounts = {};
  areaStats = {};
  chartLabel = null;
  ringMotion?.cancel();
  $("class-ring").style.removeProperty("background");
  view = area = mapImage = maskImage = null;
  ++mapRequest;
  loadingMap = false;
  $("completion-status").textContent = "";
  $("area-panel").hidden = $("exports").hidden = $("result-overview").hidden = true;
  $("result-scope").replaceChildren();
  $("layer-panel").before($("upload-panel"));
  $("exports").open = false;
  $("count").textContent = "—";
  $("areas").replaceChildren();
  $("block-counts").replaceChildren();
  $("survey-info").hidden = true;
  emptyMap();
  renderStaged();
  if (!id) {
    updateProject(null);
    $("name").value = "";
    notice("");
    return;
  }
  notice("");
  updateProject(null);
  busy = true;
  controls();
  try {
    const current = await api("/api/projects/" + id);
    if (token !== epoch) return;
    updateProject(current);
    if (readyRaster()) {
      $("map-title").textContent = current.files[0].name;
      $("map-help").textContent = "Ortomosaik sudah diunggah. Buka pratinjau untuk melanjutkan.";
    }
    await loadResults(token);
    if (token === epoch) schedule();
  } catch (error) {
    notice(error.message, true);
  } finally {
    if (token === epoch) {
      busy = false;
      controls();
    }
  }
}

async function loadResults(token, justFinished = false) {
  const result = await api(base() + "/result");
  if (token !== epoch) return;
  areas = result.areas.filter(item => item.id);
  if (!areas.length) {
    $("area-panel").hidden = $("exports").hidden = $("result-overview").hidden = true;
    if (justFinished) {
      emptyMap();
      notice(project.phase || "Belum ada area yang bisa dipetakan. Periksa status berkas pada panel citra.", project.status === "partial");
    }
    return;
  }
  $("result-areas").textContent = format.format(areas.length);
  $("result-images").textContent = format.format(project.succeeded);
  $("result-total").textContent = "—";
  $("result-overview").hidden = false;
  $("result-charts").hidden = true;
  $("chart-status").hidden = false;
  $("chart-status").textContent = "Memuat rincian inventaris…";
  $("result-scope").disabled = true;
  $("area-panel").hidden = $("exports").hidden = false;
  $("area-panel").after($("upload-panel"));
  $("export-links").replaceChildren(...Object.entries({
    layers: "Layer peta (ZIP)", xlsx: "Rekap Excel", pdf: "Laporan PDF", docx: "Laporan Word",
  }).map(([format, name]) => {
    const link = document.createElement("a");
    link.href = base() + "/export/" + format;
    link.download = "";
    link.append(traceIcon(format === "layers" ? "layers" : "file"), name);
    link.onclick = async event => {
      event.preventDefault();
      dismissExports(true);
      notice("Menyiapkan " + name.toLocaleLowerCase("id") + "…");
      try {
        const response = await fetch(link.href);
        if (!response.ok) {
          const error = await response.json().catch(() => ({}));
          throw Error(error.detail || "Ekspor belum berhasil.");
        }
        const url = URL.createObjectURL(await response.blob());
        const download = document.createElement("a");
        download.href = url;
        download.download = format === "layers" ? "CrownTrace-layer.zip" : "CrownTrace-inventaris." + format;
        download.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        notice(name + " siap diunduh.");
      } catch (error) {
        notice(error.message, true);
      }
    };
    return link;
  }));
  const next = areas.find(item => lastInput && item.source_files.includes(lastInput)) ||
    areas.find(item => item.id === area?.id) || areas[0];
  if (!processing()) lastInput = "";
  renderAreas(next.id);
  await refreshCounts(openArea(next.id, !processing() || !previewUrl));
  if (justFinished && token === epoch && view && !$("map-scroll").hidden && !processing()) {
    $("completion-status").textContent = project.status === "partial"
      ? "Peta tersedia. Sebagian citra perlu ditinjau." : "Analisis selesai. Peta dan ringkasan tersedia.";
    if (matchMedia("(max-width: 760px)").matches && !$("project-dialog").open && !$("help-dialog").open) {
      $("result-map").scrollIntoView({block: "start"});
    }
  }
}

function renderAreas(current = area?.id) {
  const list = $("areas");
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.area : "";
  list.replaceChildren(...areas.map(item => {
    const detail = item.images > 1 ? item.images + " citra tersambung" : (item.source_files[0] || "Satu area");
    const button = choice("map", item.name, detail, current === item.id, () => openArea(item.id));
    button.dataset.area = item.id;
    button.disabled = Boolean(busy);
    if (Number.isFinite(areaCounts[item.id])) {
      const count = document.createElement("span");
      count.className = "area-count";
      count.textContent = format.format(areaCounts[item.id]);
      count.setAttribute("aria-label", count.textContent + " pohon");
      button.append(count);
    }
    return button;
  }));
  if (focused) [...list.children].find(button => button.dataset.area === focused)?.focus({preventScroll: true});
}

function pointLabel(point) {
  const label = point.visual_label || point.label;
  return point.source !== "manual" && Object.hasOwn(visualLabels, label) ? label : "Unassigned";
}

function areaBreakdown(item, total, inventory) {
  const classes = Object.fromEntries(labels.map(label => [label, 0]));
  if (inventory) {
    let masks = 0, manual = 0;
    for (const point of inventory.points) {
      classes[pointLabel(point)]++;
      masks += Number(Boolean(point.mask || point.rings?.length));
      manual += Number(point.source === "manual");
    }
    return {total: inventory.points.length, classes, masks, manual};
  }
  for (const label of labels) {
    if (label !== "Unassigned") classes[label] = item.visual_counts?.[label] || 0;
  }
  classes.Unassigned = Math.max(0, total - Object.values(classes).reduce((sum, count) => sum + count, 0));
  return {total, classes, masks: item.displayed_masks || 0, manual: 0};
}

async function refreshCounts(mapOpening) {
  const token = epoch;
  const revision = ++resultRevision;
  const note = areas.length > 1 ? "Area terpisah bisa memuat pohon yang sama." :
    "Koreksi titik di peta untuk memperbarui hitungan.";
  $("area-note").textContent = note;
  try {
    const url = base() + "/inventory";
    const [counts] = await Promise.all([api(url + "?summary=1"), mapOpening]);
    if (token !== epoch || revision !== resultRevision) return;
    areaCounts = counts;
    const total = areas.reduce((sum, item) => sum + (counts[item.id] ?? 0), 0);
    $("result-total").textContent = format.format(total);
    renderAreas();

    // Saved summaries contain original counts. After edits, use the same points drawn on the map.
    const active = view;
    const stats = {};
    const detailed = [];
    for (const item of areas) {
      if (active?.id === item.id && (active.revision || !item.visual_counts)) {
        stats[item.id] = areaBreakdown(item, counts[item.id], active);
      } else if (active?.revision === 0 && item.visual_counts && counts[item.id] === item.displayed_candidates) {
        stats[item.id] = areaBreakdown(item, counts[item.id]);
      } else {
        detailed.push(item);
      }
    }
    for (let start = 0; start < detailed.length; start += 5) {
      await Promise.all(detailed.slice(start, start + 5).map(async item => {
        const inventory = await api(url + "?area=" + item.id);
        stats[item.id] = areaBreakdown(item, counts[item.id], inventory);
      }));
      if (token !== epoch || revision !== resultRevision) return;
    }
    areaStats = stats;
    renderCharts();
  } catch {
    if (token !== epoch || revision !== resultRevision) return;
    $("area-note").textContent = note + " Rekap proyek belum berhasil dimuat.";
    $("result-charts").hidden = true;
    $("result-scope").disabled = true;
    $("chart-status").hidden = false;
    $("chart-status").textContent = "Rincian grafik belum berhasil dimuat. Buka kembali proyek untuk mencoba lagi.";
  }
}

function renderCharts() {
  const scope = $("result-scope");
  const current = scope.value;
  scope.replaceChildren(new Option("Semua area", ""), ...areas.map(item => new Option(item.name, item.id)));
  scope.value = Object.hasOwn(areaStats, current) ? current : "";
  scope.disabled = areas.length < 2;
  const largest = Math.max(1, ...areas.map(item => areaStats[item.id].total));
  $("area-chart").replaceChildren(...areas.map(item => {
    const button = document.createElement("button");
    const name = document.createElement("span");
    const count = document.createElement("strong");
    const bar = document.createElement("span");
    const total = areaStats[item.id].total;
    button.type = "button";
    button.dataset.area = item.id;
    name.textContent = item.name;
    count.textContent = format.format(total) + " pohon";
    bar.className = "area-chart-bar";
    bar.style.setProperty("--length", 100 * total / largest + "%");
    bar.setAttribute("aria-hidden", "true");
    button.append(name, count, bar);
    button.onclick = () => {
      scope.value = scope.value === item.id ? "" : item.id;
      renderClassChart();
    };
    return button;
  }));
  $("chart-area-note").hidden = areas.length < 2;
  $("chart-status").hidden = true;
  $("result-charts").hidden = false;
  renderClassChart();
}

function renderClassChart() {
  const scope = $("result-scope").value;
  const series = scope ? [areaStats[scope]] : Object.values(areaStats);
  const classes = Object.fromEntries(labels.map(label => [label, series.reduce((sum, item) => sum + item.classes[label], 0)]));
  const total = series.reduce((sum, item) => sum + item.total, 0);
  const masks = series.reduce((sum, item) => sum + item.masks, 0);
  const manual = series.reduce((sum, item) => sum + item.manual, 0);
  if (!classes[chartLabel]) chartLabel = null;
  $("class-description").textContent = !total ? "Belum ada pohon pada cakupan ini." : classes.Unassigned === total
    ? "Tidak ada label visual pada hasil ini. Hitungan pohon tetap tersedia."
    : "Perkiraan dari citra yang perlu dicek di lapangan. Pilih label untuk menyorot titiknya di peta.";
  $("chart-coverage").textContent = format.format(masks) + " dengan kontur tajuk" +
    (manual ? " · " + format.format(manual) + " titik koreksi" : "");
  const legend = $("class-legend");
  legend.replaceChildren(...labels.filter(label => classes[label] > 0).map(label => {
    const button = document.createElement("button");
    const dot = document.createElement("span");
    const name = document.createElement("span");
    const value = document.createElement("strong");
    button.type = "button";
    button.dataset.label = label;
    dot.className = "class-dot";
    dot.setAttribute("aria-hidden", "true");
    name.textContent = visualLabels[label];
    value.textContent = format.format(classes[label]) + " · " + percent.format(classes[label] / total);
    button.append(dot, name, value);
    button.onclick = () => {
      chartLabel = chartLabel === label ? null : label;
      updateHighlight();
    };
    return button;
  }));
  for (const button of $("area-chart").children) {
    button.setAttribute("aria-pressed", String(button.dataset.area === scope));
  }
  function updateHighlight() {
    let position = 0;
    const segments = labels.filter(label => classes[label]).map(label => {
      const start = position;
      position += 100 * classes[label] / total;
      const color = "var(--class-" + label + ")";
      const fill = chartLabel && label !== chartLabel ? `color-mix(in srgb, ${color} 24%, var(--soft))` : color;
      return `${fill} ${start}% ${position}%`;
    });
    const ring = $("class-ring");
    const previous = ring.style.background;
    ring.style.background = segments.length ? `conic-gradient(${segments.join(", ")})` : "var(--soft)";
    if (previous && previous !== ring.style.background && !reducedMotion.matches) {
      const fade = $("ring-fade");
      ringMotion?.cancel();
      fade.style.background = previous;
      ringMotion = fade.animate([{opacity: 1}, {opacity: 0}], {duration: 300, easing: "ease-out"});
    }
    $("ring-number").textContent = format.format(chartLabel ? classes[chartLabel] : total);
    $("ring-label").textContent = chartLabel ? percent.format(classes[chartLabel] / total) : "catatan pohon";
    for (const button of legend.children) {
      button.setAttribute("aria-pressed", String(button.dataset.label === chartLabel));
    }
    draw();
  }
  updateHighlight();
}

async function openArea(id, reveal = true) {
  const next = areas.find(item => item.id === id);
  if (!next) return;
  const token = ++mapRequest;
  if (reveal) {
    loadingMap = true;
    controls();
  }
  try {
    const [result, image, mask] = await Promise.all([
      api(base() + "/inventory?area=" + id), readImage(next.files["original.jpg"]),
      next.files["crowns.png"] ? readImage(next.files["crowns.png"]).catch(() => null) : null,
    ]);
    if (token !== mapRequest) return;
    view = result;
    area = next;
    mapImage = image;
    maskImage = mask;
    $("toggle-crowns").checked = !maskImage || view.mask_current;
    mode = "select";
    selected = cursor = null;
    road = [];
    zoom = 1;
    renderAreas(id);
    if (reveal) showMap();
    else $("show-result").hidden = false;
    refreshView();
  } catch (error) {
    if (token === mapRequest) {
      notice(error.message, true);
      $("map-help").textContent = "Peta belum bisa ditampilkan. Pilih area untuk mencoba lagi.";
    }
  } finally {
    if (token === mapRequest) {
      loadingMap = false;
      controls();
    }
  }
}

function showMap() {
  if (!view || !mapImage) return;
  zoomMotion?.cancel();
  releasePreview();
  $("map-empty").hidden = $("user-preview").hidden = $("show-result").hidden = true;
  $("map-scroll").hidden = $("map-tools").hidden = false;
  $("map-title").textContent = area.name;
  $("map-caption").textContent = area.mode === "geotiff" ? "Peta berkoordinat" :
    area.images > 1 ? area.images + " foto tersambung · skala relatif" : area.source_files[0];
  $("map-caption").title = $("map-caption").textContent;
  const factor = Math.min(1, 1900 / Math.max(view.width, view.height));
  canvas.width = Math.max(1, Math.round(view.width * factor));
  canvas.height = Math.max(1, Math.round(view.height * factor));
  fit();
  draw();
  refreshMode();
  controls();
}

function refreshView() {
  $("count").textContent = format.format(view.points.length);
  $("gis-settings").hidden = !view.geographic;
  $("blocks-label").hidden = !view.blocks.length;
  $("survey-info").hidden = !view.geographic;
  if (view.geographic) {
    const rows = [["Resolusi raster", format.format(area.width) + " × " + format.format(area.height) + " px"],
      ["Sistem koordinat", area.crs || "Tercatat pada raster"],
      ["Cakupan citra valid", fractional.format(area.covered_ha) + " ha"]];
    if (Number.isFinite(area.survey_model?.processed_tiles)) rows.push(["Jendela yang dibaca",
      format.format(area.survey_model.processed_tiles) + " / " + format.format(area.survey_model.tile_count)]);
    const pairs = entries => entries.flatMap(([key, value]) => {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = key;
      dd.textContent = value;
      return [dt, dd];
    });
    $("survey-facts").replaceChildren(...pairs(rows));
    $("survey-map-note").textContent = (area.restrict_to_blocks
      ? "Deteksi dibatasi ke blok yang dipilih. Persentase di bawah diukur saat analisis."
      : "Deteksi mencakup seluruh raster. Luas diukur dari piksel valid.") +
      (/(?:MOPAD_DEMO|DEMO_MOPAD)/i.test(area.source_files[0]) ? " Koordinat citra contoh bersifat demonstrasi." : "");
    $("survey-coverage").replaceChildren(...pairs(area.restrict_to_blocks ? area.survey_blocks.map(block =>
      [block.block, fractional.format(block.covered_ha) + " ha · " + percent.format(block.coverage_pct / 100)]) : []));
  }
  const totals = new Map(view.blocks.map(block => [block.name, 0]));
  for (const point of view.points) {
    const key = point.block || (view.blocks.length ? "Di luar blok" : "Seluruh area");
    totals.set(key, (totals.get(key) || 0) + 1);
  }
  if (!totals.size) totals.set("Seluruh area", 0);
  $("block-counts").replaceChildren(...[...totals].flatMap(([name, count]) => {
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = name;
    dd.textContent = format.format(count);
    return [dt, dd];
  }));
  $("mask-label").hidden = !maskImage && !view.points.some(point => point.rings?.length);
  $("mask-name").textContent = maskImage && !view.mask_current ? "Tajuk AI asli" : "Tajuk";
  $("mask-warning").hidden = !maskImage || view.mask_current;
  if (view.unresolved) notice(view.unresolved + " koreksi tidak bisa dicocokkan setelah susun ulang peta. Tinjau marker di area ini.", true);
  controls();
  refreshMode();
  draw();
}

function fit() {
  if (!view || $("map-scroll").hidden) return;
  const parent = $("map-scroll");
  const factor = Math.min(parent.offsetWidth / canvas.width, parent.offsetHeight / canvas.height);
  canvas.style.width = Math.floor(canvas.width * factor * zoom) + "px";
  canvas.style.height = Math.floor(canvas.height * factor * zoom) + "px";
}

function draw() {
  if (!view || !mapImage || $("map-scroll").hidden) return;
  const sx = canvas.width / view.width, sy = canvas.height / view.height;
  context.drawImage(mapImage, 0, 0, canvas.width, canvas.height);
  function line(points) {
    points.forEach(([x, y], i) => i ? context.lineTo(x * sx, y * sy) : context.moveTo(x * sx, y * sy));
  }
  if ($("toggle-crowns").checked) {
    if (maskImage) context.drawImage(maskImage, 0, 0, canvas.width, canvas.height);
    context.fillStyle = "#92f0a060";
    context.strokeStyle = "#c7ffae";
    context.lineWidth = 1.3;
    for (const point of view.points) {
      if (!point.rings?.length) continue;
      context.beginPath();
      for (const ring of point.rings) { line(ring); context.closePath(); }
      context.fill("evenodd"); context.stroke();
    }
  }
  context.strokeStyle = "#fff5ca";
  context.lineWidth = 1.4;
  for (const block of $("toggle-blocks").checked ? view.blocks : []) {
    context.beginPath();
    for (const polygon of block.polygons) for (const ring of polygon) { line(ring); context.closePath(); }
    context.stroke();
  }
  if ($("toggle-roads").checked || mode === "road") {
    for (const path of [...view.roads.map(item => item.path), road]) {
      if (!path.length) continue;
      context.beginPath();
      line(path);
      context.strokeStyle = "#12303a";
      context.lineWidth = 6;
      context.stroke();
      context.strokeStyle = "#87e7ff";
      context.lineWidth = 3;
      context.stroke();
    }
  }
  const radius = Math.max(3, 4 * canvas.width / Math.max(canvas.clientWidth, 1));
  const scope = $("result-scope").value;
  const highlight = !scope || scope === view.id ? chartLabel : null;
  if ($("toggle-points").checked) for (const point of view.points) {
    const highlighted = highlight && pointLabel(point) === highlight;
    context.globalAlpha = highlight && !highlighted && point.id !== selected ? .21 : 1;
    context.beginPath();
    context.arc(point.center[0] * sx, point.center[1] * sy, point.id === selected ? radius * 1.6 : highlighted ? radius * 1.25 : radius, 0, Math.PI * 2);
    context.fillStyle = point.source === "manual" ? "#c5ff9e" : "#ffed9c";
    context.strokeStyle = point.id === selected ? "#ffffff" : "#143329";
    context.lineWidth = point.id === selected ? 3 : 1.4;
    context.fill(); context.stroke();
  }
  context.globalAlpha = 1;
  if (cursor) {
    const [x, y] = cursor;
    context.beginPath();
    context.arc(x * sx, y * sy, radius * 1.4, 0, Math.PI * 2);
    context.strokeStyle = "white";
    context.stroke();
  }
}

function refreshMode() {
  for (const value of ["select", "pan", "add", "road"]) $(value + "-mode").setAttribute("aria-pressed", String(mode === value));
  canvas.classList.toggle("pannable", mode === "pan");
  $("road-actions").hidden = mode !== "road";
  const marker = view?.points.find(item => item.id === selected);
  renderPoint(marker);
  $("selection").textContent = {
    pan: "Seret peta untuk melihat area lain. Perbesar jika peta sudah pas di layar.",
    add: "Klik lokasi pohon baru di peta.",
    road: "Klik beberapa titik mengikuti jalur, lalu pilih Simpan jalur.",
    move: "Klik posisi baru untuk titik terpilih.",
    select: marker ? ((marker.source === "manual" ? "Titik koreksi" : marker.id) +
      (marker.block ? " · " + marker.block : "")) : "Pilih titik untuk melihat detail pohon.",
  }[mode];
  controls();
}

function renderPoint(marker) {
  if (!marker) return;
  const manual = marker.source === "manual";
  const label = pointLabel(marker);
  const score = marker.score ?? marker.confidence;
  const hasMask = Boolean(marker.mask || marker.rings?.length);
  const [x, y] = marker.center;
  $("point-name").textContent = label === "Small" ? "Kelapa sawit · Tajuk kecil" : "Kelapa sawit";
  $("point-id").textContent = manual ? "Titik manual" : marker.id;
  $("point-inspector").dataset.mode = mode;
  $("move-mode").setAttribute("aria-pressed", String(mode === "move"));
  $("point-hint").hidden = mode !== "move";
  const facts = [
    ["Sumber", manual ? "Koreksi pengguna" : "Deteksi model"],
    ["Label visual AI", visualLabels[label]],
    ["Skor deteksi", Number.isFinite(score) ? format.format(Math.round(score * 100)) + "%" : "Tidak tersedia"],
    ["Kontur tajuk", hasMask ? "Tersedia" : "Tidak tersedia"],
    ["Posisi di citra", format.format(Math.round(x)) + ", " + format.format(Math.round(y)) + " px"],
  ];
  if (marker.block) facts.push(["Blok", marker.block]);
  $("point-facts").replaceChildren(...facts.flatMap(([label, value]) => {
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    return [term, description];
  }));

  $("point-preview").hidden = !mapImage;
  if (!mapImage) return;
  const sample = $("point-photo");
  const sourceX = x * mapImage.naturalWidth / view.width;
  const sourceY = y * mapImage.naturalHeight / view.height;
  const side = Math.min(mapImage.naturalWidth, mapImage.naturalHeight,
    Math.max(32, Math.min(250, Math.max(mapImage.naturalWidth, mapImage.naturalHeight) * .16)));
  const left = Math.max(0, Math.min(mapImage.naturalWidth - side, sourceX - side / 2));
  const top = Math.max(0, Math.min(mapImage.naturalHeight - side, sourceY - side / 2));
  const preview = sample.getContext("2d");
  preview.drawImage(mapImage, left, top, side, side, 0, 0, sample.width, sample.height);
}

async function edit(kind, data = {}) {
  if (busy || processing() || !view) return;
  busy = true;
  controls();
  try {
    const wasCurrent = view.mask_current;
    view = await post(base() + "/inventory", {kind, area: area.id, revision: view.revision, ...data});
    if (maskImage && wasCurrent && !view.mask_current) $("toggle-crowns").checked = false;
    selected = null;
    if (kind === "road") road = [];
    if (kind !== "add") mode = "select";
    notice("Koreksi tersimpan.");
    refreshView();
    refreshCounts();
  } catch (error) {
    notice(error.message, true);
    if (error.message.startsWith("Hasil sudah berubah")) await refreshCounts(openArea(area.id));
  } finally {
    busy = false;
    controls();
  }
}

function selectPosition(point) {
  if (!view || busy || processing() || mode === "pan") return;
  if (mode === "add") { edit("add", {point}); return; }
  if (mode === "move") { edit("move", {point, marker: selected}); return; }
  if (mode === "road") {
    if (road.length < 500) road.push(point);
    refreshMode(); draw(); return;
  }
  const threshold = 15 * view.width / canvas.getBoundingClientRect().width;
  let best = threshold;
  selected = null;
  for (const marker of view.points) {
    const distance = Math.hypot(point[0] - marker.center[0], point[1] - marker.center[1]);
    if (distance < best) { best = distance; selected = marker.id; }
  }
  refreshMode(); draw();
}

canvas.onclick = event => {
  if (!view) return;
  const box = canvas.getBoundingClientRect();
  cursor = null;
  selectPosition([(event.clientX - box.left) * view.width / box.width, (event.clientY - box.top) * view.height / box.height]);
};

canvas.onpointerdown = event => {
  if (mode !== "pan" || event.button !== 0) return;
  const parent = $("map-scroll");
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, left: parent.scrollLeft, top: parent.scrollTop};
  canvas.setPointerCapture(event.pointerId);
  canvas.classList.add("dragging");
};
canvas.onpointermove = event => {
  if (drag?.id !== event.pointerId) return;
  const parent = $("map-scroll");
  parent.scrollLeft = drag.left - (event.clientX - drag.x);
  parent.scrollTop = drag.top - (event.clientY - drag.y);
};
canvas.onlostpointercapture = () => {
  drag = null;
  canvas.classList.remove("dragging");
};

canvas.onkeydown = event => {
  if (!view) return;
  const shortcut = {v: "select", h: "pan", a: "add", r: "road"}[event.key.toLowerCase()];
  if (shortcut && !event.altKey && !event.ctrlKey && !event.metaKey) {
    event.preventDefault();
    $(shortcut + "-mode").click();
    return;
  }
  if (event.key === "Escape") { mode = "select"; road = []; selected = null; refreshMode(); draw(); return; }
  const vectors = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
  if (!vectors[event.key] && event.key !== "Enter") return;
  event.preventDefault();
  if (mode === "pan") {
    if (vectors[event.key]) $("map-scroll").scrollBy(vectors[event.key][0] * 35, vectors[event.key][1] * 35);
    return;
  }
  cursor ||= [view.width / 2, view.height / 2];
  if (event.key === "Enter") { selectPosition(cursor); return; }
  const [dx, dy] = vectors[event.key];
  const step = view.width / Math.max(1, canvas.clientWidth) * (event.shiftKey ? 24 : 4);
  cursor = [Math.max(0, Math.min(view.width - 1, cursor[0] + dx * step)), Math.max(0, Math.min(view.height - 1, cursor[1] + dy * step))];
  draw();
};

for (const value of ["select", "pan", "add", "road", "move"]) $(value + "-mode").onclick = () => {
  if (value !== "road") road = [];
  if (value !== "move") selected = null;
  mode = value;
  refreshMode(); draw();
};
$("undo").onclick = () => edit("undo");
$("save-road").onclick = () => edit("road", {points: road});
$("cancel-road").onclick = () => $("select-mode").click();
$("remove-point").onclick = () => edit("remove", {marker: selected});
$("close-point").onclick = () => {
  $("select-mode").click();
  canvas.focus({preventScroll: true});
};
for (const key of ["points", "crowns", "roads"]) $("toggle-" + key).onchange = draw;
$("result-scope").onchange = renderClassChart;
$("jump-to-results").onclick = event => {
  event.preventDefault();
  $("result-overview").scrollIntoView({block: "start"});
};
$("chart-view-map").onclick = async () => {
  if (busy || processing()) return;
  const scope = $("result-scope").value;
  const match = chartLabel && !areaStats[area?.id]?.classes[chartLabel]
    ? areas.find(item => areaStats[item.id]?.classes[chartLabel]) : null;
  const id = scope || match?.id || area?.id || areas[0]?.id;
  if (!id) return;
  if (chartLabel) $("toggle-points").checked = true;
  if (id !== area?.id) await openArea(id);
  else if ($("map-scroll").hidden) showMap();
  else draw();
  $("result-map").scrollIntoView({block: "start"});
  if (!$("map-scroll").hidden) canvas.focus({preventScroll: true});
};

function dismissExports(restoreFocus = false) {
  $("exports").open = false;
  if (restoreFocus) $("exports").querySelector("summary").focus({preventScroll: true});
}

document.addEventListener("click", event => {
  if ($("exports").open && !$("exports").contains(event.target)) dismissExports();
});
$("exports").addEventListener("keydown", event => {
  if (event.key === "Escape" && $("exports").open) dismissExports(true);
});

function zoomMap(multiplier, reset = false) {
  const parent = $("map-scroll");
  if (parent.hidden || loadingMap || processing() || !canvas.clientWidth || !canvas.clientHeight) return;
  const viewport = parent.getBoundingClientRect();
  const image = canvas.getBoundingClientRect();
  const x = reset ? .5 : (viewport.left + parent.clientWidth / 2 - image.left) / image.width;
  const y = reset ? .5 : (viewport.top + parent.clientHeight / 2 - image.top) / image.height;
  zoomMotion?.cancel();
  zoom = reset ? 1 : Math.max(1, Math.min(6, zoom * multiplier));
  fit();
  parent.scrollLeft = x * canvas.clientWidth - parent.clientWidth / 2;
  parent.scrollTop = y * canvas.clientHeight - parent.clientHeight / 2;
  draw();
  if (!reducedMotion.matches) {
    const next = canvas.getBoundingClientRect();
    const from = `translate(${image.left - next.left}px, ${image.top - next.top}px) scale(${image.width / next.width}, ${image.height / next.height})`;
    zoomMotion = canvas.animate([{transform: from}, {transform: "none"}],
      {duration: 300, easing: "cubic-bezier(.2,.8,.2,1)"});
  }
  controls();
}
$("zoom-in").onclick = () => zoomMap(1.4);
$("zoom-out").onclick = () => zoomMap(1 / 1.4);
$("zoom-fit").onclick = () => zoomMap(1, true);
reducedMotion.addEventListener("change", event => {
  if (!event.matches) return;
  ringMotion?.cancel();
  zoomMotion?.cancel();
});
new ResizeObserver(() => { fit(); draw(); }).observe($("map-scroll"));

$("files").onchange = event => { choose(event.target.files); event.target.value = ""; };
$("drop").ondragover = event => { event.preventDefault(); $("drop").classList.add("drag"); };
$("drop").ondragleave = () => $("drop").classList.remove("drag");
$("drop").ondrop = event => {
  event.preventDefault();
  $("drop").classList.remove("drag");
  choose(event.dataTransfer.files);
};
$("show-result").onclick = showMap;
$("pick-from-map").onclick = () => $("files").click();
$("run").onclick = run;
async function stageExample(sample, blocks) {
  if (busy || !sample) return;
  busy = true;
  controls();
  try {
    const fetchExample = async ({url, name}) => {
      const response = await fetch(url);
      if (!response.ok) throw Error("Berkas contoh belum tersedia.");
      const blob = await response.blob();
      return new File([blob], name, {type: blob.type});
    };
    const [image, layer] = await Promise.all([fetchExample(sample), blocks && fetchExample(blocks)]);
    busy = false;
    choose([image]);
    if (layer) await readSurveyLayer(layer);
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    controls();
  }
}
$("example").onclick = () => stageExample(demo);
$("orthomosaic-example").onclick = () => stageExample(surveyDemo.image, surveyDemo.layer);
$("survey-layer").onchange = event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (file) readSurveyLayer(file);
};
$("clear-survey-layer").onclick = () => {
  surveyLayer = null;
  renderSurveyLayer();
};
$("toggle-blocks").onchange = draw;
$("retry").onclick = () => projectAction(project.status === "partial" ? "retry" : "start");
$("discard").onclick = () => {
  staged = [];
  renderStaged();
  projectAction("discard-pending");
};
$("new-project").onclick = () => openProject("");
$("open-help").onclick = () => $("help-dialog").showModal();
$("close-help").onclick = () => $("help-dialog").close();
$("open-projects").onclick = async () => {
  $("project-search").value = "";
  renderProjects();
  $("project-dialog").showModal();
  $("project-search").focus();
  try {
    await refreshProjects();
  } catch (error) {
    const item = document.createElement("p");
    item.textContent = error.message;
    $("projects").append(item);
  }
};
$("close-projects").onclick = () => $("project-dialog").close();
$("project-search").oninput = renderProjects;
function browseArea(delta) {
  const next = areas[areas.indexOf(area) + delta];
  if (!next) return;
  openArea(next.id);
}
$("previous-area").onclick = () => browseArea(-1);
$("next-area").onclick = () => browseArea(1);
$("gis-file").onchange = async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 240000) throw Error("Sederhanakan layer GeoJSON hingga di bawah 240 kB.");
    await edit($("layer-kind").value, {geojson: JSON.parse((await file.text()).replace(/^\uFEFF/, ""))});
  } catch (error) {
    notice(error.message, true);
  }
};

(async () => {
  const params = new URLSearchParams(location.search);
  const id = params.get("project");
  const checks = await Promise.allSettled([api("/api/segmentation/status"), refreshProjects(), api("/api/segmentation/examples")]);
  const models = checks[0].value?.profiles;
  ready = Boolean(models && Object.values(models).some(model => model.ready));
  initializing = false;
  demo = checks[2].value?.separate?.[0] || null;
  const examples = checks[2].value;
  surveyDemo = examples?.orthomosaic?.[0] && {image: examples.orthomosaic[0], layer: examples.blocks?.[0]};
  if (id && /^[a-f0-9]{32}$/.test(id)) await openProject(id);
  if (!ready) notice("Model belum siap. Kamu masih bisa membuka proyek tersimpan. Periksa instalasi CrownTrace untuk analisis baru.", true);
  controls();
  if (params.get("panduan") === "1") $("help-dialog").showModal();
})();
