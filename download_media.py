import argparse
import pathlib
import shutil
import subprocess
import sys
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError


DEFAULT_URL = "https://www.youtube.com/watch?v=xEah8NzNrGQ&t=162s&pp=ygUQcG9kY2FzdCAxMCBtZW5pdA%3D%3D"


def build_auth_opts(
    cookies_from_browser: str | None, cookies_file: str | None
) -> dict[str, Any]:
    opts: dict[str, Any] = {}
    # Prefer mobile/web clients to reduce format/challenge edge cases.
    opts["extractor_args"] = {
        "youtube": {
            "player_client": ["android", "web"],
        }
    }
    # Force JavaScript runtime and allow up-to-date EJS challenge components.
    opts["js_runtimes"] = {"node": {}}
    opts["remote_components"] = ["ejs:github"]
    if cookies_from_browser:
        opts["cookiesfrombrowser"] = (cookies_from_browser,)
    if cookies_file:
        opts["cookiefile"] = cookies_file
    return opts


def get_video_id(url: str, auth_opts: dict[str, Any]) -> str:
    ydl_opts = {
        "quiet": True,
        "noplaylist": True,
    }
    ydl_opts.update(auth_opts)

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        video_id = info.get("id")
        if not video_id:
            raise RuntimeError("Could not determine video id from URL.")
        return str(video_id)


def has_existing_file(output_dir: pathlib.Path, video_id: str, extension: str) -> bool:
    if not output_dir.exists():
        return False

    marker = f"[{video_id}]"
    for file_path in output_dir.glob(f"*.{extension}"):
        if marker in file_path.name:
            return True
    return False


def find_existing_file(
    output_dir: pathlib.Path, video_id: str, extensions: tuple[str, ...]
) -> pathlib.Path | None:
    if not output_dir.exists():
        return None

    marker = f"[{video_id}]"
    for ext in extensions:
        for file_path in output_dir.glob(f"*.{ext}"):
            if marker in file_path.name:
                return file_path
    return None


def convert_to_mp3(source_path: pathlib.Path) -> pathlib.Path:
    target_path = source_path.with_suffix(".mp3")
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(target_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return target_path


def download_audio(
    url: str, output_dir: pathlib.Path, video_id: str, auth_opts: dict[str, Any]
) -> None:
    if has_existing_file(output_dir, video_id, "mp3"):
        print("Audio already exists. Skipping audio download.")
        return

    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_available = shutil.which("ffmpeg") and shutil.which("ffprobe")

    existing_source = find_existing_file(output_dir, video_id, ("m4a", "mp4", "webm"))
    if ffmpeg_available and existing_source:
        converted_path = convert_to_mp3(existing_source)
        print(f"Converted existing file to MP3: {converted_path.name}")
        return

    if not ffmpeg_available and existing_source:
        print("Audio source already exists but FFmpeg is missing, cannot convert to MP3.")
        print(f"Existing file: {existing_source.name}")
        return

    if ffmpeg_available:
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": str(output_dir / "%(title).200B [%(id)s].%(ext)s"),
            "noplaylist": True,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
        }
    else:
        print("FFmpeg not found. Downloading audio without MP3 conversion.")
        ydl_opts = {
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": str(output_dir / "%(title).200B [%(id)s].%(ext)s"),
            "noplaylist": True,
        }

    ydl_opts.update(auth_opts)

    with YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])


def download_video_720p(
    url: str, output_dir: pathlib.Path, video_id: str, auth_opts: dict[str, Any]
) -> None:
    if has_existing_file(output_dir, video_id, "mp4"):
        print("720p video already exists. Skipping video download.")
        return

    output_dir.mkdir(parents=True, exist_ok=True)
    ydl_opts = {
        "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]",
        "outtmpl": str(output_dir / "%(title).200B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "merge_output_format": "mp4",
    }
    ydl_opts.update(auth_opts)

    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
    except DownloadError:
        # Retry with a looser format selector if strict 720p matching fails.
        fallback_opts = dict(ydl_opts)
        fallback_opts["format"] = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
        with YoutubeDL(fallback_opts) as ydl:
            ydl.download([url])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download a YouTube video as audio (mp3) and video (720p mp4)."
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help="YouTube URL to download.",
    )
    parser.add_argument(
        "--output",
        default="downloads",
        help="Base output folder for downloaded files.",
    )
    parser.add_argument(
        "--cookies-from-browser",
        default=None,
        help="Browser name to load cookies from (for example: edge, chrome, firefox).",
    )
    parser.add_argument(
        "--cookies-file",
        default=None,
        help="Path to exported cookies.txt file.",
    )
    parser.add_argument(
        "--list-formats",
        action="store_true",
        help="Only print available formats and exit.",
    )

    args = parser.parse_args()
    base_output = pathlib.Path(args.output)
    auth_opts = build_auth_opts(args.cookies_from_browser, args.cookies_file)

    try:
        if args.list_formats:
            list_opts = {
                "listformats": True,
                "noplaylist": True,
            }
            list_opts.update(auth_opts)
            with YoutubeDL(list_opts) as ydl:
                ydl.download([args.url])
            return 0

        video_id = get_video_id(args.url, auth_opts)
        download_audio(args.url, base_output / "audio", video_id, auth_opts)
        download_video_720p(args.url, base_output / "video_720p", video_id, auth_opts)
    except Exception as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        print(
            "Tip: try --cookies-from-browser edge (or chrome/firefox) or --cookies-file path_to_cookies.txt",
            file=sys.stderr,
        )
        return 1

    print("Download complete.")
    print(f"Audio folder: {base_output / 'audio'}")
    print(f"Video folder: {base_output / 'video_720p'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
