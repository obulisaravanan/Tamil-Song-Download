# Tamil Song Download

A resumable Tamil movie song album downloader with a built-in Web UI, Music Player, Library filter, and Favorite Albums manager.

---

## 1. Setup & Installation

### Requirements
- **Python 3.10+** (Windows, macOS, or Linux)
- **Git** (optional, to clone the repository)

### Steps
```bash
git clone https://github.com/obulisaravanan/Tamil-Song-Download.git
cd Tamil-Song-Download
pip install -r requirements.txt
```

### Start the App
```bash
python app.py
```
Then open your browser and go to:
**http://127.0.0.1:5000**

---

## 2. Top Controls (Header Bar)

| Button | What it does |
| --- | --- |
| **Start** | Begins downloading albums for the configured year range. |
| **Pause** | Pauses the current download safely so you can resume later. |
| **Resume** | Continues from where you paused (uses `state.json`). |
| **Stop** | Stops the downloader cleanly. |
| **Fresh Download** | Deletes all files inside your download folder and resets progress (`state.json` and `player_data.json`). |

---

## 3. Web UI Tabs

### Dashboard
- Shows live stats: **Completed Years**, **Downloaded Albums**, **Failed / Skipped**, and **Disk Used**.
- Displays **Current Activity** (Year, Page, Album, Download Speed, and progress bar).
- **Settings**:
  - **Download Folder**: Path where albums are saved (e.g., `D:\Songs` or `downloads`).
  - **Start Year / End Year**: Year range to download (e.g., `1990`–`2027`).
  - **Request Delay (sec)**: Delay between requests to avoid overloading the server.
  - **Download movie poster**: Saves `poster.jpg` inside each album folder.
- **Live Activity Log**: Real-time download status and errors, with a **Copy Last 10 Lines** button.

### Music Player
- Plays all extracted `.mp3` songs across both your `downloads` folder and `fav_album` folder.
- **Playlists**:
  - **All Songs**: Every extracted track.
  - **Favorites ♥**: Tracks you liked using the heart button.
  - **Recently Played**: Last 50 played tracks.
- **Filters**: Search by song, album, music director, starring, or year, or filter by **Year** and **Music Director**.
- **Unzip All Existing**: Scans all album folders and extracts `.mp3` files from downloaded `.zip` archives (keeps the original `.zip`).
- **Bottom Player Bar**: Shuffle, Previous, Play/Pause, Next, Repeat (off / all / one), Seek bar, Volume/Mute, and Like button.

### Library
- Displays all **non-favorite** downloaded albums as poster cards.
- **Filters**:
  - **Year** dropdown
  - **Page #** input
  - **Search** box (album, music, starring, director)
  - Multi-select dropdowns: **Starring**, **Music**, **Director**, **Lyricists**, **Language**
  - **Filter** button (refreshes facets and results) and **Clear** button (resets all filters).
- **Album Details Modal**: Click any album card to view full metadata, local folder path, track list, **▶ Play Album**, or **♡ Favorite Album**.
- **Mark as Favorite (`♡`)**: Moves the album folder from `<download_dir>/<year>/<folder>` to **`<drive>/fav_album/<year>/<folder>`** on the same drive and moves the album into the **Fav Albums** tab.

### Fav Albums
- Dedicated tab showing only your **favorited** albums, with all the same filters as **Library**.
- Songs and posters continue to play and display normally from `<drive>/fav_album/`.
- **Unfavorite (`♥`)**: Reverts the album folder back to `<download_dir>/<year>/<folder>` and moves it back into the **Library** tab.

### Year Progress
- Table showing every year's status (**Completed**, **In Progress**, etc.), current page, total pages, completed albums, and failed count.

### Failed Queue
- Lists albums that failed or were skipped during download.
- Click **Retry** on an individual album or **Retry All** to clear them from the failed queue so they are downloaded on the next run.

---

## 4. Keyboard Shortcuts (Music Player)

| Key | Action |
| --- | --- |
| `Space` | Play / Pause |
| `←` | Seek backward 5 seconds |
| `→` | Seek forward 5 seconds |

---

## 5. Folder & Data Files

| Path | Purpose |
| --- | --- |
| `<download_dir>/<year>/<album>/` | Normal downloaded albums (`.zip`, extracted `.mp3`, `poster.jpg`, `metadata.json`). |
| `<drive>/fav_album/<year>/<album>/` | Favorited albums moved onto the same drive as `<download_dir>`. |
| `state.json` | Resumable download progress, completed albums, failed queue, and settings. |
| `player_data.json` | Liked songs (`favorites`), favorited albums (`favorite_albums`), and recently played tracks (`recent`). |

---

## 6. Troubleshooting

- **Changes or filters don't update in the browser**: Do a hard refresh with `Ctrl+F5`.
- **No songs appear in Music Player**: Click **Unzip All Existing** inside the **Music Player** tab to extract MP3s from `.zip` archives.
- **Cannot move album to `fav_album`**: Make sure none of the album's MP3 files are currently open or playing in another app, then try again.
