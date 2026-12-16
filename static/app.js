const $ = s => document.querySelector(s);
const form = $("#form"), url = $("#url"), msg = $("#message"), jobs = $("#jobs"), submit = $("#submit");
const platformEl = $("#platform"), metaPreview = $("#metaPreview"), previewBtn = $("#preview");
const permission = $("#permission"), quality = $("#quality"), photos = $("#photos"), videos = $("#videos");
const searchEl = $("#search"), statusEl = $("#statusFilter");
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let capItems = 25;
fetch("/api/capabilities").then(r => r.json()).then(c => {
  capItems = c.max_items_per_job || 25;
  $("#capItems").textContent = capItems;
}).catch(() => { $("#capItems").textContent = "25"; });

function detectPlatform() {
  let v;
  try { v = new URL(url.value.trim()); } catch { platformEl.textContent = ""; return; }
  const h = v.hostname.toLowerCase();
  if (h.endsWith("instagram.com")) platformEl.textContent = "Detected: Instagram";
  else if (h.endsWith("facebook.com")) platformEl.textContent = "Detected: Facebook";
  else platformEl.textContent = "Unsupported host: only instagram.com and facebook.com are supported.";
}

async function showPreview() {
  msg.textContent = ""; metaPreview.classList.add("hidden");
  const u = url.value.trim();
  if (!u) { msg.textContent = "Paste a URL first."; return; }
  metaPreview.classList.remove("hidden");
  metaPreview.innerHTML = "<em>Checking public availability…</em>";
  try {
    const r = await fetch("/api/metadata?url=" + encodeURIComponent(u));
    const d = await r.json();
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Preview failed");
    metaPreview.innerHTML = "<strong>" + esc(d.title || d.uploader || "Public media") + "</strong>" +
      (d.thumbnail ? "<img src='" + esc(d.thumbnail) + "' alt='' referrerpolicy='no-referrer'>" : "") +
      "<small>" + esc(d.platform) + " · " + esc(d.estimated_items) + " item(s) found anonymously</small>" +
      (d.preview || []).slice(0, 3).map(e => "<div class='mrow'>" + (e.thumbnail ? "<img src='" + esc(e.thumbnail) + "' alt='' referrerpolicy='no-referrer'>" : "") + "<span>" + esc(e.title || "Media") + "</span></div>").join("") +
      "<small class='muted'>" + esc(d.note) + "</small>";
  } catch (e) {
    metaPreview.innerHTML = "<small class='err'>" + esc(e.message) + "</small>";
  }
}

form.addEventListener("submit", async e => {
  e.preventDefault();
  submit.disabled = true; msg.textContent = "Adding link to queue…";
  if (!permission.checked) { msg.textContent = "Please confirm you own this media or have permission to save it."; submit.disabled = false; return; }
  const media = []; if (photos.checked) media.push("photos"); if (videos.checked) media.push("videos");
  if (!media.length) { msg.textContent = "Choose photos, videos or both."; submit.disabled = false; return; }
  try {
    const r = await fetch("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: url.value.trim(), mode: "single", quality: quality.value, media, confirm_permission: true }) });
    const d = await r.json();
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Unable to add link");
    msg.textContent = "Queued! The worker will process anonymously accessible media.";
    url.value = ""; platformEl.textContent = ""; metaPreview.classList.add("hidden");
    await refresh();
  } catch (e) { msg.textContent = e.message; }
  finally { submit.disabled = false; }
});

function fileLink(jobId, f) {
  return "/api/files/" + encodeURIComponent(jobId) + "/" + f.split("/").map(encodeURIComponent).join("/");
}

async function refresh() {
  const params = new URLSearchParams();
  if (statusEl.value) params.set("status", statusEl.value);
  if (searchEl.value.trim()) params.set("q", searchEl.value.trim());
  try {
    const r = await fetch("/api/jobs?" + params.toString());
    if (!r.ok) throw new Error("Could not load queue");
    const data = await r.json();
    if (!data.length) { jobs.innerHTML = "<div class='empty'>No jobs match. Add a public link to get started.</div>"; return; }
    jobs.innerHTML = data.map(j => {
      const files = j.files || [];
      return "<article class='job'>" +
        "<div><strong>" + esc(j.url) + "</strong><small>" + new Date(j.created * 1000).toLocaleString() +
        " · " + esc(j.quality) + " · " + esc((j.media || []).join(", ")) + "</small>" +
        "<div class='progress'><div class='bar' style='width:" +
        (j.progress_total ? Math.round(100 * (j.progress_done || 0) / j.progress_total) : (j.status === "completed" ? 100 : 0)) +
        "%'></div></div>" +
        "<small>" + esc(j.progress_done || 0) + "/" + esc(j.progress_total || 0) + " links" +
        (j.message ? " · " + esc(j.message) : "") + "</small>" +
        (files.length ? "<div class='thumbs'>" + files.filter(f => !f.endsWith(".info.json")).slice(0, 8).map(f =>
          "<a href='" + fileLink(j.id, f) + "' download><img src='" + fileLink(j.id, f) + "' alt='" + esc(f.split("/").pop()) + "' onerror=\"this.style.display='none'\"></a>").join("") + "</div>" : "") +
        (files.length ? "<div class='files'><a class='zip' href='/api/jobs/" + j.id + "/archive' download>Download all as ZIP</a>" +
          files.map(f => "<a href='" + fileLink(j.id, f) + "' download>" + esc(f.split("/").pop()) + "</a>").join("") + "</div>" : "") +
        (j.error ? "<small class='err'>" + esc(j.error.slice(-400)) + "</small>" : "") +
        "</div><span class='status s-" + esc(j.status) + "'>" + esc(j.status) + "</span>" +
        "<div class='actions'>" +
        (["completed", "failed", "canceled", "expired"].includes(j.status) ? "<button data-retry='" + j.id + "'>Retry</button>" : "") +
        (["queued", "running", "claimed"].includes(j.status) ? "<button data-cancel='" + j.id + "'>Cancel</button>" : "") +
        "<button class='danger' data-del='" + j.id + "'>Delete</button></div></article>";
    }).join("");
  } catch (e) { jobs.innerHTML = "<div class='empty'>" + esc(e.message) + "</div>"; }
}

jobs.addEventListener("click", async e => {
  const t = e.target;
  const id = t.dataset.retry || t.dataset.cancel || t.dataset.del;
  if (!id) return;
  if (t.dataset.del && !confirm("Delete this job and its downloaded files? This cannot be undone.")) return;
  try {
    const method = t.dataset.retry ? "POST" : t.dataset.cancel ? "POST" : "DELETE";
    const path = t.dataset.retry ? "/api/jobs/" + id + "/retry" : t.dataset.cancel ? "/api/jobs/" + id + "/cancel" : "/api/jobs/" + id;
    const r = await fetch(path, { method });
    if (!r.ok) { const d = await r.json(); throw new Error(typeof d.detail === "string" ? d.detail : "Action failed"); }
    await refresh();
  } catch (err) { msg.textContent = err.message; }
});

url.addEventListener("input", detectPlatform);
previewBtn.addEventListener("click", showPreview);
$("#refresh").addEventListener("click", refresh);
searchEl.addEventListener("input", () => { clearTimeout(window.__t); window.__t = setTimeout(refresh, 300); });
statusEl.addEventListener("change", refresh);
refresh();
setInterval(refresh, 4000);
