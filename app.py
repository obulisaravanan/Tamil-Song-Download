"""Flask Web UI server for the resumable Masstamilan album downloader."""

from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory

from downloader import DownloaderEngine

app = Flask(__name__)
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
engine = DownloaderEngine()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    return jsonify(engine.get_status())


@app.route("/api/control", methods=["POST"])
def api_control():
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").lower().strip()

    if action == "start":
        ok, msg = engine.start()
    elif action == "pause":
        ok, msg = engine.pause()
    elif action == "resume":
        ok, msg = engine.resume()
    elif action == "stop":
        ok, msg = engine.stop()
    else:
        return jsonify({"ok": False, "message": f"Unknown action: {action}"}), 400

    return jsonify({"ok": ok, "message": msg, "status": engine.get_status()})


@app.route("/api/settings", methods=["POST"])
def api_settings():
    data = request.get_json(silent=True) or {}
    engine.update_settings(
        start_year=data.get("start_year"),
        end_year=data.get("end_year"),
        request_delay=data.get("request_delay"),
        download_poster=data.get("download_poster"),
        download_dir=data.get("download_dir"),
    )
    return jsonify({"ok": True, "settings": engine.get_status()["settings"]})


@app.route("/api/years")
def api_years():
    return jsonify({"years": engine.get_years_summary()})


@app.route("/api/failed")
def api_failed():
    return jsonify({"failed": engine.get_failed_albums()})


@app.route("/api/retry", methods=["POST"])
def api_retry():
    data = request.get_json(silent=True) or {}
    cleared = engine.retry_failed(year=data.get("year"), album_url=data.get("url"))
    return jsonify({"ok": True, "cleared": cleared})


@app.route("/api/albums")
def api_albums():
    year = request.args.get("year", "").strip()
    page = request.args.get("page", "").strip()
    query = request.args.get("q", "").strip()
    starring = request.args.get("starring", "").strip()
    music = request.args.get("music", "").strip()
    director = request.args.get("director", "").strip()
    lyricists = request.args.get("lyricists", "").strip()
    language = request.args.get("language", "").strip()
    favorites_only = request.args.get("favorites", "").strip().lower() in ("1", "true", "yes")
    albums = engine.list_downloaded_albums(
        year=year,
        page=page,
        query=query,
        starring=starring,
        music=music,
        director=director,
        lyricists=lyricists,
        language=language,
        favorites_only=favorites_only,
    )
    return jsonify({"albums": albums, "count": len(albums)})


@app.route("/api/albums/favorite", methods=["POST"])
def api_album_favorite():
    data = request.get_json(silent=True) or {}
    album_id = (data.get("id") or "").strip()
    if not album_id:
        return jsonify({"ok": False, "message": "Missing album id"}), 400
    ok, liked, msg = engine.toggle_favorite_album(album_id)
    if not ok:
        return jsonify({"ok": False, "liked": liked, "message": msg}), 500
    return jsonify({"ok": True, "liked": liked})


@app.route("/api/albums/facets")
def api_albums_facets():
    return jsonify(engine.get_album_facets())


@app.route("/api/album/<year>/<path:folder>")
def api_album_detail(year: str, folder: str):
    detail = engine.get_album_detail(year, folder)
    if not detail:
        return jsonify({"ok": False, "message": "Album not found"}), 404
    return jsonify({"ok": True, "album": detail})


@app.route("/api/logs")
def api_logs():
    limit = int(request.args.get("limit", 120))
    return jsonify({"logs": engine.get_logs(limit=limit)})


@app.route("/api/unzip-all", methods=["POST"])
def api_unzip_all():
    result = engine.unzip_all_existing()
    return jsonify({"ok": True, **result})


@app.route("/api/fresh-reset", methods=["POST"])
def api_fresh_reset():
    result = engine.fresh_reset()
    return jsonify(result)


@app.route("/api/tracks")
def api_tracks():
    q = request.args.get("q", "").strip()
    year = request.args.get("year", "").strip()
    music = request.args.get("music", "").strip()
    mode = request.args.get("mode", "all").strip()
    return jsonify(engine.list_tracks(query=q, year=year, music=music, mode=mode))


@app.route("/api/player/favorite", methods=["POST"])
def api_player_favorite():
    data = request.get_json(silent=True) or {}
    track_id = (data.get("id") or "").strip()
    if not track_id:
        return jsonify({"ok": False, "message": "Missing track id"}), 400
    liked = engine.toggle_favorite(track_id)
    return jsonify({"ok": True, "liked": liked})


@app.route("/api/player/played", methods=["POST"])
def api_player_played():
    data = request.get_json(silent=True) or {}
    track_id = (data.get("id") or "").strip()
    if track_id:
        engine.record_play(track_id)
    return jsonify({"ok": True})


@app.route("/downloads/<path:filename>")
def serve_download(filename: str):
    return send_from_directory(Path(engine.download_dir).resolve(), filename, conditional=True)


@app.route("/fav_downloads/<path:filename>")
def serve_fav_download(filename: str):
    return send_from_directory(engine._get_fav_album_dir().resolve(), filename, conditional=True)


if __name__ == "__main__":
    print("Masstamilan Downloader Web UI running at http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
