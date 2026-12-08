import asyncio
import logging
import random
import time
from collections import defaultdict, deque
from typing import Optional

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from pytgcalls import PyTgCalls
from pytgcalls.types import AudioQuality, MediaStream

from config import AUTO_LEAVE_MINUTES, DEFAULT_QUALITY_NAME, VIDEO_QUALITY_MAP
from core.media import Track, cleanup_file, extract_yt_dlp, format_seconds

logger = logging.getLogger("tg-music-bot.player")

queues: dict[int, deque[Track]] = defaultdict(deque)
current_tracks: dict[int, Track] = {}
loop_modes: dict[int, str] = defaultdict(lambda: "off")  # off | one | all
chat_qualities: dict[int, str] = defaultdict(lambda: DEFAULT_QUALITY_NAME)
chat_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
idle_tasks: dict[int, asyncio.Task] = {}
START_TIME = time.time()


def get_control_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    loop_label = {"off": "🔁 Loop: Off", "one": "🔂 Loop: One", "all": "🔁 Loop: All"}[
        loop_modes[chat_id]
    ]
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("⏸ Pause", callback_data="ctrl:pause"),
                InlineKeyboardButton("▶️ Resume", callback_data="ctrl:resume"),
                InlineKeyboardButton("⏭ Skip", callback_data="ctrl:skip"),
            ],
            [
                InlineKeyboardButton(loop_label, callback_data="ctrl:loop"),
                InlineKeyboardButton("🔇 Mute", callback_data="ctrl:mute"),
                InlineKeyboardButton("⏹ Stop", callback_data="ctrl:stop"),
            ],
        ]
    )


def build_media_stream(chat_id: int, track: Track) -> MediaStream:
    params: list[str] = []
    if track.start_sec > 0:
        params.append(f"-ss {track.start_sec}")

    af_filters: list[str] = []
    if track.volume != 100:
        af_filters.append(f"volume={track.volume / 100:.2f}")
    if track.speed != 1.0:
        af_filters.append(f"atempo={track.speed:.2f}")
    if af_filters:
        params.append(f"-af {','.join(af_filters)}")

    ffmpeg_params = " ".join(params) if params else None
    quality = VIDEO_QUALITY_MAP.get(chat_qualities[chat_id], VIDEO_QUALITY_MAP["480p"])

    if track.is_video:
        return MediaStream(
            track.source,
            audio_parameters=AudioQuality.HIGH,
            video_parameters=quality,
            ffmpeg_parameters=ffmpeg_params,
        )
    return MediaStream(
        track.source,
        audio_parameters=AudioQuality.HIGH,
        video_flags=MediaStream.Flags.IGNORE,
        ffmpeg_parameters=ffmpeg_params,
    )


def cancel_idle_timer(chat_id: int) -> None:
    task = idle_tasks.pop(chat_id, None)
    if task and not task.done():
        task.cancel()


def schedule_idle_leave(call_py: PyTgCalls, bot, chat_id: int) -> None:
    cancel_idle_timer(chat_id)
    if AUTO_LEAVE_MINUTES <= 0:
        return

    async def _auto_leave() -> None:
        try:
            await asyncio.sleep(AUTO_LEAVE_MINUTES * 60)
            if chat_id not in current_tracks and not queues[chat_id]:
                try:
                    await call_py.leave_call(chat_id)
                    await bot.send_message(
                        chat_id,
                        f"Left voice chat after {AUTO_LEAVE_MINUTES} minutes of inactivity.",
                    )
                except Exception:
                    pass
        except asyncio.CancelledError:
            pass

    idle_tasks[chat_id] = asyncio.create_task(_auto_leave())


async def resolve_if_lazy(track: Track) -> Track:
    """Resolve playlist lazy YouTube URL right before playing to save memory & avoid expired URLs."""
    if not track.is_local and track.webpage_url and track.source == track.webpage_url:
        if "youtube.com" in track.source or "youtu.be" in track.source:
            resolved = await extract_yt_dlp(track.source, track.is_video)
            resolved.start_sec = track.start_sec
            resolved.requested_by = track.requested_by
            resolved.speed = track.speed
            resolved.volume = track.volume
            return resolved
    return track


async def play_track(call_py: PyTgCalls, chat_id: int, track: Track) -> Track:
    cancel_idle_timer(chat_id)
    track = await resolve_if_lazy(track)
    current_tracks[chat_id] = track
    await call_py.play(chat_id, build_media_stream(chat_id, track))
    return track


def friendly_error(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if "noactivegroupcall" in low or "groupcall_invalid" in low or "group call" in low:
        return "No active voice chat found. Start a voice chat in this group first."
    if "not a participant" in low or "peer_id_invalid" in low or "channel_private" in low:
        return "Assistant account is not in this group. Add your 2nd account to the group first."
    if "floodwait" in low or "flood_wait" in low:
        return f"Telegram rate limit hit ({msg}). Please wait a moment and try again."
    if "sign in to confirm" in low or "bot" in low and "cookies" in low:
        return "YouTube blocked this cloud IP. Add YT_COOKIES in Render env vars or reply to a Telegram video."
    return msg


async def play_next(call_py: PyTgCalls, bot, chat_id: int) -> Optional[Track]:
    async with chat_locks[chat_id]:
        prev = current_tracks.pop(chat_id, None)
        mode = loop_modes[chat_id]

        if prev:
            if mode == "one":
                prev.start_sec = 0
                try:
                    return await play_track(call_py, chat_id, prev)
                except Exception as exc:
                    logger.warning("Loop-one failed for %s: %s", prev.title, exc)
                    if prev.is_local:
                        cleanup_file(prev.source)
            elif mode == "all":
                prev.start_sec = 0
                queues[chat_id].append(prev)
            elif prev.is_local:
                cleanup_file(prev.source)

        while queues[chat_id]:
            next_track = queues[chat_id].popleft()
            try:
                return await play_track(call_py, chat_id, next_track)
            except Exception as exc:
                logger.warning("Skipping failed track %s: %s", next_track.title, exc)
                if next_track.is_local:
                    cleanup_file(next_track.source)
                try:
                    await bot.send_message(
                        chat_id,
                        f"Skipped **{next_track.title}** (`{friendly_error(exc)}`)",
                    )
                except Exception:
                    pass

        schedule_idle_leave(call_py, bot, chat_id)
        return None


def shuffle_queue(chat_id: int) -> int:
    items = list(queues[chat_id])
    random.shuffle(items)
    queues[chat_id] = deque(items)
    return len(items)


def format_now_playing(chat_id: int, track: Track) -> str:
    mode = "🎬 Video" if track.is_video else "🎵 Audio"
    start_note = f" (from `{format_seconds(track.start_sec)}`)" if track.start_sec else ""
    dur = format_seconds(track.duration)
    return (
        f"**Now Playing ({mode})**\n"
        f"**Title:** {track.title}\n"
        f"**Duration:** `{dur}`{start_note}\n"
        f"**Quality:** `{chat_qualities[chat_id]}` | **Speed:** `{track.speed}x` | **Vol:** `{track.volume}%`\n"
        f"**Requested by:** {track.requested_by}"
    )
