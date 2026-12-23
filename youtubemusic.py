"""YouTube Music song, album, and playlist downloader outputting tagged MP3s."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from html import unescape
from pathlib import Path
from typing import Any

import yt_dlp
from mutagen.id3 import APIC, TALB, TDRC, TIT2, TPE1, TPE2, TRCK, TXXX, USLT
from mutagen.mp3 import MP3

INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|]+')
WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

DEFAULT_FFMPEG = (
    r"C:\Users\harip\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-9.1-full_build\bin\ffmpeg.exe"
)


def sanitize_filename(value: str, max_len: int = 160) -> str:
    """Make strings safe for Windows, macOS, and Linux filesystems."""
    text = unescape(value or "")
    cleaned = INVALID_FILENAME_RE.sub("_", text).strip(" .")
    if not cleaned:
        cleaned = "untitled"
    stem = cleaned.split(".", 1)[0].upper()
    if stem in WINDOWS_RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned[:max_len]


def resolve_ffmpeg(explicit: str | None) -> str:
    if explicit and Path(explicit).is_file():
        return explicit
    found = shutil.which("ffmpeg")
    if found:
        return found
    if Path(DEFAULT_FFMPEG).is_file():
        return DEFAULT_FFMPEG
    raise RuntimeError("ffmpeg not found. Pass --ffmpeg or install Gyan.FFmpeg.")


def tag_mp3(mp3_path: Path, info: dict[str, Any], pos: int, total: int) -> None:
    audio = MP3(mp3_path)
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags

    title = str(info.get("track") or info.get("title") or mp3_path.stem)
    album = str(info.get("album") or "")
    artists = ", ".join(info["artists"]) if isinstance(info.get("artists"), list) else str(
        info.get("artist") or info.get("uploader") or ""
    )
    album_artist = (
        ", ".join(info["album_artists"])
        if isinstance(info.get("album_artists"), list)
        else artists
    )
    year = str(info.get("release_year") or info.get("upload_date", "")[:4] or "")

    tags.add(TIT2(encoding=3, text=title))
    tags.add(TALB(encoding=3, text=album))
    tags.add(TPE1(encoding=3, text=artists))
    tags.add(TPE2(encoding=3, text=album_artist))
    if year:
        tags.add(TDRC(encoding=3, text=year))
    tags.add(TRCK(encoding=3, text=f"{pos}/{total}"))

    if info.get("webpage_url"):
        tags.add(TXXX(encoding=3, desc="Source", text=str(info["webpage_url"])))
    if info.get("description"):
        tags.add(USLT(encoding=3, lang="eng", desc="Notes", text=str(info["description"])[:4000]))

    thumb_path = mp3_path.with_suffix(".jpg")
    if not thumb_path.is_file():
        thumb_path = mp3_path.with_suffix(".webp")
    if thumb_path.is_file():
        data = thumb_path.read_bytes()
        mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
        tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))
        thumb_path.unlink(missing_ok=True)

    audio.save(v2_version=3)


def load_targets(source: str) -> list[str]:
    path = Path(source)
    if path.is_file():
        return [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
    return [source.strip()]


def download_url(
    url: str,
    out_dir: Path,
    ffmpeg_path: str,
    bitrate: str,
    cookies_file: Path | None,
) -> None:
    bitrate_num = bitrate.rstrip("kK")
    staging_dir = out_dir / "_staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts: dict[str, Any] = {
        "format": "bestaudio/best",
        "outtmpl": str(staging_dir / "%(id)s.%(ext)s"),
        "ffmpeg_location": ffmpeg_path,
        "writethumbnail": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": False,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": bitrate_num,
            },
            {
                "key": "FFmpegThumbnailsConvertor",
                "format": "jpg",
                "when": "before_dl",
            },
        ],
    }
    if cookies_file:
        ydl_opts["cookiefile"] = str(cookies_file)

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)

    entries = info.get("entries") if isinstance(info, dict) and info.get("entries") else [info]
    valid_entries = [e for e in entries if isinstance(e, dict)]
    total = len(valid_entries) or 1

    for idx, entry in enumerate(valid_entries, start=1):
        vid = entry.get("id")
        if not vid:
            continue
        staged_mp3 = staging_dir / f"{vid}.mp3"
        if not staged_mp3.is_file():
            continue

        album = sanitize_filename(str(entry.get("album") or entry.get("playlist_title") or "Singles"))
        artist = sanitize_filename(
            ", ".join(entry["artists"])
            if isinstance(entry.get("artists"), list)
            else str(entry.get("artist") or entry.get("uploader") or "Unknown Artist")
        )
        title = sanitize_filename(str(entry.get("track") or entry.get("title") or vid))

        playlist_title = (
            info.get("title")
            if isinstance(info, dict) and info.get("entries")
            else None
        )
        folder_name = sanitize_filename(
            str(playlist_title or entry.get("playlist_title") or entry.get("album") or "Singles")
        )

        dest_folder = out_dir / folder_name
        dest_folder.mkdir(parents=True, exist_ok=True)
        dest_mp3 = dest_folder / f"{idx:02d}. {title}.mp3"

        for ext in (".jpg", ".webp", ".png"):
            src_thumb = staging_dir / f"{vid}{ext}"
            if src_thumb.is_file():
                src_thumb.replace(dest_mp3.with_suffix(".jpg"))
                break

        staged_mp3.replace(dest_mp3)
        tag_mp3(dest_mp3, entry, idx, total)
        print(f"[OK] {dest_mp3}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Download YouTube Music tracks/playlists as tagged MP3s.")
    parser.add_argument("source", help="YouTube Music URL or path to a .txt file of URLs")
    parser.add_argument("-o", "--out", type=Path, default=Path("Downloads_YTM"), help="Output directory")
    parser.add_argument("-b", "--bitrate", default="320k", help="MP3 bitrate (e.g. 192k, 256k, 320k)")
    parser.add_argument("--ffmpeg", default=None, help="Explicit path to ffmpeg.exe")
    parser.add_argument("--cookies", type=Path, default=None, help="Optional Netscape cookies.txt")
    args = parser.parse_args()

    ffmpeg_path = resolve_ffmpeg(args.ffmpeg)
    targets = load_targets(args.source)

    failures = 0
    for url in targets:
        try:
            download_url(url, args.out, ffmpeg_path, args.bitrate, args.cookies)
        except Exception as exc:
            failures += 1
            print(f"[FAIL] {url} -> {exc}", file=sys.stderr)

    return 1 if failures == len(targets) and targets else 0


if __name__ == "__main__":
    raise SystemExit(main())
