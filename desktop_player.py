"""Standalone Windows desktop music player for local F:\\Songs archive.

Built with PySide6 (Qt) so it loads local MP3 files directly from disk with zero
browser overhead. Default folder is F:\\Songs, with a Change Folder button.
Shares player_data.json (Favorites / Recently Played) when run beside the Web UI.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

DEFAULT_SONGS_DIR = r"F:\Songs"
APP_CONFIG_FILE = Path.home() / ".song_player_config.json"
BGM_REGEX = re.compile(r"(?:^|[^a-zA-Z0-9])bgm(?:[^a-zA-Z0-9]|$)|original background score", re.IGNORECASE)


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    val = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0:
            return f"{val:.1f} {unit}"
    return f"{val:.1f} PB"


def format_ms(ms: int) -> str:
    if ms < 0:
        return "0:00"
    sec = ms // 1000
    return f"{sec // 60}:{sec % 60:02d}"


def clean_track_title(stem: str) -> str:
    title = re.sub(r"^\d+\s*[-_.]\s*", "", stem)
    title = re.sub(r"\s*-\s*MassTamilan.*$", "", title, flags=re.IGNORECASE).strip()
    return title or stem


class SongPlayerWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("SongPlayer — Desktop Music Player")
        self.resize(1220, 760)

        self.songs_dir = self._load_config_folder()
        self.cache_file = Path.home() / ".song_player_cache.json"
        self.player_data_file = self._resolve_player_data_file()

        self.all_tracks: list[dict[str, Any]] = []
        self.visible_tracks: list[dict[str, Any]] = []
        self.current_index: int = -1
        self.current_track_id: str = ""
        self.playlist_mode: str = "all"  # all | favorites | recent
        self.shuffle_enabled: bool = False
        self.repeat_mode: str = "off"  # off | all | one
        self.seeking: bool = False

        self.player_data = self._load_player_data()

        # Audio engine
        self.audio_output = QAudioOutput()
        self.audio_output.setVolume(0.85)
        self.player = QMediaPlayer()
        self.player.setAudioOutput(self.audio_output)

        self._build_ui()
        self._apply_dark_theme()
        self._connect_signals()

        self._load_library(force_rescan=False)

    # ------------------------------------------------------------------
    # Config & persistence
    # ------------------------------------------------------------------
    def _resolve_player_data_file(self) -> Path:
        local = Path("player_data.json")
        if local.exists():
            return local
        return Path.home() / ".song_player_data.json"

    def _load_config_folder(self) -> str:
        if APP_CONFIG_FILE.exists():
            try:
                data = json.loads(APP_CONFIG_FILE.read_text(encoding="utf-8"))
                folder = data.get("songs_dir")
                if folder and Path(folder).exists():
                    return folder
            except Exception:
                pass
        return DEFAULT_SONGS_DIR

    def _save_config_folder(self, folder: str) -> None:
        try:
            APP_CONFIG_FILE.write_text(json.dumps({"songs_dir": folder}, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _load_player_data(self) -> dict[str, Any]:
        if not self.player_data_file.exists():
            return {"favorites": [], "recent": []}
        try:
            data = json.loads(self.player_data_file.read_text(encoding="utf-8"))
            data.setdefault("favorites", [])
            data.setdefault("recent", [])
            return data
        except Exception:
            return {"favorites": [], "recent": []}

    def _save_player_data(self) -> None:
        try:
            tmp = self.player_data_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.player_data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.player_data_file)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(12, 12, 12, 10)
        main_layout.setSpacing(10)

        # Body: sidebar + main track area
        body = QHBoxLayout()
        body.setSpacing(12)

        # Left sidebar
        sidebar = QWidget()
        sidebar.setFixedWidth(210)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(10, 10, 10, 10)
        sb_layout.setSpacing(8)
        sidebar.setObjectName("Sidebar")

        lbl_brand = QLabel("SongPlayer")
        lbl_brand.setObjectName("Brand")
        sb_layout.addWidget(lbl_brand)

        self.lbl_folder = QLabel(self.songs_dir)
        self.lbl_folder.setObjectName("Muted")
        self.lbl_folder.setWordWrap(True)
        sb_layout.addWidget(self.lbl_folder)

        self.btn_all = QPushButton("All Songs")
        self.btn_fav = QPushButton("Favorites ♥")
        self.btn_recent = QPushButton("Recently Played")
        for b in (self.btn_all, self.btn_fav, self.btn_recent):
            b.setCheckable(True)
            b.setObjectName("NavBtn")
            sb_layout.addWidget(b)
        self.btn_all.setChecked(True)

        sb_layout.addSpacing(12)
        self.btn_refresh = QPushButton("Refresh Library")
        self.btn_folder = QPushButton("Change Folder…")
        sb_layout.addWidget(self.btn_refresh)
        sb_layout.addWidget(self.btn_folder)
        sb_layout.addStretch()

        self.lbl_status = QLabel("Ready")
        self.lbl_status.setObjectName("Muted")
        self.lbl_status.setWordWrap(True)
        sb_layout.addWidget(self.lbl_status)

        body.addWidget(sidebar)

        # Center area: filters + track table
        center = QVBoxLayout()
        center.setSpacing(8)

        filter_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search song, album, music director, starring, year…")
        self.cb_year = QComboBox()
        self.cb_music = QComboBox()
        self.cb_starring = QComboBox()
        self.cb_director = QComboBox()
        self.btn_clear = QPushButton("Clear")

        for cb, label in (
            (self.cb_year, "All Years"),
            (self.cb_music, "All Music"),
            (self.cb_starring, "All Starring"),
            (self.cb_director, "All Directors"),
        ):
            cb.addItem(label, "")
            cb.setMinimumWidth(130)

        filter_row.addWidget(self.search_input, 2)
        filter_row.addWidget(self.cb_year)
        filter_row.addWidget(self.cb_music)
        filter_row.addWidget(self.cb_starring)
        filter_row.addWidget(self.cb_director)
        filter_row.addWidget(self.btn_clear)
        center.addLayout(filter_row)

        self.lbl_count = QLabel("0 tracks")
        self.lbl_count.setObjectName("Muted")
        center.addWidget(self.lbl_count)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["#", "Song", "Album", "Music", "Year", "Size", "Like"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        center.addWidget(self.table, 1)

        body.addLayout(center, 1)
        main_layout.addLayout(body, 1)

        # Bottom Spotify-style player bar
        bar = QWidget()
        bar.setObjectName("PlayerBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(14, 10, 14, 10)
        bar_layout.setSpacing(14)

        self.lbl_poster = QLabel()
        self.lbl_poster.setFixedSize(52, 52)
        self.lbl_poster.setScaledContents(True)
        self.lbl_poster.setObjectName("Poster")
        bar_layout.addWidget(self.lbl_poster)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.lbl_now_title = QLabel("Not Playing")
        self.lbl_now_title.setObjectName("NowTitle")
        self.lbl_now_sub = QLabel("Double-click any song to play")
        self.lbl_now_sub.setObjectName("Muted")
        info_col.addWidget(self.lbl_now_title)
        info_col.addWidget(self.lbl_now_sub)
        bar_layout.addLayout(info_col, 1)

        self.btn_like_now = QPushButton("♡")
        self.btn_like_now.setFixedWidth(36)
        self.btn_like_now.setObjectName("IconBtn")
        bar_layout.addWidget(self.btn_like_now)

        center_ctrl = QVBoxLayout()
        center_ctrl.setSpacing(4)
        btns = QHBoxLayout()
        btns.setAlignment(Qt.AlignCenter)
        self.btn_shuffle = QPushButton("⇄")
        self.btn_prev = QPushButton("⏮")
        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("PlayBtn")
        self.btn_next = QPushButton("⏭")
        self.btn_repeat = QPushButton("↻")
        for b in (self.btn_shuffle, self.btn_prev, self.btn_next, self.btn_repeat):
            b.setObjectName("IconBtn")
            b.setFixedWidth(34)
        self.btn_play.setFixedSize(40, 40)
        btns.addWidget(self.btn_shuffle)
        btns.addWidget(self.btn_prev)
        btns.addWidget(self.btn_play)
        btns.addWidget(self.btn_next)
        btns.addWidget(self.btn_repeat)
        center_ctrl.addLayout(btns)

        seek_row = QHBoxLayout()
        self.lbl_time = QLabel("0:00")
        self.lbl_time.setObjectName("Muted")
        self.seek_slider = QSlider(Qt.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.lbl_dur = QLabel("0:00")
        self.lbl_dur.setObjectName("Muted")
        seek_row.addWidget(self.lbl_time)
        seek_row.addWidget(self.seek_slider, 1)
        seek_row.addWidget(self.lbl_dur)
        center_ctrl.addLayout(seek_row)
        bar_layout.addLayout(center_ctrl, 2)

        vol_row = QHBoxLayout()
        self.btn_mute = QPushButton("🔊")
        self.btn_mute.setObjectName("IconBtn")
        self.btn_mute.setFixedWidth(32)
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(85)
        self.vol_slider.setFixedWidth(100)
        vol_row.addWidget(self.btn_mute)
        vol_row.addWidget(self.vol_slider)
        bar_layout.addLayout(vol_row)

        main_layout.addWidget(bar)

    def _apply_dark_theme(self) -> None:
        self.setStyleSheet(
            """
            QWidget { background: #0f1117; color: #eef1f7; font-family: "Segoe UI", sans-serif; font-size: 13px; }
            #Sidebar, #PlayerBar { background: #171a23; border: 1px solid #2a3142; border-radius: 10px; }
            #Brand { font-size: 18px; font-weight: 700; color: #ffffff; }
            #Muted { color: #9aa4b8; font-size: 12px; }
            #NowTitle { font-size: 14px; font-weight: 700; color: #ffffff; }
            #Poster { background: #1f2430; border-radius: 6px; }
            QLineEdit, QComboBox { background: #1f2430; border: 1px solid #2a3142; border-radius: 7px; padding: 6px 8px; }
            QPushButton { background: #1f2430; border: 1px solid #2a3142; border-radius: 7px; padding: 6px 10px; font-weight: 600; }
            QPushButton:hover { border-color: #4f8cff; }
            #NavBtn { text-align: left; padding: 8px 12px; border: 1px solid transparent; }
            #NavBtn:checked { background: #22293a; border-color: #4f8cff; color: #82b4ff; }
            #IconBtn { background: transparent; border: none; font-size: 16px; color: #9aa4b8; }
            #IconBtn:hover { color: #ffffff; }
            #PlayBtn { background: #ffffff; color: #111111; border-radius: 20px; font-size: 15px; font-weight: 700; }
            QTableWidget { background: #171a23; border: 1px solid #2a3142; border-radius: 8px; gridline-color: #232836; }
            QHeaderView::section { background: #1d2230; color: #9aa4b8; border: none; padding: 7px; font-weight: 600; }
            QTableWidget::item:selected { background: rgba(79, 140, 255, 0.28); color: #82b4ff; }
            QSlider::groove:horizontal { height: 5px; background: #2a3142; border-radius: 3px; }
            QSlider::sub-page:horizontal { background: #4f8cff; border-radius: 3px; }
            QSlider::handle:horizontal { width: 12px; height: 12px; margin: -4px 0; background: #ffffff; border-radius: 6px; }
            """
        )

    def _connect_signals(self) -> None:
        self.btn_all.clicked.connect(lambda: self._set_mode("all"))
        self.btn_fav.clicked.connect(lambda: self._set_mode("favorites"))
        self.btn_recent.clicked.connect(lambda: self._set_mode("recent"))
        self.btn_refresh.clicked.connect(lambda: self._load_library(force_rescan=True))
        self.btn_folder.clicked.connect(self._choose_folder)

        self.search_input.textChanged.connect(self._apply_filters)
        self.cb_year.currentIndexChanged.connect(self._apply_filters)
        self.cb_music.currentIndexChanged.connect(self._apply_filters)
        self.cb_starring.currentIndexChanged.connect(self._apply_filters)
        self.cb_director.currentIndexChanged.connect(self._apply_filters)
        self.btn_clear.clicked.connect(self._clear_filters)

        self.table.cellDoubleClicked.connect(lambda row, col: self._play_row(row))
        self.table.cellClicked.connect(self._handle_table_click)

        self.btn_play.clicked.connect(self._toggle_play_pause)
        self.btn_next.clicked.connect(self._play_next)
        self.btn_prev.clicked.connect(self._play_prev)
        self.btn_shuffle.clicked.connect(self._toggle_shuffle)
        self.btn_repeat.clicked.connect(self._cycle_repeat)
        self.btn_like_now.clicked.connect(self._toggle_like_current)
        self.btn_mute.clicked.connect(self._toggle_mute)
        self.vol_slider.valueChanged.connect(lambda v: self.audio_output.setVolume(v / 100.0))

        self.seek_slider.sliderPressed.connect(lambda: setattr(self, "seeking", True))
        self.seek_slider.sliderReleased.connect(self._finish_seek)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)

    # ------------------------------------------------------------------
    # Library loading & caching
    # ------------------------------------------------------------------
    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Songs Folder", self.songs_dir)
        if not folder:
            return
        self.songs_dir = folder
        self.lbl_folder.setText(folder)
        self._save_config_folder(folder)
        self._load_library(force_rescan=True)

    def _load_library(self, force_rescan: bool = False) -> None:
        root = Path(self.songs_dir)
        if not root.exists():
            self.all_tracks = []
            self.lbl_status.setText(f"Folder not found: {self.songs_dir}")
            self._populate_filter_combos()
            self._apply_filters()
            return

        if not force_rescan and self.cache_file.exists():
            try:
                cache = json.loads(self.cache_file.read_text(encoding="utf-8"))
                if cache.get("songs_dir") == self.songs_dir and isinstance(cache.get("tracks"), list):
                    self.all_tracks = cache["tracks"]
                    self.lbl_status.setText(f"Loaded {len(self.all_tracks)} tracks from cache")
                    self._populate_filter_combos()
                    self._apply_filters()
                    return
            except Exception:
                pass

        self.lbl_status.setText("Scanning folder…")
        QApplication.processEvents()

        tracks: list[dict[str, Any]] = []
        for ydir in sorted([p for p in root.iterdir() if p.is_dir()], key=lambda p: p.name, reverse=True):
            for adir in sorted([p for p in ydir.iterdir() if p.is_dir()], key=lambda p: p.name.lower()):
                meta: dict[str, Any] = {}
                meta_path = adir / "metadata.json"
                if meta_path.exists():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except Exception:
                        meta = {}
                album_title = meta.get("title", adir.name)
                if BGM_REGEX.search(f"{adir.name} {album_title}"):
                    continue
                poster = str(adir / "poster.jpg") if (adir / "poster.jpg").exists() else ""
                for mp3 in sorted(
                    [f for f in adir.iterdir() if f.is_file() and f.suffix.lower() == ".mp3"],
                    key=lambda p: p.name.lower(),
                ):
                    if BGM_REGEX.search(mp3.name):
                        continue
                    tracks.append(
                        {
                            "id": f"{ydir.name}/{adir.name}/{mp3.name}",
                            "title": clean_track_title(mp3.stem),
                            "album": album_title,
                            "year": ydir.name,
                            "music": meta.get("music", ""),
                            "starring": meta.get("starring", ""),
                            "director": meta.get("director", ""),
                            "poster": poster,
                            "path": str(mp3),
                            "size": format_bytes(mp3.stat().st_size),
                        }
                    )

        self.all_tracks = tracks
        try:
            self.cache_file.write_text(
                json.dumps({"songs_dir": self.songs_dir, "tracks": tracks}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
        self.lbl_status.setText(f"Indexed {len(tracks)} tracks")
        self._populate_filter_combos()
        self._apply_filters()

    def _populate_filter_combos(self) -> None:
        years = sorted({t["year"] for t in self.all_tracks}, reverse=True)
        music = sorted({x.strip() for t in self.all_tracks for x in t.get("music", "").split(",") if x.strip()}, key=str.lower)
        starring = sorted({x.strip() for t in self.all_tracks for x in t.get("starring", "").split(",") if x.strip()}, key=str.lower)
        directors = sorted({x.strip() for t in self.all_tracks for x in t.get("director", "").split(",") if x.strip()}, key=str.lower)

        for cb, label, vals in (
            (self.cb_year, "All Years", years),
            (self.cb_music, "All Music", music),
            (self.cb_starring, "All Starring", starring),
            (self.cb_director, "All Directors", directors),
        ):
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(label, "")
            for v in vals:
                cb.addItem(v, v)
            cb.blockSignals(False)

    def _set_mode(self, mode: str) -> None:
        self.playlist_mode = mode
        self.btn_all.setChecked(mode == "all")
        self.btn_fav.setChecked(mode == "favorites")
        self.btn_recent.setChecked(mode == "recent")
        self._apply_filters()

    def _clear_filters(self) -> None:
        self.search_input.clear()
        for cb in (self.cb_year, self.cb_music, self.cb_starring, self.cb_director):
            cb.setCurrentIndex(0)
        self._apply_filters()

    def _apply_filters(self) -> None:
        q = self.search_input.text().strip().lower()
        year = self.cb_year.currentData() or ""
        music = (self.cb_music.currentData() or "").lower()
        starring = (self.cb_starring.currentData() or "").lower()
        director = (self.cb_director.currentData() or "").lower()
        favs = set(self.player_data.get("favorites", []))
        recent_order = {tid: idx for idx, tid in enumerate(self.player_data.get("recent", []))}

        filtered = []
        for t in self.all_tracks:
            if self.playlist_mode == "favorites" and t["id"] not in favs:
                continue
            if self.playlist_mode == "recent" and t["id"] not in recent_order:
                continue
            if year and t["year"] != year:
                continue
            if music and music not in [x.strip().lower() for x in t.get("music", "").split(",")]:
                continue
            if starring and starring not in [x.strip().lower() for x in t.get("starring", "").split(",")]:
                continue
            if director and director not in [x.strip().lower() for x in t.get("director", "").split(",")]:
                continue
            if q:
                hay = f"{t['title']} {t['album']} {t['music']} {t['starring']} {t['director']} {t['year']}".lower()
                if q not in hay:
                    continue
            filtered.append(t)

        if self.playlist_mode == "recent":
            filtered.sort(key=lambda t: recent_order.get(t["id"], 9999))

        self.visible_tracks = filtered
        self.lbl_count.setText(f"{len(filtered)} track(s)")
        self._render_table()

    def _render_table(self) -> None:
        favs = set(self.player_data.get("favorites", []))
        self.table.setRowCount(len(self.visible_tracks))
        playing_row = -1
        for row, t in enumerate(self.visible_tracks):
            is_playing = t["id"] == self.current_track_id
            if is_playing:
                playing_row = row
            items = [
                QTableWidgetItem("▶" if is_playing else str(row + 1)),
                QTableWidgetItem(t["title"]),
                QTableWidgetItem(t["album"]),
                QTableWidgetItem(t["music"] or "—"),
                QTableWidgetItem(t["year"]),
                QTableWidgetItem(t["size"]),
                QTableWidgetItem("♥" if t["id"] in favs else "♡"),
            ]
            for col, item in enumerate(items):
                if is_playing:
                    item.setForeground(QColor("#82b4ff"))
                if col == 6 and t["id"] in favs:
                    item.setForeground(QColor("#ef4444"))
                self.table.setItem(row, col, item)

        if playing_row >= 0:
            self.table.selectRow(playing_row)

    # ------------------------------------------------------------------
    # Playback controls
    # ------------------------------------------------------------------
    def _handle_table_click(self, row: int, col: int) -> None:
        if col == 6 and 0 <= row < len(self.visible_tracks):
            tid = self.visible_tracks[row]["id"]
            self._toggle_favorite_id(tid)

    def _play_row(self, row: int) -> None:
        if row < 0 or row >= len(self.visible_tracks):
            return
        self.current_index = row
        t = self.visible_tracks[row]
        self.current_track_id = t["id"]

        self.player.setSource(QUrl.fromLocalFile(t["path"]))
        self.player.play()

        self.lbl_now_title.setText(t["title"])
        self.lbl_now_sub.setText(f"{t['album']} · {t['music'] or t['year']}")
        if t.get("poster") and Path(t["poster"]).exists():
            self.lbl_poster.setPixmap(QPixmap(t["poster"]))
        else:
            self.lbl_poster.clear()

        liked = t["id"] in self.player_data.get("favorites", [])
        self.btn_like_now.setText("♥" if liked else "♡")

        recent = self.player_data.setdefault("recent", [])
        if t["id"] in recent:
            recent.remove(t["id"])
        recent.insert(0, t["id"])
        self.player_data["recent"] = recent[:50]
        self._save_player_data()

        self._render_table()
        self.table.scrollToItem(self.table.item(row, 1), QTableWidget.PositionAtCenter)

    def _toggle_play_pause(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        elif self.player.source().isValid():
            self.player.play()
        elif self.visible_tracks:
            self._play_row(0)

    def _play_next(self) -> None:
        if not self.visible_tracks:
            return
        if self.repeat_mode == "one" and self.current_index >= 0:
            self._play_row(self.current_index)
            return
        if self.shuffle_enabled:
            self._play_row(random.randrange(len(self.visible_tracks)))
            return
        nxt = self.current_index + 1
        if nxt < len(self.visible_tracks):
            self._play_row(nxt)
        elif self.repeat_mode == "all":
            self._play_row(0)

    def _play_prev(self) -> None:
        if not self.visible_tracks:
            return
        if self.player.position() > 3000:
            self.player.setPosition(0)
            return
        prv = self.current_index - 1
        self._play_row(prv if prv >= 0 else len(self.visible_tracks) - 1)

    def _toggle_shuffle(self) -> None:
        self.shuffle_enabled = not self.shuffle_enabled
        self.btn_shuffle.setStyleSheet("color: #4f8cff;" if self.shuffle_enabled else "")

    def _cycle_repeat(self) -> None:
        self.repeat_mode = "all" if self.repeat_mode == "off" else "one" if self.repeat_mode == "all" else "off"
        self.btn_repeat.setText("↻1" if self.repeat_mode == "one" else "↻")
        self.btn_repeat.setStyleSheet("color: #4f8cff;" if self.repeat_mode != "off" else "")

    def _toggle_favorite_id(self, tid: str) -> None:
        favs = self.player_data.setdefault("favorites", [])
        if tid in favs:
            favs.remove(tid)
            liked = False
        else:
            favs.append(tid)
            liked = True
        self._save_player_data()
        if tid == self.current_track_id:
            self.btn_like_now.setText("♥" if liked else "♡")
        self._render_table()

    def _toggle_like_current(self) -> None:
        if self.current_track_id:
            self._toggle_favorite_id(self.current_track_id)

    def _toggle_mute(self) -> None:
        muted = not self.audio_output.isMuted()
        self.audio_output.setMuted(muted)
        self.btn_mute.setText("🔇" if muted else "🔊")

    def _finish_seek(self) -> None:
        self.player.setPosition(self.seek_slider.value())
        self.seeking = False

    def _on_position_changed(self, pos: int) -> None:
        if not self.seeking:
            self.seek_slider.setValue(pos)
        self.lbl_time.setText(format_ms(pos))

    def _on_duration_changed(self, dur: int) -> None:
        self.seek_slider.setRange(0, dur)
        self.lbl_dur.setText(format_ms(dur))

    def _on_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self.btn_play.setText("❚❚" if state == QMediaPlayer.PlayingState else "▶")

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.EndOfMedia:
            self._play_next()


def main() -> None:
    app = QApplication(sys.argv)
    win = SongPlayerWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
