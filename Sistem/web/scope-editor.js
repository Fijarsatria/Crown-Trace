"use strict";

function createScopeEditor(startAnalysis) {
  const element = id => document.getElementById("scope-" + id);
  const dialog = element("dialog"), viewport = element("viewport"), canvas = element("map");
  const context = canvas.getContext("2d");
  let image, source, cursor, pointer;
  let regions = [], draft = [];
  let zoom = 1, pan = false, submitting = false;

  function trace(points, close = true) {
    points.forEach(([x, y], index) => {
      const px = canvas.width * x, py = canvas.height * y;
      if (index) context.lineTo(px, py);
      else context.moveTo(px, py);
    });
    if (close) context.closePath();
  }

  function draw() {
    if (!image || !dialog.open) return;
    const {width, height} = canvas;
    const pixel = width / Math.max(canvas.clientWidth, 1);
    context.clearRect(0, 0, width, height);
    context.drawImage(image, 0, 0);
    if (regions.length) {
      context.beginPath();
      context.rect(0, 0, width, height);
      regions.forEach(points => trace(points));
      context.fillStyle = "rgba(9,24,18,.62)";
      context.fill("evenodd");
    }
    context.lineWidth = 2 * pixel;
    context.strokeStyle = "#f6e69e";
    context.beginPath();
    regions.forEach(points => trace(points));
    context.stroke();
    context.beginPath();
    trace(draft, false);
    context.setLineDash([6 * pixel, 4 * pixel]);
    context.stroke();
    context.setLineDash([]);
    for (const [x, y] of draft) {
      context.beginPath();
      context.arc(x * width, y * height, 4 * pixel, 0, Math.PI * 2);
      context.fillStyle = "#fff3c0";
      context.fill();
      context.strokeStyle = "#20372b";
      context.stroke();
    }
    if (cursor) {
      context.beginPath();
      context.arc(cursor[0] * width, cursor[1] * height, 6 * pixel, 0, Math.PI * 2);
      context.strokeStyle = "#fff";
      context.stroke();
    }
  }

  function fit() {
    if (!image || !dialog.open) return;
    const ratio = Math.min(viewport.clientWidth / canvas.width, viewport.clientHeight / canvas.height);
    canvas.style.width = Math.floor(canvas.width * ratio * zoom) + "px";
    canvas.style.height = Math.floor(canvas.height * ratio * zoom) + "px";
    viewport.style.paddingTop = zoom === 1
      ? Math.floor((viewport.clientHeight - canvas.clientHeight) / 2) + "px" : "0px";
    draw();
  }

  function update() {
    element("pan").setAttribute("aria-pressed", String(pan));
    canvas.dataset.pan = String(pan);
    element("out").disabled = submitting || zoom === 1;
    element("in").disabled = submitting || zoom === 8;
    element("fit").disabled = submitting || zoom === 1;
    element("close").disabled = element("pan").disabled = submitting;
    element("undo").disabled = submitting || (!regions.length && !draft.length);
    element("finish").disabled = submitting || draft.length < 3;
    element("full").disabled = submitting || regions.length > 0 || draft.length > 0;
    element("start").disabled = submitting || (draft.length ? draft.length < 3 : !regions.length);
    const counts = regions.length ? regions.length + " area siap dianalisis." : "Belum ada area dipilih.";
    element("status").textContent = submitting ? "Memeriksa batas dan menyiapkan analisis…" :
      counts + (draft.length ? " " + draft.length + " titik pada area yang sedang digambar." : "");
    draw();
  }

  function finish() {
    if (draft.length < 3) return;
    regions.push(draft);
    draft = [];
    update();
  }

  function zoomBy(factor) {
    const previousWidth = canvas.clientWidth, previousHeight = canvas.clientHeight;
    const x = (viewport.scrollLeft + viewport.clientWidth / 2) / previousWidth;
    const y = (viewport.scrollTop + viewport.clientHeight / 2) / previousHeight;
    zoom = Math.max(1, Math.min(8, zoom * factor));
    fit();
    viewport.scrollLeft = (x * canvas.clientWidth) - viewport.clientWidth / 2;
    viewport.scrollTop = (y * canvas.clientHeight) - viewport.clientHeight / 2;
    update();
  }

  async function submit(useRegions) {
    const error = element("error");
    error.hidden = true;
    submitting = true;
    update();
    try {
      await startAnalysis(useRegions ? [...regions, ...(draft.length ? [draft] : [])] : []);
      dialog.close();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    } finally {
      submitting = false;
      update();
    }
  }

  element("close").onclick = () => dialog.close();
  element("pan").onclick = () => { pan = !pan; update(); };
  element("in").onclick = () => zoomBy(1.5);
  element("out").onclick = () => zoomBy(1 / 1.5);
  element("fit").onclick = () => zoomBy(1 / zoom);
  element("undo").onclick = () => { if (draft.length) draft.pop(); else regions.pop(); update(); };
  element("finish").onclick = finish;
  element("full").onclick = () => submit(false);
  element("start").onclick = () => submit(true);
  dialog.oncancel = event => { if (submitting) event.preventDefault(); };

  canvas.onpointerdown = event => {
    if (submitting || event.button !== 0 || !event.isPrimary) return;
    cursor = null;
    pointer = {x: event.clientX, y: event.clientY, left: viewport.scrollLeft, top: viewport.scrollTop};
    canvas.setPointerCapture(event.pointerId);
  };
  canvas.onpointermove = event => {
    if (!pointer || !pan) return;
    viewport.scrollLeft = pointer.left + pointer.x - event.clientX;
    viewport.scrollTop = pointer.top + pointer.y - event.clientY;
  };
  canvas.onpointercancel = () => { pointer = null; };
  canvas.onpointerup = event => {
    if (!pointer || !event.isPrimary) return;
    const moved = Math.hypot(pointer.x - event.clientX, pointer.y - event.clientY);
    pointer = null;
    if (pan || moved > 8 || submitting) return;
    const bounds = canvas.getBoundingClientRect();
    const x = (event.clientX - bounds.left) / bounds.width;
    const y = (event.clientY - bounds.top) / bounds.height;
    if (x >= 0 && x <= 1 && y >= 0 && y <= 1) {
      draft.push([x, y]);
      update();
    }
  };
  canvas.onkeydown = event => {
    if (submitting || pan) return;
    const move = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[event.key];
    if (!move && event.key !== "Enter") return;
    event.preventDefault();
    cursor ||= [.5, .5];
    if (move) cursor = cursor.map((value, index) => Math.max(0, Math.min(1, value + move[index] * .01 / zoom)));
    else if (!event.repeat) draft.push([...cursor]);
    update();
  };
  new ResizeObserver(fit).observe(viewport);

  return {
    async open(url) {
      if (url !== source) {
        const response = await fetch(url);
        if (!response.ok) {
          const error = await response.json().catch(() => ({}));
          throw Error(error.detail || "Pratinjau ortomosaik tidak dapat dibuka.");
        }
        image?.close();
        image = await createImageBitmap(await response.blob());
        canvas.width = image.width;
        canvas.height = image.height;
        source = url;
        regions = [];
        draft = [];
        cursor = null;
        pan = false;
        zoom = 1;
      }
      element("error").hidden = true;
      dialog.showModal();
      fit();
      update();
    },
  };
}
