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
        <td>${i + 1}</td>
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
  const poster = document.getElementById("pb-poster");
  if (t.poster) {
    poster.src = t.poster;
    poster.classList.remove("hidden");
  } else {
    poster.classList.add("hidden");
  }
  document.getElementById("pb-play").textContent = "❚❚";
  renderPlayerTracks();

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
