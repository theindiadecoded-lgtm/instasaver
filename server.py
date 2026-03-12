"""
VaultDL Backend Server
======================
Requirements:
    pip install flask flask-cors yt-dlp

Run:
    python server.py

Then open index.html in browser or use inside Android WebView.
"""

from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import yt_dlp
import os
import tempfile
import traceback
import re

app = Flask(__name__)
CORS(app)  # Allow requests from WebView / browser

DOWNLOAD_DIR = tempfile.gettempdir()


def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "_", name)[:100]


@app.route("/health")
def health():
    return jsonify({"status": "ok", "version": "1.0.0"})


@app.route("/info", methods=["POST"])
def get_info():
    """Returns metadata about a video URL (title, thumbnail, duration, formats)"""
    data = request.get_json()
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return jsonify({
                "title":      info.get("title", "Unknown"),
                "thumbnail":  info.get("thumbnail"),
                "duration":   info.get("duration"),
                "uploader":   info.get("uploader"),
                "view_count": info.get("view_count"),
                "formats": [
                    {
                        "format_id": f.get("format_id"),
                        "ext":       f.get("ext"),
                        "height":    f.get("height"),
                        "fps":       f.get("fps"),
                        "filesize":  f.get("filesize"),
                        "vcodec":    f.get("vcodec"),
                        "acodec":    f.get("acodec"),
                    }
                    for f in info.get("formats", [])
                    if f.get("ext") in ("mp4", "webm", "m4a", "mp3")
                ]
            })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/download", methods=["POST"])
def download():
    """
    Downloads a video/audio and streams it back to the client.

    Body JSON:
        url      (str)  : video URL
        format   (str)  : "video" | "audio" | "video_only" | "thumbnail"
        quality  (str)  : "best" | "1080" | "720" | "480" | "360"
    """
    data = request.get_json()
    url     = data.get("url", "").strip()
    fmt     = data.get("format", "video")
    quality = data.get("quality", "best")

    if not url:
        return jsonify({"error": "URL is required"}), 400

    try:
        output_path, filename = _do_download(url, fmt, quality)
        return send_file(
            output_path,
            as_attachment=True,
            download_name=filename
        )
    except yt_dlp.utils.DownloadError as e:
        msg = str(e)
        if "Private video" in msg:
            msg = "This video is private or unavailable."
        elif "age-restricted" in msg.lower():
            msg = "Age-restricted video — cannot download."
        return jsonify({"error": msg}), 422
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Download failed: {str(e)}"}), 500


def _do_download(url: str, fmt: str, quality: str) -> tuple[str, str]:
    """
    Runs yt-dlp and returns (filepath, filename).
    """
    tmp_dir = tempfile.mkdtemp()

    # ── Build format selector ───────────────────────────────────────
    if fmt == "audio":
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(tmp_dir, "%(title)s.%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            "quiet": True,
        }

    elif fmt == "video_only":
        height_filter = f"[height<={quality}]" if quality != "best" else ""
        ydl_opts = {
            "format": f"bestvideo{height_filter}/best",
            "outtmpl": os.path.join(tmp_dir, "%(title)s.%(ext)s"),
            "quiet": True,
        }

    elif fmt == "thumbnail":
        ydl_opts = {
            "skip_download": True,
            "writethumbnail": True,
            "outtmpl": os.path.join(tmp_dir, "%(title)s"),
            "quiet": True,
        }

    else:  # "video" (video + audio, default)
        if quality == "best":
            fmt_str = "bestvideo+bestaudio/best"
        else:
            fmt_str = f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]"

        ydl_opts = {
            "format": fmt_str,
            "outtmpl": os.path.join(tmp_dir, "%(title)s.%(ext)s"),
            "merge_output_format": "mp4",
            "quiet": True,
        }

    # ── Run download ────────────────────────────────────────────────
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)

    # ── Find the output file ────────────────────────────────────────
    files = [f for f in os.listdir(tmp_dir) if not f.endswith(".part")]
    if not files:
        raise RuntimeError("No output file found after download.")

    # For thumbnail, look for image
    if fmt == "thumbnail":
        img_files = [f for f in files if f.lower().endswith((".jpg", ".png", ".webp"))]
        files = img_files if img_files else files

    output_file = os.path.join(tmp_dir, files[0])
    safe_name   = sanitize_filename(files[0])
    return output_file, safe_name


if __name__ == "__main__":
    print("=" * 50)
    print("  VaultDL Backend Server")
    print("  Running on http://localhost:5000")
    print("  Open index.html in your browser")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5000, debug=False)
