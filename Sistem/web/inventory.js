"use strict";

const $ = id => document.getElementById(id);
const canvas = $("map");
const context = canvas.getContext("2d");
const activeStates = new Set(["queued", "running", "mapping", "pausing"]);
const format = new Intl.NumberFormat("id-ID");
let project = null, areas = [], staged = [], view = null, area = null, mapImage = null, maskImage = null;
let busy = false, ready = false, jobTimer, epoch = 0, mapRequest = 0, previewUrl = "";
let selected = null, mode = "select", road = [], cursor = null, zoom = 1;
let lastInput = "";
let demo = null;
let drag = null;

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
const option = (label, value) => new Option(label, value);

function updateProject(next) {
  project = next;
  const url = new URL(location.href);
  if (next) url.searchParams.set("project", next.id);
  else url.searchParams.delete("project");
  history.replaceState(null, "", url);
  $("project-title").textContent = next ? next.name : "Analisis kebun";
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
    li.textContent = file.name + " · " + (status || file.status);
    return li;
  }));
  controls();
}

function controls() {
  const working = busy || processing();
  $("new-project").disabled = Boolean(busy);
  $("projects").disabled = Boolean(busy);
  $("areas").disabled = Boolean(busy);
  $("files").disabled = Boolean(working);
  $("picker-label").textContent = project?.waiting ? "Pilih sisa citra" : project ? "Tambah citra" : "Pilih citra";
  $("run").disabled = Boolean(working || !ready || !staged.length);
  $("run").textContent = project?.waiting ? "Lanjutkan unggahan" : project ? "Analisis tambahan" : "Hitung pohon";
  $("name-row").hidden = Boolean(project);
  $("example").hidden = !demo || Boolean(project) || staged.length > 0;
  $("example").disabled = Boolean(working);
  $("job").hidden = !project;
  $("file-history").hidden = !project?.total;
  $("retry").hidden = !project || !["partial", "paused", "ready"].includes(project.status) || Boolean(project.waiting);
  $("retry").disabled = Boolean(working || !ready);
  $("discard").hidden = !project?.waiting;
  $("discard").disabled = Boolean(working);
  $("job-progress").max = Math.max(project?.total || 1, 1);
  $("job-progress").value = project?.processed || 0;
  $("job-status").textContent = project
    ? (project.current ? project.phase + " · " + project.current : project.phase)
    : "";
  for (const id of ["select-mode", "add-mode", "road-mode", "move-mode", "remove-point", "gis-file"]) $(id).disabled = Boolean(working);
  $("undo").disabled = Boolean(working || !view?.can_undo);
  $("save-road").disabled = Boolean(working || road.length < 2);
  $("editor").hidden = !view || $("map-scroll").hidden;
  const index = areas.indexOf(area);
  $("area-navigation").hidden = index < 0 || areas.length < 2 || $("map-scroll").hidden;
  $("previous-area").disabled = Boolean(busy || index <= 0);
  $("next-area").disabled = Boolean(busy || index >= areas.length - 1);
}

function choose(files) {
  if (busy || processing()) return;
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

function releasePreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = "";
  $("user-preview").removeAttribute("src");
}

function emptyMap() {
  releasePreview();
  $("map-title").textContent = "Pratinjau citra";
  $("map-caption").textContent = "Pilih citra di panel unggahan.";
  $("map-help").textContent = "Citra yang kamu pilih akan tampil di sini.";
  $("map-empty").hidden = false;
  $("user-preview").hidden = $("show-result").hidden = true;
  $("map-scroll").hidden = $("map-tools").hidden = true;
  controls();
}

function preview(file) {
  releasePreview();
  $("map-title").textContent = file.name;
  $("map-caption").textContent = "Citra asli · menunggu hasil analisis";
  $("map-scroll").hidden = $("map-tools").hidden = true;
  $("show-result").hidden = !view || !mapImage;
  $("user-preview").hidden = !imageFile(file);
  $("map-empty").hidden = imageFile(file);
  $("map-help").textContent = "Pratinjau GeoTIFF tersedia setelah foto diproses.";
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

async function refreshProjects() {
  const {projects} = await api("/api/projects");
  const visible = projects.filter(item => item.total > 0);
  $("projects").replaceChildren(option("Pilih proyek", ""), ...visible.map(item => option(item.name, item.id)));
  $("projects").value = project?.id || "";
  $("history").hidden = !visible.length;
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
      await loadResults(token);
      await refreshProjects();
    }
    if (token === epoch) schedule();
  } catch (error) {
    if (token !== epoch) return;
    notice("Koneksi lokal terganggu. Mencoba memuat progres kembali.", true);
    jobTimer = setTimeout(() => poll(token), 2500);
  }
}

async function run() {
  if (busy || processing() || !staged.length || !ready) return;
  busy = true;
  controls();
  notice("");
  try {
    if (!project) updateProject(await post("/api/projects", {name: $("name").value, files: staged.map(descriptor)}));
    else if (!project.waiting) updateProject(await post(base() + "/append", {files: staged.map(descriptor)}));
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
    updateProject(await post(base() + "/start"));
    schedule();
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    controls();
  }
}

async function projectAction(action) {
  if (busy || !project) return;
  busy = true;
  controls();
  try {
    updateProject(await post(base() + "/" + action));
    notice("");
    schedule();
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
  lastInput = "";
  view = area = mapImage = maskImage = null;
  ++mapRequest;
  $("area-panel").hidden = $("exports").hidden = true;
  emptyMap();
  renderStaged();
  if (!id) {
    updateProject(null);
    $("projects").value = "";
    $("name").value = "";
    notice("");
    return;
  }
  busy = true;
  controls();
  try {
    const current = await api("/api/projects/" + id);
    if (token !== epoch) return;
    updateProject(current);
    await loadResults(token);
    if (token === epoch) schedule();
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    controls();
  }
}

async function loadResults(token) {
  const result = await api(base() + "/result");
  if (token !== epoch) return;
  areas = result.areas.filter(item => item.id);
  if (!areas.length) return;
  $("area-panel").hidden = $("exports").hidden = false;
  $("export-links").replaceChildren(...Object.entries({
    layers: "Layer peta (ZIP)", xlsx: "Rekap Excel", pdf: "Laporan PDF", docx: "Laporan Word",
  }).map(([format, name]) => {
    const link = document.createElement("a");
    link.href = base() + "/export/" + format;
    link.download = "";
    link.textContent = name;
    link.onclick = async event => {
      event.preventDefault();
      $("exports").open = false;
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
      } catch (error) {
        notice(error.message, true);
      }
    };
    return link;
  }));
  refreshCounts();
  $("areas").replaceChildren(...areas.map(item => option(item.name + " · " +
    (item.source_files.length === 1 ? item.source_files[0] : item.images + " foto"), item.id)));
  const next = areas.find(item => lastInput && item.source_files.includes(lastInput)) ||
    areas.find(item => item.id === area?.id) || areas[0];
  if (!processing()) lastInput = "";
  $("areas").value = next.id;
  await openArea(next.id, !processing() || !previewUrl);
}

async function refreshCounts() {
  if (areas.length < 2) {
    $("area-note").textContent = "Koreksi titik di peta jika hitungan perlu diperbarui.";
    return;
  }
  const token = epoch;
  $("area-note").textContent = areas.length + " area terpisah · Memuat rekap…";
  try {
    const result = await api(base() + "/inventory?summary=1");
    if (token !== epoch) return;
    const total = Object.values(result).reduce((sum, amount) => sum + amount, 0);
    $("area-note").textContent = areas.length + " area · " + format.format(total) +
      " catatan pohon. Area terpisah bisa memuat pohon yang sama.";
  } catch (error) {
    if (token === epoch) $("area-note").textContent = areas.length + " area · Rekap belum berhasil dimuat.";
  }
}

async function openArea(id, reveal = true) {
  const next = areas.find(item => item.id === id);
  if (!next) return;
  const token = ++mapRequest;
  if (reveal) {
    emptyMap();
    $("map-help").textContent = "Memuat peta hasil…";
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
    if (reveal) showMap();
    else $("show-result").hidden = false;
    refreshView();
  } catch (error) {
    if (token === mapRequest) notice(error.message, true);
  }
}

function showMap() {
  if (!view || !mapImage) return;
  releasePreview();
  $("map-empty").hidden = $("user-preview").hidden = $("show-result").hidden = true;
  $("map-scroll").hidden = $("map-tools").hidden = false;
  $("map-title").textContent = area.name;
  $("map-caption").textContent = area.mode === "geotiff" ? "Peta berkoordinat" :
    area.images > 1 ? area.images + " foto tersambung · skala relatif" : area.source_files[0];
  const factor = Math.min(1, 1900 / Math.max(view.width, view.height));
  canvas.width = Math.max(1, Math.round(view.width * factor));
  canvas.height = Math.max(1, Math.round(view.height * factor));
  fit();
  refreshMode();
  controls();
}

function refreshView() {
  $("count").textContent = format.format(view.points.length);
  $("gis-settings").hidden = !view.geographic;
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
  const factor = Math.min(parent.clientWidth / canvas.width, parent.clientHeight / canvas.height);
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
  for (const block of view.blocks) {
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
  if ($("toggle-points").checked) for (const point of view.points) {
    context.beginPath();
    context.arc(point.center[0] * sx, point.center[1] * sy, point.id === selected ? radius * 1.6 : radius, 0, Math.PI * 2);
    context.fillStyle = point.source === "manual" ? "#c5ff9e" : "#ffed9c";
    context.strokeStyle = point.id === selected ? "#ffffff" : "#143329";
    context.lineWidth = point.id === selected ? 3 : 1.4;
    context.fill(); context.stroke();
  }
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
  $("point-actions").hidden = !selected || !["select", "move"].includes(mode);
  const marker = view?.points.find(item => item.id === selected);
  $("selection").textContent = {
    pan: "Seret peta untuk melihat area lain. Perbesar jika peta sudah pas di layar.",
    add: "Klik lokasi pohon baru di peta.",
    road: "Klik beberapa titik mengikuti jalur, lalu pilih Simpan jalur.",
    move: "Klik posisi baru untuk titik terpilih.",
    select: marker ? ((marker.source === "manual" ? "Titik koreksi" : marker.id) +
      (marker.block ? " · " + marker.block : "")) : "Klik titik pohon untuk meninjau.",
  }[mode];
  controls();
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
    if (error.message.startsWith("Hasil sudah berubah")) await openArea(area.id);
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
for (const key of ["points", "crowns", "roads"]) $("toggle-" + key).onchange = draw;
function zoomMap(multiplier, reset = false) {
  const parent = $("map-scroll");
  const x = zoom === 1 ? .5 : (parent.scrollLeft + parent.clientWidth / 2) / canvas.clientWidth;
  const y = zoom === 1 ? .5 : (parent.scrollTop + parent.clientHeight / 2) / canvas.clientHeight;
  zoom = reset ? 1 : Math.max(1, Math.min(6, zoom * multiplier));
  fit();
  parent.scrollLeft = x * canvas.clientWidth - parent.clientWidth / 2;
  parent.scrollTop = y * canvas.clientHeight - parent.clientHeight / 2;
  draw();
}
$("zoom-in").onclick = () => zoomMap(1.4);
$("zoom-out").onclick = () => zoomMap(1 / 1.4);
$("zoom-fit").onclick = () => zoomMap(1, true);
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
$("run").onclick = run;
$("example").onclick = async () => {
  if (busy || !demo) return;
  busy = true;
  controls();
  try {
    const response = await fetch(demo.url);
    if (!response.ok) throw Error("Citra contoh belum tersedia.");
    const blob = await response.blob();
    busy = false;
    choose([new File([blob], demo.name, {type: blob.type})]);
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    controls();
  }
};
$("retry").onclick = () => projectAction(project.status === "partial" ? "retry" : "start");
$("discard").onclick = () => {
  staged = [];
  renderStaged();
  projectAction("discard-pending");
};
$("new-project").onclick = () => openProject("");
$("projects").onchange = event => openProject(event.target.value);
$("areas").onchange = event => openArea(event.target.value);
function browseArea(delta) {
  const next = areas[areas.indexOf(area) + delta];
  if (!next) return;
  $("areas").value = next.id;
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
  const id = new URLSearchParams(location.search).get("project");
  const checks = await Promise.allSettled([api("/api/segmentation/status"), refreshProjects(), api("/api/segmentation/examples")]);
  const models = checks[0].value?.profiles;
  ready = Boolean(models && Object.values(models).some(model => model.ready));
  demo = checks[2].value?.separate?.[0] || null;
  if (id && /^[a-f0-9]{32}$/.test(id)) await openProject(id);
  if (!ready) notice("Model belum siap. Kamu masih bisa membuka proyek tersimpan. Periksa instalasi CrownTrace untuk analisis baru.", true);
  controls();
})();
