function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let val = bytes;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i++;
  }
  return `${val.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function escapeHtml(str) {
  return String(str || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// Tabs
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.tab;
    document.getElementById(`tab-${target}`).classList.add("active");
    if (target === "library") loadLibrary();
    if (target === "years") loadYears();
    if (target === "failed") loadFailed();
  });
});

// Controls
async function sendControl(action) {
  await fetch("/api/control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
  pollStatus();
}

document.getElementById("btn-start").addEventListener("click", () => sendControl("start"));
document.getElementById("btn-pause").addEventListener("click", () => sendControl("pause"));
document.getElementById("btn-resume").addEventListener("click", () => sendControl("resume"));
document.getElementById("btn-stop").addEventListener("click", () => sendControl("stop"));

// Settings
document.getElementById("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      start_year: parseInt(document.getElementById("set-start-year").value, 10),
      end_year: parseInt(document.getElementById("set-end-year").value, 10),
      request_delay: parseFloat(document.getElementById("set-delay").value),
      download_poster: document.getElementById("set-poster").checked,
      download_dir: document.getElementById("set-download-dir").value.trim(),
    }),
  });
  pollStatus();
});

// Populate year filter dropdown
function populateYearFilter(startYear, endYear) {
  const sel = document.getElementById("filter-year");
  if (sel.options.length > 1) return;
  for (let y = startYear; y <= endYear; y++) {
    const opt = document.createElement("option");
    opt.value = String(y);
    opt.textContent = String(y);
    sel.appendChild(opt);
  }
}

let settingsLoaded = false;

async function pollStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();

    document.getElementById("status-badge").textContent = data.status;
    const dot = document.getElementById("status-dot");
    dot.className = "brand-dot";
    const sLow = (data.status || "").toLowerCase();
    if (sLow.includes("run")) dot.classList.add("running");
    else if (sLow.includes("pause")) dot.classList.add("paused");
    else if (sLow.includes("wait")) dot.classList.add("waiting");
    else if (sLow.includes("error")) dot.classList.add("error");

    document.getElementById("stat-years").textContent = data.stats.completed_years;
    document.getElementById("stat-albums").textContent = data.stats.completed_albums;
    document.getElementById("stat-failed").textContent = data.stats.failed_albums;
    document.getElementById("failed-pill").textContent = data.stats.failed_albums;
    document.getElementById("stat-disk").textContent = formatBytes(data.stats.disk_usage_bytes);

    document.getElementById("cur-year").textContent = data.current_year || "—";
    document.getElementById("cur-page").textContent = data.current_page
      ? `${data.current_page} / ${data.total_pages || "?"}`
      : "—";
    document.getElementById("cur-album").textContent = data.current_album || "—";
    document.getElementById("cur-speed").textContent = data.download_speed_bps
      ? `${formatBytes(data.download_speed_bps)}/s`
      : "—";
    document.getElementById("cur-file").textContent = data.current_file || "Idle";
    document.getElementById("progress-fill").style.width = `${data.file_progress_pct || 0}%`;
    document.getElementById("progress-bytes").textContent = `${formatBytes(data.file_downloaded_bytes)} / ${formatBytes(data.file_total_bytes)}`;
    document.getElementById("progress-pct").textContent = `${data.file_progress_pct || 0}%`;

    if (!settingsLoaded && data.settings) {
      document.getElementById("set-start-year").value = data.settings.start_year;
      document.getElementById("set-end-year").value = data.settings.end_year;
      document.getElementById("set-delay").value = data.settings.request_delay;
      document.getElementById("set-poster").checked = data.settings.download_poster;
      document.getElementById("set-download-dir").value = data.settings.download_dir || "downloads";
      populateYearFilter(data.settings.start_year, data.settings.end_year);
      settingsLoaded = true;
    }
  } catch (err) {
    console.error("Status poll failed:", err);
  }
}

let latestLogs = [];

async function pollLogs() {
  try {
    const res = await fetch("/api/logs?limit=120");
    const data = await res.json();
    latestLogs = data.logs || [];
    const box = document.getElementById("log-box");
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.innerHTML = latestLogs
      .map(
        (l) =>
          `<div class="log-line log-${escapeHtml(l.level)}"><span class="log-time">[${escapeHtml(l.time)}]</span>${escapeHtml(l.message)}</div>`
      )
      .join("");
    if (atBottom) box.scrollTop = box.scrollHeight;
  } catch (err) {
    console.error("Log poll failed:", err);
  }
}

document.getElementById("btn-copy-logs").addEventListener("click", async () => {
  const btn = document.getElementById("btn-copy-logs");
  const lines = latestLogs
    .slice(-10)
    .map((l) => `[${l.time}] ${l.message}`)
    .join("\n");
  try {
    await navigator.clipboard.writeText(lines);
    btn.textContent = "Copied!";
    setTimeout(() => (btn.textContent = "Copy Last 10 Lines"), 1500);
  } catch (err) {
    console.error("Clipboard copy failed:", err);
  }
});

async function loadLibrary() {
  const year = document.getElementById("filter-year").value;
  const page = document.getElementById("filter-page").value;
  const q = document.getElementById("filter-query").value;
  const params = new URLSearchParams();
  if (year) params.set("year", year);
  if (page) params.set("page", page);
  if (q) params.set("q", q);

  const res = await fetch(`/api/albums?${params.toString()}`);
  const data = await res.json();
  document.getElementById("library-count").textContent = `${data.count} album(s)`;

  const grid = document.getElementById("album-grid");
  if (!data.albums || data.albums.length === 0) {
    grid.innerHTML = `<div style="color:var(--muted)">No downloaded albums match your filter yet.</div>`;
    return;
  }

  grid.innerHTML = data.albums
    .map(
      (a) => `
      <div class="album-card" data-year="${escapeHtml(a.year)}" data-folder="${escapeHtml(a.folder)}">
        ${
          a.poster
            ? `<img class="album-poster" src="${escapeHtml(a.poster)}" alt="${escapeHtml(a.title)}">`
            : `<div class="album-poster">No Poster</div>`
        }
        <div class="album-info">
          <div class="album-title">${escapeHtml(a.title)}</div>
          <div class="album-meta">${escapeHtml(a.year)} · ${escapeHtml(a.music || "Unknown Music")}</div>
          <span class="badge">${escapeHtml(a.downloaded_type || "Saved")}</span>
          ${a.page ? `<span class="badge">Pg ${escapeHtml(a.page)}</span>` : ""}
        </div>
      </div>`
    )
    .join("");

  grid.querySelectorAll(".album-card").forEach((card) => {
    card.addEventListener("click", () => openAlbumModal(card.dataset.year, card.dataset.folder));
  });
}

document.getElementById("btn-refresh-library").addEventListener("click", loadLibrary);
document.getElementById("filter-year").addEventListener("change", loadLibrary);

async function openAlbumModal(year, folder) {
  const res = await fetch(`/api/album/${encodeURIComponent(year)}/${encodeURIComponent(folder)}`);
  const data = await res.json();
  if (!data.ok) return;
  const a = data.album;
  const m = a.metadata || {};

  const filesHtml = (a.files || [])
    .map((f) => `<li>${escapeHtml(f.name)} <span style="color:var(--muted)">(${escapeHtml(f.size_human)})</span></li>`)
    .join("");

  const tracksHtml = (m.tracks || [])
    .map(
      (t, i) =>
        `<tr><td>${i + 1}</td><td>${escapeHtml(t.name)}</td><td>${escapeHtml(t.artists)}</td><td>${escapeHtml(t.length)}</td></tr>`
    )
    .join("");

  document.getElementById("modal-content").innerHTML = `
    <div class="modal-header">
      ${a.poster ? `<img src="${escapeHtml(a.poster)}" alt="poster">` : ""}
      <div class="modal-meta">
        <h2 style="margin:0 0 8px">${escapeHtml(m.title || a.folder)}</h2>
        <p><strong>Year:</strong> ${escapeHtml(a.year)} ${m.page ? `(Page ${escapeHtml(m.page)})` : ""}</p>
        <p><strong>Starring:</strong> ${escapeHtml(m.starring || "—")}</p>
        <p><strong>Music:</strong> ${escapeHtml(m.music || "—")}</p>
        <p><strong>Director:</strong> ${escapeHtml(m.director || "—")}</p>
        <p><strong>Lyricists:</strong> ${escapeHtml(m.lyricists || "—")}</p>
        <p><strong>Language:</strong> ${escapeHtml(m.language || "—")}</p>
        <p><strong>Local Folder:</strong> <code>${escapeHtml(a.path)}</code></p>
      </div>
    </div>
    <h3>Downloaded Files</h3>
    <ul>${filesHtml || "<li>No media files found</li>"}</ul>
    ${
      tracksHtml
        ? `<h3>Track List</h3><table class="data-table"><thead><tr><th>#</th><th>Track</th><th>Artists</th><th>Length</th></tr></thead><tbody>${tracksHtml}</tbody></table>`
        : ""
    }
  `;
  document.getElementById("album-modal").classList.remove("hidden");
}

document.getElementById("modal-close").addEventListener("click", () => {
  document.getElementById("album-modal").classList.add("hidden");
});

document.getElementById("album-modal").addEventListener("click", (e) => {
  if (e.target.id === "album-modal") {
    document.getElementById("album-modal").classList.add("hidden");
  }
});

async function loadYears() {
  const res = await fetch("/api/years");
  const data = await res.json();
  const tbody = document.getElementById("years-tbody");
  tbody.innerHTML = (data.years || [])
    .map((y) => {
      const cls = y.status === "Completed" ? "completed" : y.status === "In Progress" ? "progress" : "";
      return `<tr>
        <td>${escapeHtml(y.year)}</td>
        <td><span class="badge ${cls}">${escapeHtml(y.status)}</span></td>
        <td>${y.current_page || "—"}</td>
        <td>${y.total_pages || "—"}</td>
        <td>${y.completed_albums}</td>
        <td>${y.failed_albums}</td>
      </tr>`;
    })
    .join("");
}

async function loadFailed() {
  const res = await fetch("/api/failed");
  const data = await res.json();
  const tbody = document.getElementById("failed-tbody");
  if (!data.failed || data.failed.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" style="color:var(--muted)">No failed albums.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.failed
    .map(
      (f) => `<tr>
        <td>${escapeHtml(f.year)}</td>
        <td>${escapeHtml(f.page)}</td>
        <td>${escapeHtml(f.title)}</td>
        <td>${escapeHtml(f.time)}</td>
        <td><button class="btn btn-secondary retry-one" data-year="${escapeHtml(f.year)}" data-url="${escapeHtml(f.url)}">Retry</button></td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll(".retry-one").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await fetch("/api/retry", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ year: btn.dataset.year, url: btn.dataset.url }),
      });
      loadFailed();
      pollStatus();
    });
  });
}

document.getElementById("btn-retry-all").addEventListener("click", async () => {
  await fetch("/api/retry", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  loadFailed();
  pollStatus();
});

pollStatus();
pollLogs();
setInterval(pollStatus, 1500);
setInterval(pollLogs, 2500);
