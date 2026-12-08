from pyrogram import Client, filters as pyro_filters
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from pytgcalls import PyTgCalls

from core.media import (
    Track,
    download_telegram_media,
    extract_playlist_entries,
    extract_yt_dlp,
    format_seconds,
    parse_timestamp,
    search_youtube,
)
from core.player import (
    chat_locks,
    current_tracks,
    format_now_playing,
    friendly_error,
    get_control_keyboard,
    play_track,
    queues,
)

# chat_id -> list of search result dicts
search_cache: dict[int, list[dict]] = {}


def register_play_handlers(bot: Client, assistant: Client, call_py: PyTgCalls) -> None:
    async def _handle_play(message: Message, is_video: bool, force: bool = False) -> None:
        chat_id = message.chat.id
        args = message.text.split(maxsplit=1)[1].strip() if len(message.command) > 1 else ""
        start_sec = 0

        if args:
            first_token, *rest = args.split(maxsplit=1)
            parsed = parse_timestamp(first_token)
            if parsed is not None:
                start_sec = parsed
                args = rest[0].strip() if rest else ""

        if not args and not message.reply_to_message:
            cmd = "/vplay" if is_video else "/play"
            await message.reply_text(
                f"Reply to a video/audio file or provide a name/URL.\nExample: `{cmd} 45:30`"
            )
            return

        status = await message.reply_text("Processing...")
        try:
            if message.reply_to_message and not args:
                file_path, title, duration = await download_telegram_media(
                    assistant, message.reply_to_message, status
                )
                track = Track(
                    title=title,
                    source=file_path,
                    is_video=is_video,
                    is_local=True,
                    start_sec=start_sec,
                    requested_by=message.from_user.mention if message.from_user else "User",
                    duration=duration,
                )
            else:
                await status.edit_text(f"Searching `{args}`...")
                track = await extract_yt_dlp(args, is_video)
                track.start_sec = start_sec
                track.requested_by = message.from_user.mention if message.from_user else "User"

            async with chat_locks[chat_id]:
                if chat_id in current_tracks and not force:
                    queues[chat_id].append(track)
                    pos = len(queues[chat_id])
                    await status.edit_text(
                        f"Queued (#{pos}): **{track.title}**"
                        + (f" (at `{format_seconds(start_sec)}`)" if start_sec else "")
                    )
                else:
                    if force and chat_id in current_tracks:
                        queues[chat_id].appendleft(current_tracks[chat_id])
                    played = await play_track(call_py, chat_id, track)
                    await status.edit_text(
                        format_now_playing(chat_id, played),
                        reply_markup=get_control_keyboard(chat_id),
                    )
        except Exception as exc:
            await status.edit_text(f"Error: {friendly_error(exc)}")

    @bot.on_message(pyro_filters.command("play") & pyro_filters.group)
    async def cmd_play(_, message: Message) -> None:
        await _handle_play(message, is_video=False, force=False)

    @bot.on_message(pyro_filters.command("vplay") & pyro_filters.group)
    async def cmd_vplay(_, message: Message) -> None:
        await _handle_play(message, is_video=True, force=False)

    @bot.on_message(pyro_filters.command("playforce") & pyro_filters.group)
    async def cmd_playforce(_, message: Message) -> None:
        await _handle_play(message, is_video=False, force=True)

    @bot.on_message(pyro_filters.command("vplayforce") & pyro_filters.group)
    async def cmd_vplayforce(_, message: Message) -> None:
        await _handle_play(message, is_video=True, force=True)

    @bot.on_message(pyro_filters.command("playlist") & pyro_filters.group)
    async def cmd_playlist(_, message: Message) -> None:
        if len(message.command) < 2:
            await message.reply_text("Usage: `/playlist <youtube_playlist_url>`")
            return
        url = message.command[1].strip()
        is_video = "video" in message.text.lower()
        status = await message.reply_text("Fetching playlist...")
        try:
            tracks = await extract_playlist_entries(url, is_video=is_video)
            if not tracks:
                await status.edit_text("No playable tracks found in playlist.")
                return
            requester = message.from_user.mention if message.from_user else "User"
            for t in tracks:
                t.requested_by = requester

            chat_id = message.chat.id
            async with chat_locks[chat_id]:
                if chat_id not in current_tracks:
                    first = tracks.pop(0)
                    queues[chat_id].extend(tracks)
                    played = await play_track(call_py, chat_id, first)
                    await status.edit_text(
                        f"Added {len(tracks) + 1} tracks from playlist.\n\n"
                        + format_now_playing(chat_id, played),
                        reply_markup=get_control_keyboard(chat_id),
                    )
                else:
                    queues[chat_id].extend(tracks)
                    await status.edit_text(f"Queued {len(tracks)} tracks from playlist.")
        except Exception as exc:
            await status.edit_text(f"Playlist error: `{exc}`")

    @bot.on_message(pyro_filters.command("radio") & pyro_filters.group)
    async def cmd_radio(_, message: Message) -> None:
        if len(message.command) < 2:
            await message.reply_text("Usage: `/radio <stream_url>`")
            return
        url = message.command[1].strip()
        chat_id = message.chat.id
        track = Track(
            title="Live Radio / Stream",
            source=url,
            is_video=False,
            is_local=False,
            requested_by=message.from_user.mention if message.from_user else "User",
            webpage_url=url,
        )
        async with chat_locks[chat_id]:
            played = await play_track(call_py, chat_id, track)
            await message.reply_text(
                format_now_playing(chat_id, played),
                reply_markup=get_control_keyboard(chat_id),
            )

    @bot.on_message(pyro_filters.command("search") & pyro_filters.group)
    async def cmd_search(_, message: Message) -> None:
        if len(message.command) < 2:
            await message.reply_text("Usage: `/search <song or movie name>`")
            return
        query = message.text.split(maxsplit=1)[1].strip()
        status = await message.reply_text(f"Searching `{query}`...")
        try:
            results = await search_youtube(query, limit=5)
            if not results:
                await status.edit_text("No results found.")
                return
            chat_id = message.chat.id
            search_cache[chat_id] = results
            lines = ["**Select a result to play:**"]
            buttons = []
            for idx, r in enumerate(results):
                dur = format_seconds(r.get("duration"))
                lines.append(f"{idx + 1}. **{r['title']}** (`{dur}`)")
                buttons.append(
                    [
                        InlineKeyboardButton(f"🎵 Audio #{idx + 1}", callback_data=f"pick:a:{idx}"),
                        InlineKeyboardButton(f"🎬 Video #{idx + 1}", callback_data=f"pick:v:{idx}"),
                    ]
                )
            await status.edit_text(
                "\n".join(lines),
                reply_markup=InlineKeyboardMarkup(buttons),
            )
        except Exception as exc:
            await status.edit_text(f"Search error: `{exc}`")

    @bot.on_callback_query(pyro_filters.regex(r"^pick:(a|v):(\d+)$"))
    async def cb_pick_search(_, cq: CallbackQuery) -> None:
        chat_id = cq.message.chat.id
        mode_flag, idx_str = cq.data.split(":")[1:]
        idx = int(idx_str)
        results = search_cache.get(chat_id, [])
        if idx >= len(results):
            await cq.answer("Search expired. Run /search again.", show_alert=True)
            return

        item = results[idx]
        is_video = mode_flag == "v"
        await cq.answer("Loading track...")
        await cq.message.edit_text(f"Loading **{item['title']}**...")
        try:
            track = await extract_yt_dlp(item["url"], is_video=is_video)
            track.requested_by = cq.from_user.mention if cq.from_user else "User"
            async with chat_locks[chat_id]:
                if chat_id in current_tracks:
                    queues[chat_id].append(track)
                    await cq.message.edit_text(
                        f"Queued (#{len(queues[chat_id])}): **{track.title}**"
                    )
                else:
                    played = await play_track(call_py, chat_id, track)
                    await cq.message.edit_text(
                        format_now_playing(chat_id, played),
                        reply_markup=get_control_keyboard(chat_id),
                    )
        except Exception as exc:
            await cq.message.edit_text(f"Error: {friendly_error(exc)}")
