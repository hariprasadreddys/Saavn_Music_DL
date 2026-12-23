"""Clean JioSaavn song, album, and playlist downloader with MP3 transcoding and ID3 tagging."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from html import unescape
from pathlib import Path
from typing import Any

import requests
from mutagen.id3 import APIC, TALB, TDRC, TIT2, TPE1, TPE2, TRCK, TXXX, USLT
from mutagen.mp3 import MP3

API_URL = "https://www.jiosaavn.com/api.php"

ALBUM_SONG_RE = re.compile(r"https?://www\.jiosaavn\.com/(album|song)/.+?/([^/?#]+)")
PLAYLIST_RE = re.compile(
    r"https?://www\.jiosaavn\.com/(s/playlist|featured)/.+/([^/?#]+)"
)
JSON_RE = re.compile(r"(\{.*\})", re.DOTALL)
INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|]+')
WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

LOGO = r"""
   _  _         ___                    ___  _
  (_)(_) ___   / __|  __ _  __ _ __ _|   \| |
  | || |/ _ \  \__ \ / _` |/ _` |\ V / |) | |
 _/ || |\___/  |___/ \__,_|\__,_| \_/|___/|_|
|__/|__/
"""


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


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON even if JioSaavn prepends debug/wrapper text."""
    try:
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = JSON_RE.search(raw_text)
    if not match:
        raise ValueError("Could not find JSON object in JioSaavn response.")
    parsed = json.loads(match.group(1))
    if not isinstance(parsed, dict):
        raise ValueError("Unexpected JSON payload format.")
    return parsed


def clear_console() -> None:
    os.system("clear" if os.name == "posix" else "cls")


class JioSaavnDownloader:
    def __init__(self, output_dir: Path, bitrate: str = "320k", timeout: int = 30) -> None:
        self.output_dir = output_dir
        self.bitrate = bitrate
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.jiosaavn.com/",
            }
        )

    def _get_json(self, params: dict[str, Any]) -> dict[str, Any]:
        resp = self.session.get(API_URL, params=params, timeout=self.timeout)
        resp.raise_for_status()
        return extract_json_object(resp.text)

    def _download_file(self, url: str, dest: Path) -> None:
        part = dest.with_suffix(dest.suffix + ".part")
        try:
            with self.session.get(url, stream=True, timeout=self.timeout) as resp:
                resp.raise_for_status()
                with part.open("wb") as handle:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if chunk:
                            handle.write(chunk)
            part.replace(dest)
        except Exception:
            part.unlink(missing_ok=True)
            raise

    def get_cdn_url(self, encrypted_url: str) -> str:
        payload = self._get_json(
            {
                "__call": "song.generateAuthToken",
                "url": encrypted_url,
                "bitrate": "320",
                "api_version": "4",
                "_format": "json",
                "ctx": "web6dot0",
                "_marker": "0",
            }
        )
        auth_url = payload.get("auth_url")
        if not auth_url:
            raise RuntimeError("JioSaavn did not return an auth_url.")
        return auth_url.replace("web", "aac", 1)

    def transcode_to_mp3(self, src_m4a: Path, dst_mp3: Path) -> None:
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                "ffmpeg not found in PATH. Install it with: winget install Gyan.FFmpeg"
            )

        tmp_mp3 = dst_mp3.with_suffix(".mp3.part")
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src_m4a),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            self.bitrate,
            "-map_metadata",
            "-1",
            "-f",
            "mp3",
            str(tmp_mp3),
        ]
        try:
            subprocess.run(cmd, check=True)
            tmp_mp3.replace(dst_mp3)
        finally:
            tmp_mp3.unlink(missing_ok=True)
            src_m4a.unlink(missing_ok=True)

    def tag_track(
        self,
        meta: dict[str, Any],
        song_path: Path,
        cover_path: Path | None,
        album_artist: str | None,
        pos: int,
        total: int,
    ) -> None:
        audio = MP3(song_path)
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags

        title = unescape(str(meta.get("song") or song_path.stem))
        album = unescape(str(meta.get("album") or ""))
        artists = unescape(str(meta.get("primary_artists") or ""))
        year = str(meta.get("release_date") or meta.get("year") or "")

        tags.add(TIT2(encoding=3, text=title))
        tags.add(TALB(encoding=3, text=album))
        tags.add(TPE1(encoding=3, text=artists))
        tags.add(TPE2(encoding=3, text=album_artist or artists))
        if year:
            tags.add(TDRC(encoding=3, text=year))
        tags.add(TRCK(encoding=3, text=f"{pos}/{total}"))

        if meta.get("label"):
            tags.add(TXXX(encoding=3, desc="Record label", text=str(meta["label"])))
        if meta.get("copyright_text"):
            tags.add(TXXX(encoding=3, desc="Copyright", text=str(meta["copyright_text"])))
        if meta.get("language"):
            tags.add(
                TXXX(encoding=3, desc="Language", text=str(meta["language"]).title())
            )

        for key, desc in (
            ("featured_artists", "Featured artists"),
            ("singers", "Singers"),
            ("starring", "Starring"),
        ):
            val = str(meta.get(key) or "").strip()
            if len(val) > 1:
                tags.add(TXXX(encoding=3, desc=desc, text=unescape(val)))

        if str(meta.get("has_lyrics")).lower() == "true" and meta.get("id"):
            try:
                lyrics_data = self._get_json(
                    {
                        "__call": "lyrics.getLyrics",
                        "ctx": "web6dot0",
                        "api_version": "4",
                        "_format": "json",
                        "_marker": "0",
                        "lyrics_id": meta["id"],
                    }
                )
                lyrics = lyrics_data.get("lyrics")
                if lyrics:
                    tags.add(
                        USLT(
                            encoding=3,
                            lang="eng",
                            desc="",
                            text=unescape(str(lyrics)).replace("<br>", "\n"),
                        )
                    )
            except Exception:
                pass

        if cover_path and cover_path.is_file():
            cover_bytes = cover_path.read_bytes()
            mime = (
                "image/png"
                if cover_bytes.startswith(b"\x89PNG")
                else "image/jpeg"
            )
            tags.add(
                APIC(encoding=3, mime=mime, type=3, desc="Cover", data=cover_bytes)
            )

        audio.save(v2_version=3)

    def process_track(
        self,
        song_token: str,
        album_artist: str | None = None,
        pos: int = 1,
        total: int = 1,
        playlist_folder: str | None = None,
    ) -> None:
        payload = self._get_json(
            {"__call": "webapi.get", "token": song_token, "type": "song"}
        )
        if not payload:
            raise RuntimeError(f"Empty song metadata for token {song_token}.")

        first_key = next(iter(payload))
        meta = payload[first_key] if isinstance(payload[first_key], dict) else payload

        raw_artists = unescape(str(meta.get("primary_artists") or "Unknown Artist"))
        raw_album = unescape(str(meta.get("album") or "Singles"))
        raw_title = unescape(str(meta.get("song") or f"track_{pos}"))
        year = sanitize_filename(str(meta.get("year") or ""))

        if playlist_folder:
            folder_name = sanitize_filename(playlist_folder)
        else:
            folder_artist = (
                sanitize_filename(album_artist)
                if album_artist
                else (
                    "Various Artists"
                    if raw_artists.count(",") >= 2
                    else sanitize_filename(raw_artists)
                )
            )
            folder_name = sanitize_filename(
                f"{folder_artist} - {sanitize_filename(raw_album)} [{year}]"
            )

        folder_path = self.output_dir / folder_name
        folder_path.mkdir(parents=True, exist_ok=True)

        safe_title = sanitize_filename(raw_title)
        song_filename = f"{pos:02d}. {safe_title}.mp3"
        song_path = folder_path / song_filename
        temp_m4a = folder_path / f".{pos:02d}. {safe_title}.m4a"
        cover_path = folder_path / "cover.jpg"

        print(f"\nTrack: {raw_title} — {raw_artists} ({year})")

        image_url = str(meta.get("image") or "")
        if image_url and (not cover_path.exists() or playlist_folder):
            high_res_cover = image_url.replace("150x150", "500x500").replace(
                "150", "500"
            )
            try:
                self._download_file(high_res_cover, cover_path)
            except Exception:
                cover_path = None

        if song_path.exists():
            print(f"Skipping (already exists): {song_filename}")
            return

        encrypted_url = meta.get("encrypted_media_url")
        if not encrypted_url:
            print("Track unavailable (missing encrypted_media_url).")
            return

        print(f"Downloading stream for: {song_filename}")
        cdn_url = self.get_cdn_url(str(encrypted_url))
        self._download_file(cdn_url, temp_m4a)

        print(f"Transcoding to MP3 ({self.bitrate})...")
        self.transcode_to_mp3(temp_m4a, song_path)

        print("Tagging ID3 metadata...")
        self.tag_track(meta, song_path, cover_path, album_artist, pos, total)
        print("Done.")

    def process_album(self, album_token: str) -> None:
        album = self._get_json(
            {"__call": "webapi.get", "token": album_token, "type": "album"}
        )
        title = unescape(str(album.get("title") or "Album"))
        artist = unescape(str(album.get("primary_artists") or ""))
        songs = album.get("songs") or []

        print(f"\nAlbum: {title} — {artist} ({len(songs)} tracks)")
        for idx, song in enumerate(songs, start=1):
            perma_url = str(song.get("perma_url") or "")
            match = ALBUM_SONG_RE.search(perma_url)
            if not match:
                continue
            try:
                self.process_track(match.group(2), artist, idx, len(songs))
            except Exception as exc:
                print(f"[FAIL] Track {idx}: {exc}", file=sys.stderr)

    def process_playlist(self, playlist_token: str) -> None:
        playlist = self._get_json(
            {
                "__call": "webapi.get",
                "token": playlist_token,
                "type": "playlist",
                "_format": "json",
                "n": 1000,
            }
        )
        name = unescape(str(playlist.get("listname") or "Playlist"))
        songs = playlist.get("songs") or []
        folder = f"Playlist - {name}"

        print(f"\nPlaylist: {name} ({len(songs)} tracks)")
        for idx, song in enumerate(songs, start=1):
            perma_url = str(song.get("perma_url") or "")
            match = ALBUM_SONG_RE.search(perma_url)
            if not match:
                continue
            try:
                self.process_track(
                    match.group(2),
                    album_artist=None,
                    pos=idx,
                    total=len(songs),
                    playlist_folder=folder,
                )
            except Exception as exc:
                print(f"[FAIL] Track {idx}: {exc}", file=sys.stderr)

    def process_url(self, url: str) -> None:
        album_or_song = ALBUM_SONG_RE.search(url)
        if album_or_song:
            kind, token = album_or_song.groups()
            if kind == "song":
                self.process_track(token)
            else:
                self.process_album(token)
            return

        playlist_match = PLAYLIST_RE.search(url)
        if playlist_match:
            self.process_playlist(playlist_match.group(2))
            return

        raise ValueError(f"Unsupported JioSaavn URL: {url}")


def load_targets(source: str) -> list[str]:
    path = Path(source)
    if path.is_file():
        return [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
    return [source.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="JioSaavn downloader for song, album, or playlist URLs (or a .txt list) outputting MP3."
    )
    parser.add_argument("source", help="JioSaavn URL or path to a .txt file of URLs")
    parser.add_argument("-o", "--out", type=Path, default=Path("Downloads"), help="Output root")
    parser.add_argument("-b", "--bitrate", default="320k", help="MP3 bitrate (e.g. 192k, 256k, 320k)")
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout in seconds")
    parser.add_argument("--no-clear", action="store_true", help="Do not clear console")
    args = parser.parse_args()

    if not args.no_clear:
        clear_console()
    print(LOGO)

    targets = load_targets(args.source)
    downloader = JioSaavnDownloader(
        output_dir=args.out, bitrate=args.bitrate, timeout=args.timeout
    )

    failures = 0
    for url in targets:
        try:
            downloader.process_url(url)
        except Exception as exc:
            failures += 1
            print(f"[FAIL] {url} -> {exc}", file=sys.stderr)

    return 1 if failures == len(targets) and targets else 0


if __name__ == "__main__":
    raise SystemExit(main())
