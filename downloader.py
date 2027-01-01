"""Resumable Masstamilan album downloader engine with pause/resume/stop controls."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.masstamilan.dev"
INDEX_URL = f"{BASE_URL}/movie-index"

DEFAULT_START_YEAR = 1990
DEFAULT_END_YEAR = 2027
DEFAULT_DOWNLOAD_DIR = "downloads"
DEFAULT_STATE_FILE = "state.json"
DEFAULT_REQUEST_DELAY = 1.5
DEFAULT_DOWNLOAD_POSTER = True

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

CHUNK_SIZE = 64 * 1024  # 64 KB
MAX_RETRIES = 4
RETRY_BACKOFFS = [5, 15, 30, 60]


def sanitize_filename(name: str) -> str:
    """Make a string safe for Windows folder/file names."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.rstrip(". ")
    return cleaned or "unnamed"


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    for unit in ("KB", "MB", "GB", "TB"):
        num_bytes /= 1024.0
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
    return f"{num_bytes:.1f} PB"


class DownloaderEngine:
    """Background-thread downloader with persistent atomic state and pause/resume."""

    def __init__(
        self,
        download_dir: str = DEFAULT_DOWNLOAD_DIR,
        state_file: str = DEFAULT_STATE_FILE,
        log_file: str = "errors.log",
    ) -> None:
        self.download_dir = Path(download_dir)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = Path(state_file)
        self.log_file = Path(log_file)

        self._lock = threading.RLock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set == running, cleared == paused
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._logs: deque[dict[str, str]] = deque(maxlen=300)
        self._session = requests.Session()
        self._session.headers.update(HEADERS)

        self.start_year = DEFAULT_START_YEAR
        self.end_year = DEFAULT_END_YEAR
        self.request_delay = DEFAULT_REQUEST_DELAY
        self.download_poster = DEFAULT_DOWNLOAD_POSTER
        self.auto_unzip = True
        self._favorites_file = Path("player_data.json")
        self._player_data: dict[str, Any] = self._load_player_data()

        self.status: str = "Idle"  # Idle | Running | Paused | Waiting for Internet | Stopped | Completed | Error
        self.current_year: Optional[str] = None
        self.current_page: int = 0
        self.total_pages: int = 0
        self.current_album: str = ""
        self.current_file: str = ""
        self.file_downloaded_bytes: int = 0
        self.file_total_bytes: int = 0
        self.download_speed_bps: float = 0.0
        self.last_error: str = ""

        # File error logger
        self._error_logger = logging.getLogger("masstamilan_errors")
        if not self._error_logger.handlers:
            self._error_logger.setLevel(logging.ERROR)
            fh = logging.FileHandler(self.log_file, encoding="utf-8")
            fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            self._error_logger.addHandler(fh)

        self.state: dict[str, Any] = self._load_state()
        self._log("Downloader engine initialized.")

    # ------------------------------------------------------------------
    # State persistence (atomic write)
    # ------------------------------------------------------------------
    def _default_state(self) -> dict[str, Any]:
        return {
            "completed_years": [],
            "years": {},
            "settings": {
                "start_year": self.start_year,
                "end_year": self.end_year,
                "request_delay": self.request_delay,
                "download_poster": self.download_poster,
                "download_dir": str(self.download_dir),
            },
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }

    def _load_state(self) -> dict[str, Any]:
        if not self.state_file.exists():
            return self._default_state()
        try:
            with self.state_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
            settings = data.get("settings", {})
            self.start_year = int(settings.get("start_year", DEFAULT_START_YEAR))
            self.end_year = int(settings.get("end_year", DEFAULT_END_YEAR))
            self.request_delay = float(settings.get("request_delay", DEFAULT_REQUEST_DELAY))
            self.download_poster = bool(settings.get("download_poster", DEFAULT_DOWNLOAD_POSTER))
            saved_dir = settings.get("download_dir")
            if saved_dir:
                self.download_dir = Path(saved_dir)
                self.download_dir.mkdir(parents=True, exist_ok=True)
            data.setdefault("completed_years", [])
            data.setdefault("years", {})
            return data
        except Exception as exc:
            self._log(f"Could not read state.json ({exc}); starting fresh.", level="warning")
            return self._default_state()

    def _save_state(self) -> None:
        with self._lock:
            self.state["settings"] = {
                "start_year": self.start_year,
                "end_year": self.end_year,
                "request_delay": self.request_delay,
                "download_poster": self.download_poster,
                "download_dir": str(self.download_dir),
            }
            self.state["updated_at"] = datetime.now().isoformat(timespec="seconds")
            tmp_path = self.state_file.with_suffix(".json.tmp")
            with tmp_path.open("w", encoding="utf-8") as f:
                json.dump(self.state, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, self.state_file)

    def _is_album_downloaded_globally(self, album_url: str, album_title: str = "") -> bool:
        """Check if an album URL or normalized album name was already downloaded in any year."""
        for ys in self.state.get("years", {}).values():
            if album_url in ys.get("completed_albums", []):
                return True
        if album_title and self.download_dir.exists():
            safe_name = sanitize_filename(album_title).lower()
            for ydir in self.download_dir.iterdir():
                if not ydir.is_dir():
                    continue
                for adir in ydir.iterdir():
                    if adir.is_dir() and adir.name.strip().lower() == safe_name:
                        return True
        return False

    def _get_year_state(self, year: str) -> dict[str, Any]:
        years = self.state.setdefault("years", {})
        if year not in years:
            years[year] = {
                "current_page": 1,
                "total_pages": 1,
                "completed_albums": [],
                "failed_albums": {},
            }
        return years[year]

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    def _log(self, message: str, level: str = "info") -> None:
        entry = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        with self._lock:
            self._logs.append(entry)
        if level == "error":
            self._error_logger.error(message)

    def get_logs(self, limit: int = 100) -> list[dict[str, str]]:
        with self._lock:
            items = list(self._logs)
        return items[-limit:]

    # ------------------------------------------------------------------
    # Controls
    # ------------------------------------------------------------------
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def update_settings(
        self,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        request_delay: Optional[float] = None,
        download_poster: Optional[bool] = None,
        download_dir: Optional[str] = None,
    ) -> None:
        with self._lock:
            if start_year is not None:
                self.start_year = max(1950, min(2100, int(start_year)))
            if end_year is not None:
                self.end_year = max(self.start_year, min(2100, int(end_year)))
            if request_delay is not None:
                self.request_delay = max(0.0, float(request_delay))
            if download_poster is not None:
                self.download_poster = bool(download_poster)
            if download_dir is not None and str(download_dir).strip():
                new_dir = Path(str(download_dir).strip())
                new_dir.mkdir(parents=True, exist_ok=True)
                self.download_dir = new_dir
                self._log(f"Download folder set to: {self.download_dir.resolve()}")
        self._save_state()

    def start(self) -> tuple[bool, str]:
        with self._lock:
            if self.is_running():
                if not self._pause_event.is_set():
                    self._pause_event.set()
                    self.status = "Running"
                    self._log("Resumed downloader.")
                    return True, "Resumed"
                return False, "Downloader is already running."

            self._stop_event.clear()
            self._pause_event.set()
            self.last_error = ""
            self.status = "Running"
            self._thread = threading.Thread(target=self._run, name="downloader-thread", daemon=True)
            self._thread.start()
            self._log(f"Started downloader ({self.start_year}–{self.end_year}).")
            return True, "Started"

    def pause(self) -> tuple[bool, str]:
        with self._lock:
            if not self.is_running():
                return False, "Downloader is not running."
            self._pause_event.clear()
            self.status = "Paused"
            self.download_speed_bps = 0.0
            self._save_state()
            self._log("Paused downloader. Progress saved.")
            return True, "Paused"

    def resume(self) -> tuple[bool, str]:
        with self._lock:
            if not self.is_running():
                return self.start()
            self._pause_event.set()
            self.status = "Running"
            self._log("Resumed downloader.")
            return True, "Resumed"

    def stop(self) -> tuple[bool, str]:
        with self._lock:
            if not self.is_running():
                self.status = "Stopped"
                return True, "Already stopped."
            self._stop_event.set()
            self._pause_event.set()  # unblock if paused
            self.status = "Stopped"
            self.download_speed_bps = 0.0
            self._save_state()
            self._log("Stop requested. Finishing current step and saving state.")
            return True, "Stopping"

    def retry_failed(self, year: Optional[str] = None, album_url: Optional[str] = None) -> int:
        cleared = 0
        with self._lock:
            target_years = [year] if year else list(self.state.get("years", {}).keys())
            for y in target_years:
                ys = self.state.get("years", {}).get(y)
                if not ys:
                    continue
                failed = ys.get("failed_albums", {})
                if album_url:
                    if album_url in failed:
                        del failed[album_url]
                        cleared += 1
                else:
                    cleared += len(failed)
                    ys["failed_albums"] = {}
                if cleared and y in self.state.get("completed_years", []):
                    self.state["completed_years"].remove(y)
        if cleared:
            self._save_state()
            self._log(f"Cleared {cleared} failed album(s) for retry.")
        return cleared

    def _wait_if_paused_or_stopped(self) -> bool:
        """Returns True if stop was requested."""
        while not self._pause_event.is_set():
            if self._stop_event.is_set():
                return True
            time.sleep(0.25)
        return self._stop_event.is_set()

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep in short slices so pause/stop respond immediately. Returns True if stopped."""
        end = time.time() + seconds
        while time.time() < end:
            if self._wait_if_paused_or_stopped():
                return True
            time.sleep(min(0.25, max(0.0, end - time.time())))
        return False

    # ------------------------------------------------------------------
    # HTTP helpers with retry & Range resume
    # ------------------------------------------------------------------
    def _fetch_html(self, url: str) -> Optional[BeautifulSoup]:
        for attempt in range(MAX_RETRIES):
            if self._wait_if_paused_or_stopped():
                return None
            try:
                resp = self._session.get(url, timeout=25)
                resp.raise_for_status()
                return BeautifulSoup(resp.text, "html.parser")
            except (requests.RequestException, OSError) as exc:
                wait = RETRY_BACKOFFS[min(attempt, len(RETRY_BACKOFFS) - 1)]
                self.status = "Waiting for Internet"
                self._log(
                    f"Network error fetching {url} (attempt {attempt + 1}/{MAX_RETRIES}): {exc}. Retrying in {wait}s...",
                    level="warning",
                )
                if self._sleep_interruptible(wait):
                    return None
                if self._pause_event.is_set():
                    self.status = "Running"
        self._log(f"Failed to fetch {url} after {MAX_RETRIES} attempts.", level="error")
        return None

    def _download_file(self, url: str, dest_path: Path, label: str = "", referer: str = "") -> bool:
        """Stream a file to dest_path.part with HTTP Range resume support."""
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        part_path = dest_path.with_suffix(dest_path.suffix + ".part")

        self.current_file = label or dest_path.name
        self.file_downloaded_bytes = 0
        self.file_total_bytes = 0
        self.download_speed_bps = 0.0

        # If final file already exists and is non-empty, skip
        if dest_path.exists() and dest_path.stat().st_size > 0:
            self._log(f"File already exists, skipping: {dest_path.name}")
            return True

        for attempt in range(MAX_RETRIES):
            if self._wait_if_paused_or_stopped():
                return False

            existing_size = part_path.stat().st_size if part_path.exists() else 0
            req_headers = {}
            if referer:
                req_headers["Referer"] = referer
            if existing_size > 0:
                req_headers["Range"] = f"bytes={existing_size}-"

            try:
                with self._session.get(
                    url,
                    headers=req_headers,
                    stream=True,
                    timeout=(20, 45),
                    allow_redirects=True,
                ) as resp:
                    # If server does not support Range, restart cleanly
                    if resp.status_code == 200 and existing_size > 0:
                        existing_size = 0
                        mode = "wb"
                    elif resp.status_code == 206:
                        mode = "ab"
                    elif resp.status_code == 416:
                        # Range not satisfiable -> assume file is already complete
                        if existing_size > 0:
                            os.replace(part_path, dest_path)
                            return True
                        mode = "wb"
                    else:
                        if resp.status_code == 404:
                            self._log(f"404 Not Found, skipping retries for {dest_path.name}", level="error")
                            return False
                        resp.raise_for_status()
                        mode = "wb"

                    content_len = int(resp.headers.get("Content-Length", 0))
                    total_size = content_len + existing_size if content_len > 0 else 0
                    self.file_total_bytes = total_size
                    self.file_downloaded_bytes = existing_size

                    downloaded = existing_size
                    speed_window_start = time.time()
                    speed_window_bytes = 0

                    with part_path.open(mode) as fh:
                        for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                            if self._wait_if_paused_or_stopped():
                                self._save_state()
                                return False
                            if not chunk:
                                continue
                            fh.write(chunk)
                            chunk_len = len(chunk)
                            downloaded += chunk_len
                            speed_window_bytes += chunk_len
                            self.file_downloaded_bytes = downloaded

                            elapsed = time.time() - speed_window_start
                            if elapsed >= 0.5:
                                self.download_speed_bps = speed_window_bytes / elapsed
                                speed_window_start = time.time()
                                speed_window_bytes = 0

                    os.replace(part_path, dest_path)
                    self.download_speed_bps = 0.0
                    return True

            except (requests.RequestException, OSError) as exc:
                wait = RETRY_BACKOFFS[min(attempt, len(RETRY_BACKOFFS) - 1)]
                self.download_speed_bps = 0.0
                self.status = "Waiting for Internet"
                self._log(
                    f"Download error for {dest_path.name} (attempt {attempt + 1}/{MAX_RETRIES}): {exc}. Retrying in {wait}s...",
                    level="warning",
                )
                if self._sleep_interruptible(wait):
                    return False
                if self._pause_event.is_set():
                    self.status = "Running"

        self._log(f"Failed downloading {dest_path.name} from {url}", level="error")
        return False

    # ------------------------------------------------------------------
    # Parsing helpers for masstamilan.dev
    # ------------------------------------------------------------------
    def _parse_year_links(self, soup: BeautifulSoup) -> dict[str, str]:
        years: dict[str, str] = {}
        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True)
            if re.fullmatch(r"\d{4}", text):
                yr = int(text)
                if self.start_year <= yr <= self.end_year:
                    years[text] = urljoin(BASE_URL, a["href"])
        return dict(sorted(years.items(), key=lambda kv: int(kv[0]), reverse=True))

    def _parse_year_page(self, soup: BeautifulSoup, current_url: str) -> tuple[list[dict[str, str]], Optional[str], int]:
        """Extract albums on a year listing page, next page URL, and detected total pages."""
        albums: list[dict[str, str]] = []
        seen: set[str] = set()

        for a in soup.select("div.a-i a[href], h2 a[href], a[href*='-songs']"):
            href = a.get("href", "")
            if not href:
                continue
            full_url = urljoin(BASE_URL, href)
            parsed = urlparse(full_url)
            if parsed.netloc and "masstamilan" not in parsed.netloc:
                continue
            if any(skip in parsed.path for skip in ("/movie-index", "/year/", "/music/", "/starring/", "/director/", "/lyricist/", "/page/")):
                continue
            if full_url in seen:
                continue
            title = a.get_text(" ", strip=True)
            title = re.split(r"\s*Starring:\s*", title, maxsplit=1, flags=re.IGNORECASE)[0].strip()
            if not title or len(title) < 2:
                continue
            if "songs" in parsed.path or a.find_parent("div", class_="a-i"):
                seen.add(full_url)
                albums.append({"title": title, "url": full_url})

        # Pagination detection
        total_pages = 1
        next_page_url: Optional[str] = None
        for a in soup.select("a[href]"):
            text = a.get_text(strip=True)
            href = a.get("href", "")
            if not href:
                continue
            if text.isdigit():
                total_pages = max(total_pages, int(text))
            if text in (">", "Next", "»") or "next" in (a.get("rel") or []):
                next_page_url = urljoin(current_url, href)

        # Fallback: detect ?page=N pattern
        if not next_page_url:
            page_nums = []
            for a in soup.select("a[href*='page=']"):
                m = re.search(r"[?&]page=(\d+)", a.get("href", ""))
                if m:
                    page_nums.append(int(m.group(1)))
            if page_nums:
                total_pages = max(total_pages, max(page_nums))

        return albums, next_page_url, total_pages

    def _build_page_url(self, base_year_url: str, page: int) -> str:
        if page <= 1:
            return base_year_url
        sep = "&" if "?" in base_year_url else "?"
        return f"{base_year_url}{sep}page={page}"

    def _parse_album_page(self, soup: BeautifulSoup, album_url: str, fallback_title: str, year: str) -> dict[str, Any]:
        h1 = soup.find("h1")
        raw_title = h1.get_text(" ", strip=True) if h1 else fallback_title
        title = re.sub(r"\s*Tamil\s+Mp3\s+Songs\s+Download.*$", "", raw_title, flags=re.IGNORECASE).strip()
        if not title:
            title = fallback_title

        metadata: dict[str, Any] = {
            "title": title,
            "year": year,
            "url": album_url,
            "starring": "",
            "music": "",
            "director": "",
            "lyricists": "",
            "language": "",
            "poster_url": "",
            "zip_320_url": "",
            "zip_128_url": "",
            "tracks": [],
            "downloaded_type": "",
            "page": self.current_page,
            "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        }

        # Poster image
        for img in soup.select("img[src]"):
            alt = (img.get("alt") or "").lower()
            src = img.get("src", "")
            if "poster" in alt or "cover" in alt or "upload" in src:
                metadata["poster_url"] = urljoin(BASE_URL, src)
                break

        # Key-value movie info lines
        page_text = soup.get_text("\n", strip=True)
        field_map = {
            "starring": r"Starring:\s*(.+)",
            "music": r"Music:\s*(.+)",
            "director": r"Director:\s*(.+)",
            "lyricists": r"Lyricists?:\s*(.+)",
            "language": r"Language:\s*(.+)",
        }
        for key, pattern in field_map.items():
            m = re.search(pattern, page_text, flags=re.IGNORECASE)
            if m:
                metadata[key] = m.group(1).strip()

        # ZIP download links (320kbps and 128kbps)
        for a in soup.find_all("a", href=True):
            txt = a.get_text(" ", strip=True).lower()
            href = urljoin(BASE_URL, a["href"])
            if "zip" in txt or "rar" in txt:
                if "320" in txt and not metadata["zip_320_url"]:
                    metadata["zip_320_url"] = href
                elif "128" in txt and not metadata["zip_128_url"]:
                    metadata["zip_128_url"] = href

        # Track list fallback links
        tracks: list[dict[str, str]] = []
        for row in soup.select("tr"):
            row_text = row.get_text(" ", strip=True)
            links = row.find_all("a", href=True)
            if not links:
                continue
            dl_320 = ""
            dl_128 = ""
            track_name = ""
            for a in links:
                lt = a.get_text(" ", strip=True)
                l_low = lt.lower()
                href = urljoin(BASE_URL, a["href"])
                if "320" in l_low:
                    dl_320 = href
                elif "128" in l_low:
                    dl_128 = href
                elif not track_name and len(lt) > 1 and "play" not in l_low:
                    track_name = lt

            if dl_320 or dl_128:
                artists_m = re.search(r"Artists?:\s*([^|]+?)(?:Length:|$)", row_text, flags=re.IGNORECASE)
                length_m = re.search(r"Length:\s*([0-9:]+)", row_text, flags=re.IGNORECASE)
                tracks.append(
                    {
                        "name": track_name or f"Track {len(tracks) + 1}",
                        "artists": artists_m.group(1).strip() if artists_m else "",
                        "length": length_m.group(1).strip() if length_m else "",
                        "url_320": dl_320,
                        "url_128": dl_128,
                    }
                )
        metadata["tracks"] = tracks
        return metadata

    # ------------------------------------------------------------------
    # Main worker loop
    # ------------------------------------------------------------------
    def _run(self) -> None:
        try:
            self._log(f"Fetching movie index: {INDEX_URL}")
            index_soup = self._fetch_html(INDEX_URL)
            if index_soup is None:
                self.status = "Stopped" if self._stop_event.is_set() else "Error"
                return

            year_links = self._parse_year_links(index_soup)
            if not year_links:
                self._log("No year links found on movie-index.", level="error")
                self.status = "Error"
                return

            self._log(f"Found {len(year_links)} years in range {self.start_year}–{self.end_year}.")

            for year, year_url in year_links.items():
                if self._wait_if_paused_or_stopped():
                    self.status = "Stopped"
                    return
                if year in self.state.get("completed_years", []):
                    continue

                self.current_year = year
                ys = self._get_year_state(year)
                page = int(ys.get("current_page", 1))
                total_pages = int(ys.get("total_pages", 1))

                self._log(f"=== Year {year} (starting from page {page}) ===")

                while True:
                    if self._wait_if_paused_or_stopped():
                        self.status = "Stopped"
                        return

                    page_url = self._build_page_url(year_url, page)
                    self.current_page = page
                    self.total_pages = max(total_pages, page)
                    self._log(f"Fetching {year} — Page {page}")

                    page_soup = self._fetch_html(page_url)
                    if page_soup is None:
                        self.status = "Stopped" if self._stop_event.is_set() else "Error"
                        return

                    albums, next_page_url, detected_total = self._parse_year_page(page_soup, page_url)
                    total_pages = max(total_pages, detected_total, page)
                    self.total_pages = total_pages
                    ys["total_pages"] = total_pages
                    ys["current_page"] = page
                    self._save_state()

                    if not albums:
                        self._log(f"No albums found on {year} page {page}. Moving on.")
                        break

                    for album in albums:
                        if self._wait_if_paused_or_stopped():
                            self.status = "Stopped"
                            return

                        album_url = album["url"]
                        if album_url in ys["completed_albums"] or self._is_album_downloaded_globally(album_url, album["title"]):
                            if album_url not in ys["completed_albums"]:
                                ys["completed_albums"].append(album_url)
                                self._save_state()
                            self._log(f"[{year}] Skipping duplicate album already downloaded: {album['title']}")
                            continue

                        if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)|original background score", album["title"], flags=re.IGNORECASE):
                            self._log(f"[{year}] Skipping BGM album: {album['title']}")
                            ys["completed_albums"].append(album_url)
                            self._save_state()
                            continue
                        self.current_album = album["title"]
                        ok = self._process_album(year, album["title"], album_url)
                        if self._stop_event.is_set():
                            self.status = "Stopped"
                            return

                        if ok:
                            ys["completed_albums"].append(album_url)
                            ys.get("failed_albums", {}).pop(album_url, None)
                            self._save_state()
                        else:
                            ys.setdefault("failed_albums", {})[album_url] = {
                                "title": album["title"],
                                "page": page,
                                "time": datetime.now().isoformat(timespec="seconds"),
                            }
                            self._save_state()

                        if self._sleep_interruptible(self.request_delay):
                            self.status = "Stopped"
                            return

                    # Advance page
                    if page < total_pages or next_page_url:
                        page += 1
                        ys["current_page"] = page
                        self._save_state()
                    else:
                        break

                if year not in self.state["completed_years"]:
                    self.state["completed_years"].append(year)
                self._save_state()
                self._log(f"Completed year {year}!")

            self.status = "Completed"
            self.current_file = ""
            self.current_album = ""
            self._log("All requested years completed!")

        except Exception as exc:
            self.last_error = str(exc)
            self.status = "Error"
            self._log(f"Unexpected error: {exc}", level="error")
            self._save_state()

    def _process_album(self, year: str, fallback_title: str, album_url: str) -> bool:
        self._log(f"[{year}] Processing album: {fallback_title}")
        soup = self._fetch_html(album_url)
        if soup is None:
            return False

        meta = self._parse_album_page(soup, album_url, fallback_title, year)
        safe_album = sanitize_filename(meta["title"])
        album_dir = self.download_dir / str(year) / safe_album
        album_dir.mkdir(parents=True, exist_ok=True)

        # Download poster if enabled
        if self.download_poster and meta.get("poster_url"):
            poster_path = album_dir / "poster.jpg"
            if not poster_path.exists():
                self._download_file(meta["poster_url"], poster_path, label=f"{safe_album} / poster.jpg", referer=album_url)

        # Download priority: 320kbps ZIP -> 128kbps ZIP -> individual songs
        success = False
        if meta.get("zip_320_url"):
            fname = f"{safe_album}-320kbps.zip"
            zip_path = album_dir / fname
            self._log(f"[{year}] Downloading 320kbps ZIP: {meta['title']}")
            if self._download_file(meta["zip_320_url"], zip_path, label=fname, referer=album_url):
                meta["downloaded_type"] = "320kbps ZIP"
                success = True
                if self.auto_unzip:
                    self.extract_zip(zip_path, album_dir)

        elif meta.get("zip_128_url"):
            fname = f"{safe_album}-128kbps.zip"
            zip_path = album_dir / fname
            self._log(f"[{year}] 320kbps ZIP unavailable — downloading 128kbps ZIP: {meta['title']}")
            if self._download_file(meta["zip_128_url"], zip_path, label=fname, referer=album_url):
                meta["downloaded_type"] = "128kbps ZIP"
                success = True
                if self.auto_unzip:
                    self.extract_zip(zip_path, album_dir)

        elif meta.get("tracks"):
            self._log(f"[{year}] No ZIP found — downloading {len(meta['tracks'])} individual track(s): {meta['title']}")
            all_ok = True
            for idx, track in enumerate(meta["tracks"], start=1):
                if self._wait_if_paused_or_stopped():
                    return False
                dl_url = track.get("url_320") or track.get("url_128")
                if not dl_url:
                    continue
                kbps = "320kbps" if track.get("url_320") else "128kbps"
                safe_track = sanitize_filename(f"{idx:02d} - {track['name']} ({kbps}).mp3")
                ok = self._download_file(dl_url, album_dir / safe_track, label=safe_track, referer=album_url)
                if not ok and track.get("url_320") and track.get("url_128"):
                    self._log(f"[{year}] 320kbps failed for {track['name']} — trying 128kbps fallback")
                    safe_track = sanitize_filename(f"{idx:02d} - {track['name']} (128kbps).mp3")
                    ok = self._download_file(track["url_128"], album_dir / safe_track, label=safe_track, referer=album_url)
                if not ok:
                    all_ok = False
                if self._sleep_interruptible(max(0.3, self.request_delay / 2)):
                    return False
            meta["downloaded_type"] = "MP3 Tracks"
            success = all_ok
        else:
            self._log(f"[{year}] No download links found for {meta['title']}", level="error")
            meta["downloaded_type"] = "None"
            success = False

        # Save metadata.json
        meta_path = album_dir / "metadata.json"
        with meta_path.open("w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

        return success

    # ------------------------------------------------------------------
    # Status & Library API helpers
    # ------------------------------------------------------------------
    def get_disk_usage_bytes(self) -> int:
        total = 0
        if not self.download_dir.exists():
            return 0
        for root, _, files in os.walk(self.download_dir):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return total

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            completed_years = len(self.state.get("completed_years", []))
            completed_albums = sum(
                len(y.get("completed_albums", [])) for y in self.state.get("years", {}).values()
            )
            failed_albums = sum(
                len(y.get("failed_albums", {})) for y in self.state.get("years", {}).values()
            )
            pct = 0.0
            if self.file_total_bytes > 0:
                pct = min(100.0, (self.file_downloaded_bytes / self.file_total_bytes) * 100.0)

            return {
                "status": self.status,
                "running": self.is_running(),
                "current_year": self.current_year,
                "current_page": self.current_page,
                "total_pages": self.total_pages,
                "current_album": self.current_album,
                "current_file": self.current_file,
                "file_downloaded_bytes": self.file_downloaded_bytes,
                "file_total_bytes": self.file_total_bytes,
                "file_progress_pct": round(pct, 1),
                "download_speed_bps": round(self.download_speed_bps, 1),
                "last_error": self.last_error,
                "stats": {
                    "completed_years": completed_years,
                    "completed_albums": completed_albums,
                    "failed_albums": failed_albums,
                    "disk_usage_bytes": self.get_disk_usage_bytes(),
                },
                "settings": {
                    "start_year": self.start_year,
                    "end_year": self.end_year,
                    "request_delay": self.request_delay,
                    "download_poster": self.download_poster,
                    "download_dir": str(self.download_dir),
                },
            }

    def get_years_summary(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        completed_set = set(self.state.get("completed_years", []))
        years_data = self.state.get("years", {})
        for yr in range(self.start_year, self.end_year + 1):
            y = str(yr)
            ys = years_data.get(y, {})
            if y in completed_set:
                st = "Completed"
            elif ys:
                st = "In Progress"
            else:
                st = "Pending"
            rows.append(
                {
                    "year": y,
                    "status": st,
                    "current_page": ys.get("current_page", 0),
                    "total_pages": ys.get("total_pages", 0),
                    "completed_albums": len(ys.get("completed_albums", [])),
                    "failed_albums": len(ys.get("failed_albums", {})),
                }
            )
        return rows

    def get_failed_albums(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for year, ys in self.state.get("years", {}).items():
            for url, info in ys.get("failed_albums", {}).items():
                items.append(
                    {
                        "year": year,
                        "url": url,
                        "title": info.get("title", url),
                        "page": info.get("page", 1),
                        "time": info.get("time", ""),
                    }
                )
        return items

    def _get_fav_album_dir(self) -> Path:
        """Return <drive_root>/fav_album on the same drive as download_dir."""
        resolved = self.download_dir.resolve()
        anchor = Path(resolved.anchor) if resolved.anchor else resolved.parent
        return anchor / "fav_album"

    def _get_library_roots(self) -> list[tuple[Path, str]]:
        """Return list of (directory, url_prefix) pairs for normal and favorite albums."""
        roots = [(self.download_dir, "/downloads")]
        fav_dir = self._get_fav_album_dir()
        if fav_dir.resolve() != self.download_dir.resolve():
            roots.append((fav_dir, "/fav_downloads"))
        return roots

    def list_downloaded_albums(
        self,
        year: str = "",
        page: str = "",
        query: str = "",
        starring: str = "",
        music: str = "",
        director: str = "",
        lyricists: str = "",
        language: str = "",
        favorites_only: bool = False,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        fav_albums = set(self._player_data.get("favorite_albums", []))
        q = query.strip().lower()
        f_starring = [x.strip().lower() for x in starring.split(",") if x.strip()]
        f_music = [x.strip().lower() for x in music.split(",") if x.strip()]
        f_director = [x.strip().lower() for x in director.split(",") if x.strip()]
        f_lyricists = [x.strip().lower() for x in lyricists.split(",") if x.strip()]
        f_language = [x.strip().lower() for x in language.split(",") if x.strip()]

        for root_dir, url_prefix in self._get_library_roots():
            if not root_dir.exists():
                continue
            year_dirs = [root_dir / year] if year else sorted(
                [p for p in root_dir.iterdir() if p.is_dir()],
                key=lambda p: p.name,
            )

            for ydir in year_dirs:
                if not ydir.exists() or not ydir.is_dir():
                    continue
                for adir in sorted([p for p in ydir.iterdir() if p.is_dir()], key=lambda p: p.name.lower()):
                    album_id = f"{ydir.name}/{adir.name}"
                    if album_id in seen_ids:
                        continue
                    seen_ids.add(album_id)

                    meta_path = adir / "metadata.json"
                    meta: dict[str, Any] = {}
                    if meta_path.exists():
                        try:
                            with meta_path.open("r", encoding="utf-8") as f:
                                meta = json.load(f)
                        except Exception:
                            meta = {}

                    title = meta.get("title", adir.name)
                    if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)|original background score", f"{adir.name} {title}", flags=re.IGNORECASE):
                        continue
                    album_page = str(meta.get("page", ""))
                    if page and album_page != str(page):
                        continue

                    if f_starring:
                        vals = [x.strip().lower() for x in str(meta.get("starring", "")).split(",")]
                        if not any(v in vals for v in f_starring):
                            continue
                    if f_music:
                        vals = [x.strip().lower() for x in str(meta.get("music", "")).split(",")]
                        if not any(v in vals for v in f_music):
                            continue
                    if f_director:
                        vals = [x.strip().lower() for x in str(meta.get("director", "")).split(",")]
                        if not any(v in vals for v in f_director):
                            continue
                    if f_lyricists:
                        vals = [x.strip().lower() for x in str(meta.get("lyricists", "")).split(",")]
                        if not any(v in vals for v in f_lyricists):
                            continue
                    if f_language:
                        vals = [x.strip().lower() for x in str(meta.get("language", "")).split(",")]
                        if not any(v in vals for v in f_language):
                            continue

                    if q:
                        haystack = " ".join(
                            [
                                title,
                                meta.get("music", ""),
                                meta.get("starring", ""),
                                meta.get("director", ""),
                                meta.get("lyricists", ""),
                            ]
                        ).lower()
                        if q not in haystack:
                            continue

                    is_liked = (url_prefix == "/fav_downloads") or (album_id in fav_albums)
                    if favorites_only and not is_liked:
                        continue
                    if not favorites_only and is_liked:
                        continue

                    poster_exists = (adir / "poster.jpg").exists()
                    files = [f.name for f in adir.iterdir() if f.is_file() and f.name not in ("metadata.json", "poster.jpg")]
                    results.append(
                        {
                            "id": album_id,
                            "year": ydir.name,
                            "folder": adir.name,
                            "title": title,
                            "music": meta.get("music", ""),
                            "starring": meta.get("starring", ""),
                            "director": meta.get("director", ""),
                            "lyricists": meta.get("lyricists", ""),
                            "language": meta.get("language", ""),
                            "page": meta.get("page", ""),
                            "downloaded_type": meta.get("downloaded_type", ""),
                            "poster": f"{url_prefix}/{ydir.name}/{adir.name}/poster.jpg" if poster_exists else "",
                            "url_prefix": url_prefix,
                            "file_count": len(files),
                            "liked": is_liked,
                        }
                    )
        results.sort(key=lambda a: (a["year"], a["title"].lower()))
        return results

    def get_album_facets(self) -> dict[str, list[str]]:
        """Collect sorted unique metadata values for Library multi-select dropdowns."""
        facets: dict[str, set[str]] = {
            "starring": set(),
            "music": set(),
            "director": set(),
            "lyricists": set(),
            "language": set(),
        }
        if not self.download_dir.exists():
            return {k: [] for k in facets}

        for root_dir, _ in self._get_library_roots():
            if not root_dir.exists():
                continue
            for ydir in root_dir.iterdir():
                if not ydir.is_dir():
                    continue
                for adir in ydir.iterdir():
                    if not adir.is_dir():
                        continue
                    meta_path = adir / "metadata.json"
                    if not meta_path.exists():
                        continue
                    try:
                        with meta_path.open("r", encoding="utf-8") as f:
                            meta = json.load(f)
                    except Exception:
                        continue
                    title = meta.get("title", adir.name)
                    if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)|original background score", f"{adir.name} {title}", flags=re.IGNORECASE):
                        continue
                    for key in facets:
                        raw = meta.get(key, "")
                        if not raw:
                            continue
                        for part in str(raw).split(","):
                            val = part.strip()
                            if val:
                                facets[key].add(val)

        return {k: sorted(v, key=lambda s: s.lower()) for k, v in facets.items()}

    def get_album_detail(self, year: str, folder: str) -> Optional[dict[str, Any]]:
        adir: Optional[Path] = None
        url_prefix = "/downloads"
        for root_dir, prefix in self._get_library_roots():
            candidate = (root_dir / year / folder).resolve()
            if str(candidate).startswith(str(root_dir.resolve())) and candidate.exists():
                adir = candidate
                url_prefix = prefix
                break
        if adir is None:
            return None

        meta: dict[str, Any] = {}
        meta_path = adir / "metadata.json"
        if meta_path.exists():
            with meta_path.open("r", encoding="utf-8") as f:
                meta = json.load(f)

        files = []
        for f in sorted(adir.iterdir(), key=lambda p: p.name.lower()):
            if f.is_file() and f.name != "metadata.json":
                files.append(
                    {
                        "name": f.name,
                        "size_bytes": f.stat().st_size,
                        "size_human": format_bytes(f.stat().st_size),
                    }
                )

        album_id = f"{year}/{folder}"
        fav_albums = set(self._player_data.get("favorite_albums", []))
        return {
            "id": album_id,
            "year": year,
            "folder": folder,
            "path": str(adir),
            "url_prefix": url_prefix,
            "poster": f"{url_prefix}/{year}/{folder}/poster.jpg" if (adir / "poster.jpg").exists() else "",
            "metadata": meta,
            "files": files,
            "liked": (url_prefix == "/fav_downloads") or (album_id in fav_albums),
        }

    # ------------------------------------------------------------------
    # Auto-unzip (keeps original .zip) & Spotify-style Player helpers
    # ------------------------------------------------------------------
    def extract_zip(self, zip_path: Path, dest_dir: Path) -> int:
        """Extract .mp3 files from zip_path into dest_dir, keeping the original zip."""
        extracted = 0
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    filename = Path(member.filename).name
                    if not filename:
                        continue
                    if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)", filename, flags=re.IGNORECASE):
                        out_bgm = dest_dir / sanitize_filename(filename)
                        if out_bgm.exists():
                            try:
                                out_bgm.unlink()
                            except OSError:
                                pass
                        continue
                    out_path = dest_dir / sanitize_filename(filename)
                    if out_path.exists() and out_path.stat().st_size > 0:
                        continue
                    with zf.open(member) as src, out_path.open("wb") as dst:
                        dst.write(src.read())
                    extracted += 1
            if extracted:
                self._log(f"Unzipped {extracted} file(s) from {zip_path.name}.")
            # Delete ZIP after successful extraction
            try:
                zip_path.unlink()
                self._log(f"Deleted ZIP after extraction: {zip_path.name}")
            except OSError as exc:
                self._log(f"Could not delete ZIP {zip_path.name}: {exc}", level="warning")
        except (zipfile.BadZipFile, OSError) as exc:
            self._log(f"Could not unzip {zip_path.name}: {exc}", level="error")
        return extracted

    def unzip_all_existing(self) -> dict[str, int]:
        """Scan download_dir for existing .zip files and extract any unextracted files."""
        zips_scanned = 0
        files_extracted = 0
        if not self.download_dir.exists():
            return {"zips_scanned": 0, "files_extracted": 0}
        for zip_path in self.download_dir.rglob("*.zip"):
            zips_scanned += 1
            files_extracted += self.extract_zip(zip_path, zip_path.parent)
        # Also remove any previously extracted BGM mp3 files
        removed_bgm = 0
        for mp3_path in self.download_dir.rglob("*.mp3"):
            if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)", mp3_path.name, flags=re.IGNORECASE):
                try:
                    mp3_path.unlink()
                    removed_bgm += 1
                except OSError:
                    pass
        self._log(
            f"Unzip all complete: scanned {zips_scanned} ZIP(s), extracted {files_extracted} new file(s), removed {removed_bgm} BGM file(s)."
        )
        return {"zips_scanned": zips_scanned, "files_extracted": files_extracted, "removed_bgm": removed_bgm}

    def _load_player_data(self) -> dict[str, Any]:
        if not self._favorites_file.exists():
            return {"favorites": [], "favorite_albums": [], "recent": []}
        try:
            with self._favorites_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("favorites", [])
            data.setdefault("favorite_albums", [])
            data.setdefault("recent", [])
            return data
        except Exception:
            return {"favorites": [], "favorite_albums": [], "recent": []}

    def _save_player_data(self) -> None:
        with self._lock:
            tmp = self._favorites_file.with_suffix(".json.tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(self._player_data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self._favorites_file)

    def toggle_favorite(self, track_id: str) -> bool:
        with self._lock:
            favs = self._player_data.setdefault("favorites", [])
            if track_id in favs:
                favs.remove(track_id)
                liked = False
            else:
                favs.append(track_id)
                liked = True
        self._save_player_data()
        return liked

    def toggle_favorite_album(self, album_id: str) -> tuple[bool, bool, str]:
        """Toggle favorite album and move folder between download_dir and <drive>/fav_album.

        Returns (ok, liked, message).
        """
        parts = album_id.split("/", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return False, False, "Invalid album id."
        year, folder = parts[0], parts[1]

        fav_dir = self._get_fav_album_dir()
        normal_path = (self.download_dir / year / folder).resolve()
        fav_path = (fav_dir / year / folder).resolve()

        # Guard against path traversal
        if not str(normal_path).startswith(str(self.download_dir.resolve())):
            return False, False, "Invalid album path."
        if not str(fav_path).startswith(str(fav_dir.resolve())):
            return False, False, "Invalid favorite album path."

        with self._lock:
            favs = self._player_data.setdefault("favorite_albums", [])
            currently_liked = (album_id in favs) or (fav_path.exists() and not normal_path.exists())
            target_liked = not currently_liked

            try:
                if target_liked:
                    if normal_path.exists():
                        fav_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(normal_path), str(fav_path))
                        self._log(f"Moved favorite album to {fav_path}")
                    if album_id not in favs:
                        favs.append(album_id)
                else:
                    if fav_path.exists():
                        normal_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(fav_path), str(normal_path))
                        self._log(f"Reverted album back to {normal_path}")
                    if album_id in favs:
                        favs.remove(album_id)
            except Exception as exc:
                self._log(f"Failed to move album folder for {album_id}: {exc}", level="error")
                return False, currently_liked, f"Could not move album folder: {exc}"

        self._save_player_data()
        return True, target_liked, ""

    def record_play(self, track_id: str) -> None:
        with self._lock:
            recent = self._player_data.setdefault("recent", [])
            if track_id in recent:
                recent.remove(track_id)
            recent.insert(0, track_id)
            self._player_data["recent"] = recent[:50]
        self._save_player_data()

    def list_tracks(self, query: str = "", year: str = "", music: str = "", mode: str = "all") -> dict[str, Any]:
        """List all playable MP3 tracks in download_dir with metadata for the Player tab."""
        tracks: list[dict[str, Any]] = []
        years_set: set[str] = set()
        music_set: set[str] = set()
        favs = set(self._player_data.get("favorites", []))
        recent_order = {tid: idx for idx, tid in enumerate(self._player_data.get("recent", []))}

        q = query.strip().lower()
        m_filter = music.strip().lower()

        seen_tids: set[str] = set()
        for root_dir, url_prefix in self._get_library_roots():
            if not root_dir.exists():
                continue
            for ydir in sorted([p for p in root_dir.iterdir() if p.is_dir()], key=lambda p: p.name, reverse=True):
                years_set.add(ydir.name)
                if year and ydir.name != year:
                    continue
                for adir in sorted([p for p in ydir.iterdir() if p.is_dir()], key=lambda p: p.name.lower()):
                    meta: dict[str, Any] = {}
                    meta_path = adir / "metadata.json"
                    if meta_path.exists():
                        try:
                            with meta_path.open("r", encoding="utf-8") as f:
                                meta = json.load(f)
                        except Exception:
                            meta = {}

                    album_title = meta.get("title", adir.name)
                    if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)|original background score", f"{adir.name} {album_title}", flags=re.IGNORECASE):
                        continue
                    music_dir = meta.get("music", "")
                    if music_dir:
                        music_set.add(music_dir)
                    if m_filter and m_filter not in music_dir.lower():
                        continue

                    poster = f"{url_prefix}/{ydir.name}/{adir.name}/poster.jpg" if (adir / "poster.jpg").exists() else ""
                    mp3s = sorted([f for f in adir.iterdir() if f.is_file() and f.suffix.lower() == ".mp3"], key=lambda p: p.name.lower())

                    for mp3 in mp3s:
                        if re.search(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)", mp3.name, flags=re.IGNORECASE):
                            continue
                        tid = f"{ydir.name}/{adir.name}/{mp3.name}"
                        if tid in seen_tids:
                            continue
                        seen_tids.add(tid)
                        if mode == "favorites" and tid not in favs:
                            continue
                        if mode == "recent" and tid not in recent_order:
                            continue

                        clean_title = mp3.stem
                        clean_title = re.sub(r"^\d+\s*[-_.]\s*", "", clean_title)
                        clean_title = re.sub(r"\s*-\s*MassTamilan.*$", "", clean_title, flags=re.IGNORECASE).strip()

                        if q:
                            hay = " ".join([
                                clean_title,
                                album_title,
                                music_dir,
                                meta.get("starring", ""),
                                meta.get("director", ""),
                                ydir.name,
                            ]).lower()
                            if q not in hay:
                                continue

                        tracks.append({
                            "id": tid,
                            "title": clean_title or mp3.stem,
                            "filename": mp3.name,
                            "album": album_title,
                            "folder": adir.name,
                            "year": ydir.name,
                            "music": music_dir,
                            "starring": meta.get("starring", ""),
                            "director": meta.get("director", ""),
                            "poster": poster,
                            "url": f"{url_prefix}/{ydir.name}/{adir.name}/{mp3.name}",
                            "liked": tid in favs,
                            "size_human": format_bytes(mp3.stat().st_size),
                        })

        if mode == "recent":
            tracks.sort(key=lambda t: recent_order.get(t["id"], 9999))

        return {
            "tracks": tracks,
            "count": len(tracks),
            "years": sorted(years_set, reverse=True),
            "music_directors": sorted(music_set),
        }

    def fresh_reset(self) -> dict[str, Any]:
        """Stop downloader, delete all downloaded files in download_dir, and reset progress."""
        if self.is_running():
            self.stop()
            if self._thread:
                self._thread.join(timeout=5)

        with self._lock:
            target_dir = self.download_dir
            if target_dir.exists():
                for child in list(target_dir.iterdir()):
                    try:
                        if child.is_dir():
                            shutil.rmtree(child)
                        else:
                            child.unlink()
                    except OSError as exc:
                        self._log(f"Could not delete {child}: {exc}", level="error")
            else:
                target_dir.mkdir(parents=True, exist_ok=True)

            self.state["completed_years"] = []
            self.state["years"] = {}
            self.current_year = None
            self.current_page = 0
            self.total_pages = 0
            self.current_album = ""
            self.current_file = ""
            self.file_downloaded_bytes = 0
            self.file_total_bytes = 0
            self.download_speed_bps = 0.0
            self.last_error = ""
            self.status = "Idle"

            self._player_data = {"favorites": [], "favorite_albums": [], "recent": []}
            self._save_player_data()
            self._save_state()
            self._log(f"Fresh reset complete. Cleared {target_dir} and reset progress.")
            return {"ok": True, "download_dir": str(target_dir)}
