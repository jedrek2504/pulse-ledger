let state = { readings: [], metrics: {} };
let imageData = null;
let bulkPhotoFiles = [];
let reviewItems = [];
let editingReadingId = null;

const $ = (id) => document.getElementById(id);
const form = $("readingForm");
const statusEl = $("status");
const bulkStatusEl = $("bulkStatus");
const modal = $("imageModal");

function fmtDate(value) {
  return value.replace("T", " ");
}

function metric(label, value) {
  return `<div class="metric"><span>${label}</span><strong>${value ?? "-"}</strong></div>`;
}

function renderMetrics() {
  const m = state.metrics;
  $("metrics").innerHTML = [
    metric("Readings", m.count),
    metric("Average SYS", m.avg_sys),
    metric("Average DIA", m.avg_dia),
    metric("Average pulse", m.avg_pulse),
    metric("AFib flags", m.afib),
    metric("Arrhythmia flags", m.arrhythmia),
  ].join("");
}

function renderTable() {
  const rows = state.readings.map((r) => {
    const flags = [];
    if (r.afib) flags.push(`<span class="flag">AFib</span>`);
    if (r.arrhythmia) flags.push(`<span class="flag">Arrhythmia</span>`);
    if (r.sys >= 140 || r.dia >= 90) flags.push(`<span class="flag">High BP</span>`);
    const photo = r.image_data
      ? `<img class="thumb" data-image="${r.image_data}" src="${r.image_data}" alt="device photo">`
      : "";
    return `<tr>
      <td>${fmtDate(r.measured_at)}</td>
      <td><strong class="${r.sys >= 140 || r.dia >= 90 ? "danger" : ""}">${r.sys}/${r.dia}</strong></td>
      <td>${r.pulse}</td>
      <td>${flags.join("") || "-"}</td>
      <td>${escapeHtml(r.notes || "")}</td>
      <td>${photo}</td>
      <td><div class="rowActions">
        <button class="edit secondary" data-id="${r.id}">Edit</button>
        <button class="delete" data-id="${r.id}">Delete</button>
      </div></td>
    </tr>`;
  }).join("");
  $("readings").innerHTML = rows || `<tr><td colspan="7">No readings yet.</td></tr>`;
}

function renderChart() {
  const data = [...state.readings].reverse();
  if (!data.length) {
    $("chart").innerHTML = "<p>No readings yet.</p>";
    return;
  }
  const w = Math.max(720, data.length * 90);
  const h = 340;
  const pad = 42;
  const values = data.flatMap((r) => [r.sys, r.dia, r.pulse]);
  const min = Math.max(0, Math.min(...values) - 12);
  const max = Math.max(...values) + 12;
  const x = (i) => pad + (data.length === 1 ? 0 : i * (w - pad * 2) / (data.length - 1));
  const y = (v) => h - pad - ((v - min) * (h - pad * 2) / (max - min || 1));
  const line = (key) => data.map((r, i) => `${x(i)},${y(r[key])}`).join(" ");
  const ticks = [min, Math.round((min + max) / 2), max];
  const dots = data.map((r, i) => {
    const flag = r.afib || r.arrhythmia;
    return `<circle cx="${x(i)}" cy="${y(r.pulse)}" r="${flag ? 6 : 3}" fill="${flag ? "#c2410c" : "#146c63"}"><title>${fmtDate(r.measured_at)} pulse ${r.pulse}</title></circle>`;
  }).join("");
  const labels = data.map((r, i) => `<text x="${x(i)}" y="${h - 10}" font-size="11" text-anchor="middle">${fmtDate(r.measured_at).slice(5, 10)}</text>`).join("");
  $("chart").innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Blood pressure and pulse chart">
    <rect x="0" y="0" width="${w}" height="${h}" fill="#fff"/>
    ${ticks.map((t) => `<line x1="${pad}" x2="${w - pad}" y1="${y(t)}" y2="${y(t)}" stroke="#e2e8f0"/><text x="8" y="${y(t) + 4}" font-size="11">${t}</text>`).join("")}
    <polyline fill="none" stroke="#b42318" stroke-width="3" points="${line("sys")}"/>
    <polyline fill="none" stroke="#1d4ed8" stroke-width="3" points="${line("dia")}"/>
    <polyline fill="none" stroke="#146c63" stroke-width="3" points="${line("pulse")}"/>
    ${dots}
    ${labels}
    <text x="${w - 215}" y="22" font-size="12" fill="#b42318">SYS</text>
    <text x="${w - 155}" y="22" font-size="12" fill="#1d4ed8">DIA</text>
    <text x="${w - 95}" y="22" font-size="12" fill="#146c63">Pulse</text>
  </svg>`;
}

function render() {
  renderMetrics();
  renderTable();
  renderChart();
}

async function loadState() {
  const res = await fetch("/api/state");
  state = await res.json();
  render();
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[ch]));
}

function setStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.classList.toggle("error", isError);
}

function setBulkStatus(message, isError = false) {
  bulkStatusEl.textContent = message;
  bulkStatusEl.classList.toggle("error", isError);
}

function errorMessage(body) {
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail) && body.detail.length) return body.detail[0].msg;
  return body.error || "Could not save reading.";
}

async function responseBody(res) {
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) return res.json();
  const text = await res.text();
  return { detail: text || res.statusText || "The app returned an unexpected response." };
}

async function submitReading(event) {
  event.preventDefault();
  const data = new FormData(form);
  const isEditing = editingReadingId !== null;
  const payload = {
    measured_at: data.get("measured_at"),
    sys: data.get("sys"),
    dia: data.get("dia"),
    pulse: data.get("pulse"),
    afib: data.get("afib") === "on",
    arrhythmia: data.get("arrhythmia") === "on",
    notes: data.get("notes") || "",
    image_data: imageData,
  };
  try {
    const res = await fetch(isEditing ? `/api/readings/${editingReadingId}` : "/api/readings", {
      method: isEditing ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await responseBody(res);
    if (!res.ok) {
      setStatus(errorMessage(body), true);
      return;
    }
    state = body;
    resetReadingForm();
    setStatus(isEditing ? "Reading updated." : "Reading saved.");
    render();
  } catch (error) {
    setStatus("Could not save reading. Check that the app is still running and try again.", true);
  }
}

async function deleteReading(id) {
  if (!confirm("Delete this reading?")) return;
  const res = await fetch(`/api/readings/${id}`, { method: "DELETE" });
  state = await res.json();
  if (String(editingReadingId) === String(id)) resetReadingForm();
  render();
}

function editReading(id) {
  const reading = state.readings.find((item) => String(item.id) === String(id));
  if (!reading) return;
  editingReadingId = reading.id;
  $("formTitle").textContent = "Edit reading";
  $("submitReading").textContent = "Save changes";
  $("cancelEdit").hidden = false;
  form.elements.measured_at.value = reading.measured_at;
  form.elements.sys.value = reading.sys;
  form.elements.dia.value = reading.dia;
  form.elements.pulse.value = reading.pulse;
  form.elements.afib.checked = Boolean(reading.afib);
  form.elements.arrhythmia.checked = Boolean(reading.arrhythmia);
  form.elements.notes.value = reading.notes || "";
  imageData = reading.image_data || null;
  renderPhotoPreview();
  setStatus("");
  form.scrollIntoView({ behavior: "smooth", block: "start" });
  form.elements.measured_at.focus();
}

function setDefaultDate() {
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  form.elements.measured_at.value = now.toISOString().slice(0, 16);
}

function setDefaultMarkers() {
  form.elements.afib.checked = false;
  form.elements.arrhythmia.checked = false;
}

function resetReadingForm() {
  editingReadingId = null;
  form.reset();
  clearPhoto();
  setDefaultMarkers();
  setDefaultDate();
  $("formTitle").textContent = "Add reading";
  $("submitReading").textContent = "Add reading";
  $("cancelEdit").hidden = true;
}

function attachImage(file) {
  if (!file || !file.type.startsWith("image/")) return;
  const reader = new FileReader();
  reader.onload = () => {
    imageData = reader.result;
    renderPhotoPreview();
  };
  reader.readAsDataURL(file);
}

function renderPhotoPreview() {
  $("photoPreview").innerHTML = imageData ? `<img src="${imageData}" alt="device photo">` : "";
}

function clearPhoto() {
  imageData = null;
  renderPhotoPreview();
  $("photoInput").value = "";
}

function setDefaultBulkDate() {
  const now = new Date();
  $("bulkDate").value = now.toISOString().slice(0, 10);
}

function addBulkFiles(files) {
  const images = [...files].filter((file) => file.type.startsWith("image/"));
  bulkPhotoFiles = [...bulkPhotoFiles, ...images];
  renderBulkFileSummary();
}

function renderBulkFileSummary() {
  const count = bulkPhotoFiles.length;
  $("bulkFileSummary").textContent = count
    ? `${count} photo${count === 1 ? "" : "s"} ready for analysis.`
    : "No photos selected.";
}

async function analyzeBulkPhotos() {
  const date = $("bulkDate").value;
  if (!date) {
    setBulkStatus("Choose a date first.", true);
    return;
  }
  if (!bulkPhotoFiles.length) {
    setBulkStatus("Choose, paste, or drop at least one photo.", true);
    return;
  }
  const data = new FormData();
  data.append("date", date);
  bulkPhotoFiles.forEach((file) => data.append("files", file));
  setBulkStatus("Analyzing photos...");
  try {
    const res = await fetch("/api/extract-photos", {
      method: "POST",
      body: data,
    });
    const body = await responseBody(res);
    if (!res.ok) {
      setBulkStatus(errorMessage(body), true);
      return;
    }
    reviewItems = body.items || [];
    bulkPhotoFiles = [];
    $("bulkPhotoInput").value = "";
    renderBulkFileSummary();
    renderReviewQueue();
    setBulkStatus(`${reviewItems.length} draft reading${reviewItems.length === 1 ? "" : "s"} ready for review.`);
  } catch (error) {
    setBulkStatus("Photo analysis failed. Check that the app is still running, then try again or add the reading manually.", true);
  }
}

function renderReviewQueue() {
  const cards = reviewItems.map((item, index) => {
    const warnings = (item.warnings || []).map((warning) => `<span class="warning">${escapeHtml(warning)}</span>`).join("");
    return `<article class="reviewCard" data-index="${index}">
      <img src="${item.image_data}" alt="device photo for review">
      <div class="reviewFields">
        <div class="reviewHead">
          <strong>${escapeHtml(item.filename)}</strong>
          <span>Confidence ${Math.round((item.confidence || 0) * 100)}%</span>
        </div>
        <div class="gridReview">
          <label>Date <input class="reviewDate" type="date" value="${escapeHtml(item.date || $("bulkDate").value)}"></label>
          <label>Time <input class="reviewTime" type="time" value="${escapeHtml(item.time || "00:00")}"></label>
          <label>SYS <input class="reviewSys" type="number" min="40" max="260" value="${item.sys ?? ""}"></label>
          <label>DIA <input class="reviewDia" type="number" min="30" max="180" value="${item.dia ?? ""}"></label>
          <label>Pulse <input class="reviewPulse" type="number" min="25" max="220" value="${item.pulse ?? ""}"></label>
        </div>
        <div class="checks">
          <label><input class="reviewAfib" type="checkbox"> AFib</label>
          <label><input class="reviewArrhythmia" type="checkbox"> Arrhythmia</label>
        </div>
        <label>Notes <textarea class="reviewNotes" rows="2">${escapeHtml(item.notes || "")}</textarea></label>
        <div class="reviewWarnings">${warnings}</div>
        <div class="actions">
          <button type="button" class="approveReading">Approve</button>
          <button type="button" class="discardReading secondary">Skip</button>
        </div>
      </div>
    </article>`;
  }).join("");
  $("reviewQueue").innerHTML = cards;
}

function reviewPayload(card, item) {
  const date = card.querySelector(".reviewDate").value;
  const time = card.querySelector(".reviewTime").value || "00:00";
  return {
    measured_at: `${date}T${time}`,
    sys: card.querySelector(".reviewSys").value,
    dia: card.querySelector(".reviewDia").value,
    pulse: card.querySelector(".reviewPulse").value,
    afib: card.querySelector(".reviewAfib").checked,
    arrhythmia: card.querySelector(".reviewArrhythmia").checked,
    notes: card.querySelector(".reviewNotes").value,
    image_data: item.image_data,
  };
}

async function approveReviewCard(card) {
  const index = Number(card.dataset.index);
  const item = reviewItems[index];
  const res = await fetch("/api/readings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(reviewPayload(card, item)),
  });
  const body = await res.json();
  if (!res.ok) {
    setBulkStatus(errorMessage(body), true);
    return;
  }
  state = body;
  reviewItems.splice(index, 1);
  render();
  renderReviewQueue();
  setBulkStatus("Reading saved from photo.");
}

function discardReviewCard(card) {
  reviewItems.splice(Number(card.dataset.index), 1);
  renderReviewQueue();
  setBulkStatus("Draft skipped.");
}

function closeModal() {
  modal.hidden = true;
  modal.querySelector("img").removeAttribute("src");
}

form.addEventListener("submit", submitReading);
$("readings").addEventListener("click", (event) => {
  const edit = event.target.closest(".edit");
  const del = event.target.closest(".delete");
  const img = event.target.closest(".thumb");
  if (edit) editReading(edit.dataset.id);
  if (del) deleteReading(del.dataset.id);
  if (img) {
    modal.querySelector("img").src = img.dataset.image;
    modal.hidden = false;
  }
});
$("closeModal").addEventListener("click", closeModal);
modal.addEventListener("click", (event) => {
  if (event.target === modal) closeModal();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !modal.hidden) closeModal();
});
$("clearPhoto").addEventListener("click", clearPhoto);
$("cancelEdit").addEventListener("click", () => {
  resetReadingForm();
  setStatus("");
});
$("choosePhoto").addEventListener("click", () => $("photoInput").click());
$("photoInput").addEventListener("change", (event) => attachImage(event.target.files[0]));
$("photoBox").addEventListener("click", () => $("photoBox").focus());
$("photoBox").addEventListener("paste", (event) => {
  const file = [...event.clipboardData.items].map((i) => i.getAsFile()).find(Boolean);
  attachImage(file);
});
$("photoBox").addEventListener("dragover", (event) => event.preventDefault());
$("photoBox").addEventListener("drop", (event) => {
  event.preventDefault();
  attachImage(event.dataTransfer.files[0]);
});
$("chooseBulkPhotos").addEventListener("click", () => $("bulkPhotoInput").click());
$("bulkPhotoInput").addEventListener("change", (event) => addBulkFiles(event.target.files));
$("bulkDrop").addEventListener("click", () => $("bulkDrop").focus());
$("bulkDrop").addEventListener("paste", (event) => {
  const files = [...event.clipboardData.items].map((item) => item.getAsFile()).filter(Boolean);
  addBulkFiles(files);
});
$("bulkDrop").addEventListener("dragover", (event) => event.preventDefault());
$("bulkDrop").addEventListener("drop", (event) => {
  event.preventDefault();
  addBulkFiles(event.dataTransfer.files);
});
$("analyzeBulkPhotos").addEventListener("click", analyzeBulkPhotos);
$("reviewQueue").addEventListener("click", (event) => {
  const card = event.target.closest(".reviewCard");
  if (!card) return;
  if (event.target.closest(".approveReading")) approveReviewCard(card);
  if (event.target.closest(".discardReading")) discardReviewCard(card);
});
$("importSnapshot").addEventListener("click", () => $("snapshotInput").click());
$("snapshotInput").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const data = new FormData();
  data.append("file", file);
  const res = await fetch("/api/import-snapshot", {
    method: "POST",
    body: data,
  });
  const body = await res.json();
  event.target.value = "";
  if (!res.ok) {
    setStatus(errorMessage(body), true);
    return;
  }
  state = body;
  setStatus(`Restored ${state.imported || 0} new rows from snapshot.`);
  render();
});

$("importLegacyXlsx").addEventListener("click", async () => {
  const res = await fetch("/api/import-xlsx", { method: "POST" });
  const body = await res.json();
  if (!res.ok) {
    setStatus(errorMessage(body), true);
    return;
  }
  state = body;
  setStatus(`Imported ${state.imported || 0} new rows from the legacy workbook.`);
  render();
});

resetReadingForm();
setDefaultBulkDate();
loadState();
