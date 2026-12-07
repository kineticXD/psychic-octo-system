import time
import psutil
from pyrogram import Client, filters as pyro_filters
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from config import DOWNLOAD_DIR, SUDO_USERS, VIDEO_QUALITY_MAP
from core.media import format_seconds, purge_all_downloads
from core.permissions import admins_only, auth_users
from core.player import START_TIME, chat_qualities, current_tracks, queues

HELP_TEXTS = {
    "play": (
        "**Playback Commands**\n\n"
        "• `/play <song/url or reply>` — Play audio\n"
        "• `/vplay [time] [movie/url or reply]` — Play video/movie (under 600 MB) from timestamp\n"
        "• `/playforce` / `/vplayforce` — Interrupt current track and play immediately\n"
        "• `/playlist <url>` — Queue up to 15 items from a YouTube playlist\n"
        "• `/search <query>` — Interactive top-5 search picker\n"
        "• `/radio <stream_url>` — Play live radio / HLS stream"
    ),
    "ctrl": (
        "**Controls & Effects**\n\n"
        "• `/seek <time>` — Jump to `90`, `45:10`, `1:23:45`, or `1h20m`\n"
        "• `/speed <0.5-2.0>` — Change playback speed\n"
        "• `/volume <1-200>` — Adjust stream volume\n"
        "• `/pause` / `/resume` / `/mute` / `/unmute`\n"
        "• `/skip` / `/stop` / `/now` / `/queue`\n"
        "• `/loop <off|one|all>` / `/shuffle` / `/remove <n>` / `/clear`"
    ),
    "admin": (
        "**Admin & System**\n\n"
        "• `/auth` / `/unauth` — Grant or revoke DJ permissions (reply or user ID)\n"
        "• `/authlist` — List authorized DJs in this group\n"
        "• `/quality <360p|480p|720p|1080p>` — Set group video quality\n"
        "• `/ping` — Latency & Render RAM/CPU check\n"
        "• `/stats` — Uptime, active chats, and temp disk usage\n"
        "• `/cleanup` — Purge downloaded temp files (Sudo only)"
    ),
}

HELP_KEYBOARD = InlineKeyboardMarkup(
    [
        [
            InlineKeyboardButton("🎵 Playback", callback_data="help:play"),
            InlineKeyboardButton("🎛 Controls", callback_data="help:ctrl"),
            InlineKeyboardButton("🛡 Admin", callback_data="help:admin"),
        ]
    ]
)


def register_admin_handlers(bot: Client) -> None:
    @bot.on_message(pyro_filters.command(["start", "help"]))
    async def cmd_help(_, message: Message) -> None:
        await message.reply_text(
            "**Telegram Music & Movie Bot Pro**\nChoose a category below:",
            reply_markup=HELP_KEYBOARD,
        )

    @bot.on_callback_query(pyro_filters.regex(r"^help:(play|ctrl|admin)$"))
    async def cb_help(_, cq: CallbackQuery) -> None:
        section = cq.data.split(":")[1]
        await cq.answer()
        await cq.message.edit_text(HELP_TEXTS[section], reply_markup=HELP_KEYBOARD)

    @bot.on_message(pyro_filters.command("auth") & pyro_filters.group)
    @admins_only
    async def cmd_auth(_, message: Message) -> None:
        target_id = None
        if message.reply_to_message and message.reply_to_message.from_user:
            target_id = message.reply_to_message.from_user.id
        elif len(message.command) > 1 and message.command[1].isdigit():
            target_id = int(message.command[1])
        if not target_id:
            await message.reply_text("Reply to a user or pass their user ID: `/auth 123456`")
            return
        auth_users[message.chat.id].add(target_id)
        await message.reply_text(f"Authorized user `{target_id}` as DJ.")

    @bot.on_message(pyro_filters.command("unauth") & pyro_filters.group)
    @admins_only
    async def cmd_unauth(_, message: Message) -> None:
        target_id = None
        if message.reply_to_message and message.reply_to_message.from_user:
            target_id = message.reply_to_message.from_user.id
        elif len(message.command) > 1 and message.command[1].isdigit():
            target_id = int(message.command[1])
        if not target_id:
            await message.reply_text("Reply to a user or pass their user ID: `/unauth 123456`")
            return
        auth_users[message.chat.id].discard(target_id)
        await message.reply_text(f"Removed DJ authorization for `{target_id}`.")

    @bot.on_message(pyro_filters.command("authlist") & pyro_filters.group)
    async def cmd_authlist(_, message: Message) -> None:
        users = auth_users[message.chat.id]
        if not users:
            await message.reply_text("No extra DJs authorized in this group.")
            return
        await message.reply_text("**Authorized DJs:**\n" + "\n".join(f"• `{u}`" for u in users))

    @bot.on_message(pyro_filters.command("quality") & pyro_filters.group)
    @admins_only
    async def cmd_quality(_, message: Message) -> None:
        if len(message.command) < 2 or message.command[1].lower() not in VIDEO_QUALITY_MAP:
            await message.reply_text("Usage: `/quality 360p | 480p | 720p | 1080p`")
            return
        q = message.command[1].lower()
        chat_qualities[message.chat.id] = q
        await message.reply_text(f"Video quality for this group set to `{q}` (applies on next track/seek).")

    @bot.on_message(pyro_filters.command("ping"))
    async def cmd_ping(_, message: Message) -> None:
        t0 = time.monotonic()
        msg = await message.reply_text("Pinging...")
        ms = (time.monotonic() - t0) * 1000
        mem = psutil.virtual_memory()
        await msg.edit_text(
            f"**Pong!** `{ms:.0f} ms`\n"
            f"**RAM:** `{mem.used / (1024**2):.0f} / {mem.total / (1024**2):.0f} MB` (`{mem.percent}%`)"
        )

    @bot.on_message(pyro_filters.command("stats"))
    async def cmd_stats(_, message: Message) -> None:
        uptime = format_seconds(int(time.time() - START_TIME))
        disk_mb = sum(f.stat().st_size for f in DOWNLOAD_DIR.glob("*") if f.is_file()) / (1024 * 1024)
        total_q = sum(len(q) for q in queues.values())
        await message.reply_text(
            f"**Bot Stats**\n"
            f"• **Uptime:** `{uptime}`\n"
            f"• **Active Calls:** `{len(current_tracks)}`\n"
            f"• **Queued Tracks:** `{total_q}`\n"
            f"• **Temp Disk Used:** `{disk_mb:.1f} MB`"
        )

    @bot.on_message(pyro_filters.command("cleanup"))
    async def cmd_cleanup(_, message: Message) -> None:
        if message.from_user and message.from_user.id not in SUDO_USERS:
            await message.reply_text("Sudo users only.")
            return
        removed = purge_all_downloads()
        await message.reply_text(f"Purged `{removed}` temporary files.")
