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
    if (target === "player") loadPlayerTracks();
    if (target === "library") {
      loadLibraryFacets();
      loadLibrary();
    }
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
document.getElementById("btn-fresh").addEventListener("click", async () => {
  const dir = document.getElementById("set-download-dir").value.trim() || "downloads";
  const ok = confirm(
    `This will STOP the downloader, DELETE all files inside "${dir}", and reset all progress.\n\nContinue with Fresh Download?`
  );
  if (!ok) return;
  const res = await fetch("/api/fresh-reset", { method: "POST" });
  const data = await res.json();
  if (data.ok) {
    pollStatus();
    pollLogs();
    loadLibrary();
    loadPlayerTracks();
    loadYears();
    loadFailed();
  }
});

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

// Multi-select metadata dropdowns for Library
const msState = {
  starring: new Set(),
  music: new Set(),
  director: new Set(),
  lyricists: new Set(),
  language: new Set(),
};
let msFacetsLoaded = false;
let msFacetData = { starring: [], music: [], director: [], lyricists: [], language: [] };

function renderMsDropdown(el) {
  const field = el.dataset.field;
  const label = el.dataset.label;
  const selected = msState[field];
  const triggerText = selected.size ? `${label} (${selected.size})` : `${label}: All`;

  el.innerHTML = `
    <button type="button" class="ms-trigger ${selected.size ? "has-selection" : ""}">
      <span>${escapeHtml(triggerText)}</span>
      <span>▾</span>
    </button>
    <div class="ms-menu">
      <input type="text" class="ms-search" placeholder="Filter ${escapeHtml(label)}…">
      <div class="ms-list"></div>
    </div>
  `;

  const trigger = el.querySelector(".ms-trigger");
  const searchInput = el.querySelector(".ms-search");
  const listEl = el.querySelector(".ms-list");

  function renderOptions(term = "") {
    const t = term.trim().toLowerCase();
    const items = (msFacetData[field] || []).filter((v) => !t || v.toLowerCase().includes(t));
    if (!items.length) {
      listEl.innerHTML = `<div class="ms-empty">No matches</div>`;
      return;
    }
    listEl.innerHTML = items
      .slice(0, 250)
      .map(
        (v) => `
        <label class="ms-option">
          <input type="checkbox" value="${escapeHtml(v)}" ${selected.has(v) ? "checked" : ""}>
          <span>${escapeHtml(v)}</span>
        </label>`
      )
      .join("");

    listEl.querySelectorAll("input[type='checkbox']").forEach((cb) => {
      cb.addEventListener("change", () => {
        if (cb.checked) selected.add(cb.value);
        else selected.delete(cb.value);
        trigger.querySelector("span").textContent = selected.size ? `${label} (${selected.size})` : `${label}: All`;
        trigger.classList.toggle("has-selection", selected.size > 0);
        loadLibrary();
      });
    });
  }

  renderOptions();
  searchInput.addEventListener("input", () => renderOptions(searchInput.value));
  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    const wasOpen = el.classList.contains("open");
    document.querySelectorAll(".ms-dropdown").forEach((d) => d.classList.remove("open"));
    if (!wasOpen) {
      el.classList.add("open");
      searchInput.focus();
    }
  });
}

document.addEventListener("click", (e) => {
  if (!e.target.closest(".ms-dropdown")) {
    document.querySelectorAll(".ms-dropdown").forEach((d) => d.classList.remove("open"));
  }
});

async function loadLibraryFacets(force = false) {
  if (msFacetsLoaded && !force) return;
  try {
    const res = await fetch("/api/albums/facets");
    msFacetData = await res.json();
    msFacetsLoaded = true;
    document.querySelectorAll(".ms-dropdown").forEach(renderMsDropdown);
  } catch (err) {
    console.error("Failed to load facets:", err);
  }
}

let libraryFavoritesOnly = false;

async function toggleFavoriteAlbum(albumId) {
  const res = await fetch("/api/albums/favorite", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: albumId }),
  });
  const data = await res.json();
  if (!data.ok && data.message) {
    alert(data.message);
  }
  return data;
}

async function loadLibrary() {
  const year = document.getElementById("filter-year").value;
  const page = document.getElementById("filter-page").value;
  const q = document.getElementById("filter-query").value;
  const params = new URLSearchParams();
  if (year) params.set("year", year);
  if (page) params.set("page", page);
  if (q) params.set("q", q);
  if (libraryFavoritesOnly) params.set("favorites", "1");
  ["starring", "music", "director", "lyricists", "language"].forEach((k) => {
    if (msState[k].size) params.set(k, Array.from(msState[k]).join(","));
  });

  const res = await fetch(`/api/albums?${params.toString()}`);
  const data = await res.json();
  document.getElementById("library-count").textContent = `${data.count} album(s)`;

  const grid = document.getElementById("album-grid");
  if (!data.albums || data.albums.length === 0) {
    grid.innerHTML = `<div style="color:var(--muted)">${
      libraryFavoritesOnly ? "No favorite albums yet. Click ♡ on any album to add it." : "No downloaded albums match your filter yet."
    }</div>`;
    return;
  }

  grid.innerHTML = data.albums
    .map((a) => {
      const albumId = a.id || `${a.year}/${a.folder}`;
      return `
      <div class="album-card" data-year="${escapeHtml(a.year)}" data-folder="${escapeHtml(a.folder)}" data-id="${escapeHtml(albumId)}">
        <button type="button" class="album-fav-btn ${a.liked ? "liked" : ""}" data-id="${escapeHtml(albumId)}" title="${a.liked ? "Remove from Favorites" : "Add to Favorites"}">${a.liked ? "♥" : "♡"}</button>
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
      </div>`;
    })
    .join("");

  grid.querySelectorAll(".album-fav-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const result = await toggleFavoriteAlbum(btn.dataset.id);
      if (!result.ok) return;
      if (libraryFavoritesOnly && !result.liked) {
        loadLibrary();
        return;
      }
      btn.classList.toggle("liked", result.liked);
      btn.textContent = result.liked ? "♥" : "♡";
      btn.title = result.liked ? "Remove from Favorites" : "Add to Favorites";
    });
  });

  grid.querySelectorAll(".album-card").forEach((card) => {
    card.addEventListener("click", () => openAlbumModal(card.dataset.year, card.dataset.folder));
  });
}

const favLibraryBtn = document.getElementById("btn-fav-library");
if (favLibraryBtn) {
  favLibraryBtn.addEventListener("click", (e) => {
    libraryFavoritesOnly = !libraryFavoritesOnly;
    const btn = e.currentTarget;
    btn.classList.toggle("fav-active", libraryFavoritesOnly);
    btn.textContent = libraryFavoritesOnly ? "♥ Favorites" : "♡ Favorites";
    loadLibrary();
  });
}

document.getElementById("btn-refresh-library").addEventListener("click", () => {
  loadLibraryFacets(true);
  loadLibrary();
});
document.getElementById("btn-clear-library").addEventListener("click", () => {
  ["filter-year", "filter-page", "filter-query"].forEach((id) => {
    document.getElementById(id).value = "";
  });
  libraryFavoritesOnly = false;
  const favBtn = document.getElementById("btn-fav-library");
  if (favBtn) {
    favBtn.classList.remove("fav-active");
    favBtn.textContent = "♡ Favorites";
  }
  Object.keys(msState).forEach((k) => msState[k].clear());
  document.querySelectorAll(".ms-dropdown").forEach(renderMsDropdown);
  loadLibrary();
});
document.getElementById("filter-year").addEventListener("change", loadLibrary);
["filter-page", "filter-query"].forEach((id) => {
  const el = document.getElementById(id);
  el.addEventListener("input", () => {
    clearTimeout(window._libSearchTimer);
    window._libSearchTimer = setTimeout(loadLibrary, 200);
  });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadLibrary();
  });
});

async function openAlbumModal(year, folder) {
  const res = await fetch(`/api/album/${encodeURIComponent(year)}/${encodeURIComponent(folder)}`);
  const data = await res.json();
  if (!data.ok) return;
  const a = data.album;
  const m = a.metadata || {};

  const allFiles = a.files || [];
  const mp3Files = allFiles.filter((f) => f.name.toLowerCase().endsWith(".mp3"));
  const zipFiles = allFiles.filter((f) => f.name.toLowerCase().endsWith(".zip"));

  const urlPrefix = a.url_prefix || "/downloads";
  const albumTracks = mp3Files.map((f) => {
    const clean = f.name
      .replace(/\.mp3$/i, "")
      .replace(/^\d+\s*[-_.]\s*/, "")
      .replace(/\s*-\s*MassTamilan.*$/i, "")
      .trim();
    return {
      id: `${a.year}/${a.folder}/${f.name}`,
      title: clean || f.name,
      filename: f.name,
      album: m.title || a.folder,
      folder: a.folder,
      year: a.year,
      music: m.music || "",
      poster: a.poster || "",
      url: `${urlPrefix}/${encodeURIComponent(a.year)}/${encodeURIComponent(a.folder)}/${encodeURIComponent(f.name)}`,
      liked: false,
      size_human: f.size_human,
    };
  });

  const playableHtml = mp3Files.length
    ? `<table class="data-table">
        <thead><tr><th style="width:42px">#</th><th>Song</th><th>Size</th><th style="width:80px">Play</th></tr></thead>
        <tbody>
          ${albumTracks
            .map(
              (t, idx) => `
              <tr>
                <td>${idx + 1}</td>
                <td><strong>${escapeHtml(t.title)}</strong></td>
                <td style="color:var(--muted)">${escapeHtml(t.size_human)}</td>
                <td><button type="button" class="btn btn-primary modal-play-btn" data-idx="${idx}" style="padding:4px 10px;font-size:0.78rem">▶ Play</button></td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`
    : `<p style="color:var(--muted)">No extracted MP3 files yet.</p>
       ${zipFiles.length ? `<button type="button" class="btn btn-secondary" id="modal-unzip-btn">Unzip Now</button>` : ""}`;

  const zipHtml = zipFiles.length
    ? `<p style="font-size:0.8rem;color:var(--muted);margin-top:14px"><strong>Archive (ZIP):</strong> ${zipFiles
        .map((f) => `${escapeHtml(f.name)} (${escapeHtml(f.size_human)})`)
        .join(", ")}</p>`
    : "";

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
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          ${
            albumTracks.length
              ? `<button type="button" class="btn btn-primary" id="modal-play-album">▶ Play Album</button>`
              : ""
          }
          <button type="button" class="btn btn-secondary ${a.liked ? "fav-active" : ""}" id="modal-fav-album">${
            a.liked ? "♥ Favorited" : "♡ Favorite Album"
          }</button>
        </div>
      </div>
    </div>
    <h3>Songs</h3>
    ${playableHtml}
    ${zipHtml}
  `;

  const playAlbumBtn = document.getElementById("modal-play-album");
  if (playAlbumBtn) {
    playAlbumBtn.addEventListener("click", () => {
      playerTracks = albumTracks;
      playTrack(0);
    });
  }

  const favAlbumBtn = document.getElementById("modal-fav-album");
  if (favAlbumBtn) {
    const albumId = a.id || `${a.year}/${a.folder}`;
    favAlbumBtn.addEventListener("click", async () => {
      const result = await toggleFavoriteAlbum(albumId);
      if (!result.ok) return;
      loadLibrary();
      openAlbumModal(year, folder);
    });
  }

  document.querySelectorAll(".modal-play-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      playerTracks = albumTracks;
      playTrack(parseInt(btn.dataset.idx, 10));
    });
  });

  const unzipBtn = document.getElementById("modal-unzip-btn");
  if (unzipBtn) {
    unzipBtn.addEventListener("click", async () => {
      unzipBtn.disabled = true;
      unzipBtn.textContent = "Unzipping…";
      await fetch("/api/unzip-all", { method: "POST" });
      openAlbumModal(year, folder);
    });
  }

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

// -------------------------------------------------------------------
// Spotify-style Music Player
// -------------------------------------------------------------------
const audio = document.getElementById("audio-el");
let playerTracks = [];
let playerMode = "all";
let currentTrackIndex = -1;
let isShuffle = false;
let repeatMode = "off"; // off | all | one

function formatTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

async function loadPlayerTracks() {
  const q = document.getElementById("player-search").value.trim();
  const year = document.getElementById("player-year").value;
  const music = document.getElementById("player-music").value;
  const params = new URLSearchParams({ mode: playerMode });
  if (q) params.set("q", q);
  if (year) params.set("year", year);
  if (music) params.set("music", music);

  const res = await fetch(`/api/tracks?${params.toString()}`);
  const data = await res.json();
  playerTracks = data.tracks || [];
  document.getElementById("player-count").textContent = `${data.count} track(s)`;

  const ySel = document.getElementById("player-year");
  if (ySel.options.length <= 1 && (data.years || []).length) {
    data.years.forEach((y) => {
      const opt = document.createElement("option");
      opt.value = y;
      opt.textContent = y;
      ySel.appendChild(opt);
    });
  }

  const mSel = document.getElementById("player-music");
  if (mSel.options.length <= 1 && (data.music_directors || []).length) {
    data.music_directors.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      mSel.appendChild(opt);
    });
  }

  renderPlayerTracks();
}

function renderPlayerTracks() {
  const tbody = document.getElementById("player-tbody");
  if (!playerTracks.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="color:var(--muted)">No extracted MP3 tracks found. Click "Unzip All Existing" if you have ZIP files.</td></tr>`;
    return;
  }

  const currentId = currentTrackIndex >= 0 && playerTracks[currentTrackIndex] ? playerTracks[currentTrackIndex].id : "";
  tbody.innerHTML = playerTracks
    .map(
      (t, i) => `
      <tr class="${t.id === currentId ? "playing" : ""}" data-index="${i}">
        <td>${t.id === currentId ? "▶" : i + 1}</td>
        <td><strong>${escapeHtml(t.title)}</strong></td>
        <td>${escapeHtml(t.album)}</td>
        <td>${escapeHtml(t.music || "—")}</td>
        <td>${escapeHtml(t.year)}</td>
        <td>${escapeHtml(t.size_human)}</td>
        <td><button class="like-btn ${t.liked ? "liked" : ""}" data-id="${escapeHtml(t.id)}" title="Favorite">${t.liked ? "♥" : "♡"}</button></td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll("tr").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.classList.contains("like-btn")) return;
      playTrack(parseInt(row.dataset.index, 10));
    });
  });

  tbody.querySelectorAll(".like-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const id = btn.dataset.id;
      const res = await fetch("/api/player/favorite", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      });
      const data = await res.json();
      if (data.ok) {
        const track = playerTracks.find((t) => t.id === id);
        if (track) track.liked = data.liked;
        btn.classList.toggle("liked", data.liked);
        btn.textContent = data.liked ? "♥" : "♡";
      }
    });
  });
}

function playTrack(index) {
  if (index < 0 || index >= playerTracks.length) return;
  currentTrackIndex = index;
  const t = playerTracks[index];
  audio.src = t.url;
  audio.play().catch(() => {});

  document.getElementById("pb-title").textContent = t.title;
  document.getElementById("pb-sub").textContent = `${t.album} · ${t.music || t.year}`;
  const pbLike = document.getElementById("pb-like");
  if (pbLike) {
    pbLike.classList.toggle("liked", !!t.liked);
    pbLike.textContent = t.liked ? "♥" : "♡";
  }
  const poster = document.getElementById("pb-poster");
  if (t.poster) {
    poster.src = t.poster;
    poster.classList.remove("hidden");
  } else {
    poster.classList.add("hidden");
  }
  document.getElementById("pb-play").textContent = "❚❚";
  renderPlayerTracks();
  const activeRow = document.querySelector("#player-tbody tr.playing");
  if (activeRow) {
    activeRow.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  fetch("/api/player/played", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: t.id }),
  }).catch(() => {});
}

function playNext() {
  if (!playerTracks.length) return;
  if (repeatMode === "one") {
    playTrack(currentTrackIndex);
    return;
  }
  if (isShuffle) {
    playTrack(Math.floor(Math.random() * playerTracks.length));
    return;
  }
  const next = currentTrackIndex + 1;
  if (next < playerTracks.length) playTrack(next);
  else if (repeatMode === "all") playTrack(0);
}

function playPrev() {
  if (!playerTracks.length) return;
  if (audio.currentTime > 3) {
    audio.currentTime = 0;
    return;
  }
  const prev = currentTrackIndex - 1;
  playTrack(prev >= 0 ? prev : playerTracks.length - 1);
}

document.getElementById("pb-play").addEventListener("click", () => {
  if (!audio.src) {
    if (playerTracks.length) playTrack(0);
    return;
  }
  if (audio.paused) {
    audio.play().catch(() => {});
    document.getElementById("pb-play").textContent = "❚❚";
  } else {
    audio.pause();
    document.getElementById("pb-play").textContent = "▶";
  }
});

document.getElementById("pb-next").addEventListener("click", playNext);
document.getElementById("pb-prev").addEventListener("click", playPrev);
document.getElementById("pb-shuffle").addEventListener("click", (e) => {
  isShuffle = !isShuffle;
  e.target.classList.toggle("active", isShuffle);
});
document.getElementById("pb-repeat").addEventListener("click", (e) => {
  repeatMode = repeatMode === "off" ? "all" : repeatMode === "all" ? "one" : "off";
  e.target.textContent = repeatMode === "one" ? "↻1" : "↻";
  e.target.classList.toggle("active", repeatMode !== "off");
});

audio.addEventListener("ended", playNext);
audio.addEventListener("timeupdate", () => {
  if (!audio.duration) return;
  document.getElementById("pb-current").textContent = formatTime(audio.currentTime);
  document.getElementById("pb-duration").textContent = formatTime(audio.duration);
  document.getElementById("pb-progress").value = (audio.currentTime / audio.duration) * 100;
});

document.getElementById("pb-progress").addEventListener("input", (e) => {
  if (audio.duration) {
    audio.currentTime = (parseFloat(e.target.value) / 100) * audio.duration;
  }
});

document.getElementById("pb-volume").addEventListener("input", (e) => {
  audio.volume = parseFloat(e.target.value);
});

document.getElementById("pb-mute").addEventListener("click", (e) => {
  audio.muted = !audio.muted;
  e.target.textContent = audio.muted ? "🔇" : "🔊";
});

document.getElementById("pb-like").addEventListener("click", async () => {
  if (currentTrackIndex < 0 || !playerTracks[currentTrackIndex]) return;
  const track = playerTracks[currentTrackIndex];
  const res = await fetch("/api/player/favorite", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: track.id }),
  });
  const data = await res.json();
  if (data.ok) {
    track.liked = data.liked;
    const pbLike = document.getElementById("pb-like");
    pbLike.classList.toggle("liked", data.liked);
    pbLike.textContent = data.liked ? "♥" : "♡";
    renderPlayerTracks();
  }
});

document.querySelectorAll(".playlist-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".playlist-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    playerMode = btn.dataset.mode;
    loadPlayerTracks();
  });
});

document.getElementById("player-search").addEventListener("input", () => {
  clearTimeout(window._pSearchTimer);
  window._pSearchTimer = setTimeout(loadPlayerTracks, 200);
});
document.getElementById("player-year").addEventListener("change", loadPlayerTracks);
document.getElementById("player-music").addEventListener("change", loadPlayerTracks);

document.getElementById("btn-unzip-all").addEventListener("click", async () => {
  const statusEl = document.getElementById("unzip-status");
  statusEl.textContent = "Scanning and unzipping…";
  const res = await fetch("/api/unzip-all", { method: "POST" });
  const data = await res.json();
  statusEl.textContent = `Scanned ${data.zips_scanned} ZIP(s), extracted ${data.files_extracted} new file(s).`;
  loadPlayerTracks();
});

document.addEventListener("keydown", (e) => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  if (e.code === "Space" && audio.src) {
    e.preventDefault();
    document.getElementById("pb-play").click();
  } else if (e.code === "ArrowRight" && audio.duration) {
    audio.currentTime = Math.min(audio.duration, audio.currentTime + 5);
  } else if (e.code === "ArrowLeft" && audio.duration) {
    audio.currentTime = Math.max(0, audio.currentTime - 5);
  }
});

// -------------------------------------------------------------------
// Web Audio API DSP Engine (10-Band EQ + Compressor + Visualizer)
// -------------------------------------------------------------------
const EQ_BANDS = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
const EQ_LABELS = ["32", "64", "125", "250", "500", "1k", "2k", "4k", "8k", "16k"];
const EQ_PRESETS = {
  flat: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  bass: [7, 6, 4, 2, 0, 0, 1, 2, 2, 1],
  vocal: [-2, -1, 0, 2, 4, 4, 3, 2, 1, 0],
  cinema: [5, 4, 2, 0, -1, 0, 2, 3, 4, 3],
  rock: [5, 4, 2, -1, -2, 0, 2, 4, 5, 5],
  classical: [0, 0, 0, 0, 0, 0, 1, 2, 3, 4],
  latenight: [-3, -1, 1, 2, 2, 2, 1, 0, -1, -2],
};

let audioCtx = null;
let eqFilters = [];
let compressorNode = null;
let analyserNode = null;
let vizRafId = null;

function initAudioEngine() {
  if (audioCtx) {
    if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
    return;
  }
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return;
  audioCtx = new AudioCtx();
  const source = audioCtx.createMediaElementSource(audio);

  eqFilters = EQ_BANDS.map((freq, idx) => {
    const f = audioCtx.createBiquadFilter();
    f.type = idx === 0 ? "lowshelf" : idx === EQ_BANDS.length - 1 ? "highshelf" : "peaking";
    f.frequency.value = freq;
    f.Q.value = 1.2;
    f.gain.value = 0;
    return f;
  });

  compressorNode = audioCtx.createDynamicsCompressor();
  compressorNode.threshold.value = -18;
  compressorNode.knee.value = 24;
  compressorNode.ratio.value = 4;
  compressorNode.attack.value = 0.003;
  compressorNode.release.value = 0.25;

  analyserNode = audioCtx.createAnalyser();
  analyserNode.fftSize = 128;

  // Chain: source -> EQ filters -> compressor (optional) -> analyser -> destination
  let node = source;
  eqFilters.forEach((f) => {
    node.connect(f);
    node = f;
  });
  node.connect(compressorNode);
  compressorNode.connect(analyserNode);
  analyserNode.connect(audioCtx.destination);

  applySavedEqState();
  startVisualizer();
}

function applyEqGains(gains) {
  gains.forEach((g, idx) => {
    const input = document.getElementById(`eq-band-${idx}`);
    const valEl = document.getElementById(`eq-val-${idx}`);
    if (input) input.value = g;
    if (valEl) valEl.textContent = `${g > 0 ? "+" : ""}${g}`;
    if (eqFilters[idx]) eqFilters[idx].gain.value = g;
  });
  localStorage.setItem("eq_gains", JSON.stringify(gains));
}

function applySavedEqState() {
  const savedPreset = localStorage.getItem("eq_preset") || "flat";
  const savedGains = JSON.parse(localStorage.getItem("eq_gains") || "null");
  const savedComp = localStorage.getItem("eq_compressor");
  document.getElementById("eq-preset").value = savedPreset;
  if (savedComp !== null) {
    document.getElementById("eq-compressor").checked = savedComp === "true";
  }
  const gains = Array.isArray(savedGains) && savedGains.length === 10
    ? savedGains
    : EQ_PRESETS[savedPreset] || EQ_PRESETS.flat;
  applyEqGains(gains);
  updateCompressorState();
}

function updateCompressorState() {
  if (!compressorNode) return;
  const enabled = document.getElementById("eq-compressor").checked;
  compressorNode.ratio.value = enabled ? 4 : 1;
  compressorNode.threshold.value = enabled ? -18 : 0;
  localStorage.setItem("eq_compressor", String(enabled));
}

function buildEqSliders() {
  const wrap = document.getElementById("eq-sliders");
  wrap.innerHTML = EQ_LABELS.map(
    (label, idx) => `
      <div class="eq-band">
        <span id="eq-val-${idx}">0</span>
        <input type="range" id="eq-band-${idx}" min="-12" max="12" step="1" value="0">
        <span>${label}</span>
      </div>`
  ).join("");

  EQ_LABELS.forEach((_, idx) => {
    document.getElementById(`eq-band-${idx}`).addEventListener("input", () => {
      const gains = EQ_LABELS.map((__, i) => parseInt(document.getElementById(`eq-band-${i}`).value, 10));
      applyEqGains(gains);
      document.getElementById("eq-preset").value = "flat";
    });
  });
}

function startVisualizer() {
  const canvas = document.getElementById("eq-visualizer");
  if (!canvas || !analyserNode) return;
  const ctx = canvas.getContext("2d");
  const bufferLen = analyserNode.frequencyBinCount;
  const data = new Uint8Array(bufferLen);

  function draw() {
    vizRafId = requestAnimationFrame(draw);
    analyserNode.getByteFrequencyData(data);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const barW = canvas.width / bufferLen;
    for (let i = 0; i < bufferLen; i++) {
      const v = data[i] / 255;
      const h = Math.max(2, v * canvas.height);
      const grad = ctx.createLinearGradient(0, canvas.height - h, 0, canvas.height);
      grad.addColorStop(0, "#6ea8ff");
      grad.addColorStop(1, "#4f8cff");
      ctx.fillStyle = grad;
      ctx.fillRect(i * barW + 1, canvas.height - h, Math.max(1, barW - 2), h);
    }
  }
  if (!vizRafId) draw();
}

buildEqSliders();
document.getElementById("btn-eq-toggle").addEventListener("click", () => {
  document.getElementById("eq-panel").classList.toggle("hidden");
  initAudioEngine();
});
document.getElementById("eq-preset").addEventListener("change", (e) => {
  const preset = e.target.value;
  localStorage.setItem("eq_preset", preset);
  applyEqGains(EQ_PRESETS[preset] || EQ_PRESETS.flat);
});
document.getElementById("eq-compressor").addEventListener("change", updateCompressorState);
document.getElementById("eq-reset").addEventListener("click", () => {
  document.getElementById("eq-preset").value = "flat";
  localStorage.setItem("eq_preset", "flat");
  applyEqGains(EQ_PRESETS.flat);
});
audio.addEventListener("play", initAudioEngine);
