# Masstamilan Song Downloader (with Web UI)

A resumable Python album downloader with a lightweight Flask Web UI designed for hotspot/unstable internet connections.

## Features
- Scrapes years **1990–2027** from `https://www.masstamilan.dev/movie-index`.
- Download priority per album:
  1. **320kbps ZIP**
  2. **128kbps ZIP** (if 320kbps ZIP is unavailable)
  3. **Individual MP3 tracks** (320kbps preferred, else 128kbps)
- Saves `metadata.json` (starring, music, director, lyricists, language, track list, page, URL) and `poster.jpg` for each album.
- **Hotspot-safe resume**:
  - Atomic `state.json` tracks completed years, current page, completed albums, and failed albums.
  - Streams downloads to `.part` files and supports HTTP `Range` resume on reconnect.
  - Auto-retries transient network errors with backoff.
- **Web UI** (`http://127.0.0.1:5000`):
  - **Start / Pause / Resume / Stop** controls.
  - Live progress bar, download speed, disk usage, and activity log.
  - **Library Browser** to filter/search downloaded albums by year, page, album, music director, starring, or director.
  - **Year Progress** table and **Failed Queue** with Retry buttons.

## Setup & Run
```bash
pip install -r requirements.txt
python app.py
```
Then open `http://127.0.0.1:5000` in your browser.
