import asyncio
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yt_dlp
from pyrogram import Client
from pyrogram.types import Message

from config import COOKIES_PATH, DOWNLOAD_DIR, MAX_FILE_SIZE_MB, MAX_PLAYLIST_ITEMS


@dataclass
class Track:
    title: str
    source: str
    is_video: bool
    is_local: bool
    start_sec: int = 0
    requested_by: str = "User"
    duration: Optional[int] = None
    webpage_url: Optional[str] = None
    speed: float = 1.0
    volume: int = 100


def parse_timestamp(token: str) -> Optional[int]:
    """Parse '90', '45:10', '1:23:45', or '1h20m30s' into seconds."""
    token = token.strip().lower()
    if re.fullmatch(r"\d+", token):
        return int(token)
    if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", token):
        parts = [int(p) for p in token.split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    hm_match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", token)
    if hm_match and any(hm_match.groups()):
        h = int(hm_match.group(1) or 0)
        m = int(hm_match.group(2) or 0)
        s = int(hm_match.group(3) or 0)
        return h * 3600 + m * 60 + s
    return None


def format_seconds(seconds: Optional[int]) -> str:
    if seconds is None:
        return "Live"
    h, rem = divmod(max(0, int(seconds)), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def cleanup_file(path_str: str) -> None:
    try:
        p = Path(path_str)
        if p.exists() and p.is_file() and str(p).startswith(str(DOWNLOAD_DIR)):
            p.unlink()
    except Exception:
        pass


def purge_all_downloads() -> int:
    removed = 0
    for item in DOWNLOAD_DIR.glob("*"):
        if item.is_file():
            try:
                item.unlink()
                removed += 1
            except Exception:
                pass
    return removed


def is_direct_stream_url(text: str) -> bool:
    return bool(re.match(r"^https?://.+\.(mp4|mkv|webm|mp3|aac|m3u8)(\?.*)?$", text.strip(), re.I))


def _extract_sync(query: str, is_video: bool) -> Track:
    if is_direct_stream_url(query):
        return Track(
            title=query.split("/")[-1].split("?")[0] or "Direct Stream",
            source=query.strip(),
            is_video=is_video,
            is_local=False,
            webpage_url=query.strip(),
        )

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "default_search": "ytsearch1",
        "extractor_args": {"youtube": {"player_client": ["android_vr", "web_embedded", "web"]}},
        **({"cookiefile": str(COOKIES_PATH)} if COOKIES_PATH.exists() else {}),
        "format": (
            "best[height<=480][ext=mp4]/best[height<=720]/best"
            if is_video
            else "bestaudio/best"
        ),
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query, download=False)
            if "entries" in info:
                info = info["entries"][0]
    except Exception:
        # Fallback to SoundCloud for audio text searches if YouTube blocks cloud IP
        if not is_video and not query.startswith("http"):
            sc_opts = {**ydl_opts, "default_search": "scsearch1"}
            with yt_dlp.YoutubeDL(sc_opts) as ydl:
                info = ydl.extract_info(query, download=False)
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                else:
                    raise
        else:
            raise
    return Track(
        title=info.get("title", "Unknown Title"),
        source=info["url"],
        is_video=is_video,
        is_local=False,
        duration=info.get("duration"),
        webpage_url=info.get("webpage_url"),
    )


async def extract_yt_dlp(query: str, is_video: bool) -> Track:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _extract_sync, query, is_video)


def _search_sync(query: str, limit: int = 5) -> list[dict]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "default_search": f"ytsearch{limit}",
        **({"cookiefile": str(COOKIES_PATH)} if COOKIES_PATH.exists() else {}),
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(query, download=False)
        entries = info.get("entries", [])
        results = []
        for entry in entries[:limit]:
            results.append({
                "title": entry.get("title", "Unknown"),
                "url": entry.get("url") or f"https://www.youtube.com/watch?v={entry.get('id')}",
                "duration": entry.get("duration"),
            })
        return results


async def search_youtube(query: str, limit: int = 5) -> list[dict]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _search_sync, query, limit)


def _playlist_sync(url: str, is_video: bool) -> list[Track]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "playlistend": MAX_PLAYLIST_ITEMS,
        **({"cookiefile": str(COOKIES_PATH)} if COOKIES_PATH.exists() else {}),
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        entries = info.get("entries", [])
        tracks = []
        for entry in entries[:MAX_PLAYLIST_ITEMS]:
            vid_url = entry.get("url") or f"https://www.youtube.com/watch?v={entry.get('id')}"
            tracks.append(
                Track(
                    title=entry.get("title", "Playlist Item"),
                    source=vid_url,
                    is_video=is_video,
                    is_local=False,
                    duration=entry.get("duration"),
                    webpage_url=vid_url,
                )
            )
        return tracks


async def extract_playlist_entries(url: str, is_video: bool) -> list[Track]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _playlist_sync, url, is_video)


async def download_telegram_media(
    assistant: Client,
    reply_msg: Message,
    status_msg: Message,
) -> tuple[str, str, Optional[int]]:
    assistant_msg = await assistant.get_messages(reply_msg.chat.id, reply_msg.id)
    media = (
        assistant_msg.video
        or assistant_msg.document
        or assistant_msg.audio
        or assistant_msg.voice
        or assistant_msg.video_note
        or reply_msg.video
        or reply_msg.document
        or reply_msg.audio
        or reply_msg.voice
        or reply_msg.video_note
    )
    if not media:
        raise ValueError("Replied message has no playable audio or video.")

    file_size = getattr(media, "file_size", 0) or 0
    max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    if file_size > max_bytes:
        size_mb = file_size / (1024 * 1024)
        raise ValueError(
            f"File is {size_mb:.1f} MB, which exceeds the {MAX_FILE_SIZE_MB} MB limit."
        )

    title = getattr(media, "file_name", None) or getattr(media, "title", None) or "Telegram Media"
    duration = getattr(media, "duration", None)
    last_edit = [0.0]

    async def progress(current: int, total: int) -> None:
        now = time.monotonic()
        if now - last_edit[0] < 5:
            return
        last_edit[0] = now
        pct = (current / total * 100) if total else 0
        cur_mb = current / (1024 * 1024)
        tot_mb = total / (1024 * 1024)
        bar_len = 12
        filled = int(bar_len * pct // 100)
        bar = "█" * filled + "░" * (bar_len - filled)
        try:
            await status_msg.edit_text(
                f"Downloading **{title}**\n`[{bar}] {pct:.1f}%` ({cur_mb:.1f}/{tot_mb:.1f} MB)"
            )
        except Exception:
            pass

    target_name = f"{reply_msg.chat.id}_{reply_msg.id}_{int(time.time())}"
    target_path = DOWNLOAD_DIR / target_name
    try:
        file_path = await assistant.download_media(
            assistant_msg,
            file_name=str(target_path),
            progress=progress,
        )
        if not file_path:
            raise RuntimeError("Download failed.")
        return file_path, title, duration
    except Exception:
        for leftover in DOWNLOAD_DIR.glob(f"{target_name}*"):
            cleanup_file(str(leftover))
        raise
