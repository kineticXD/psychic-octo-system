from pyrogram import Client, filters as pyro_filters
from pyrogram.types import CallbackQuery, Message
from pytgcalls import PyTgCalls

from core.media import cleanup_file, format_seconds, parse_timestamp
from core.permissions import admins_only, is_authorized
from core.player import (
    build_media_stream,
    cancel_idle_timer,
    chat_locks,
    current_tracks,
    format_now_playing,
    get_control_keyboard,
    loop_modes,
    play_next,
    queues,
    shuffle_queue,
)


def register_control_handlers(bot: Client, call_py: PyTgCalls) -> None:
    @bot.on_message(pyro_filters.command("seek") & pyro_filters.group)
    @admins_only
    async def cmd_seek(_, message: Message) -> None:
        chat_id = message.chat.id
        if chat_id not in current_tracks:
            await message.reply_text("Nothing is playing right now.")
            return
        if len(message.command) < 2:
            await message.reply_text("Usage: `/seek 1:23:45` or `/seek 90`")
            return
        target_sec = parse_timestamp(message.command[1])
        if target_sec is None:
            await message.reply_text("Invalid time. Use `90`, `45:10`, or `1:23:45`.")
            return

        track = current_tracks[chat_id]
        track.start_sec = target_sec
        await call_py.play(chat_id, build_media_stream(chat_id, track))
        await message.reply_text(f"Seeked **{track.title}** to `{format_seconds(target_sec)}`.")

    @bot.on_message(pyro_filters.command("speed") & pyro_filters.group)
    @admins_only
    async def cmd_speed(_, message: Message) -> None:
        chat_id = message.chat.id
        if chat_id not in current_tracks:
            await message.reply_text("Nothing is playing right now.")
            return
        if len(message.command) < 2:
            await message.reply_text("Usage: `/speed 1.25` (range: `0.5` to `2.0`)")
            return
        try:
            spd = float(message.command[1])
            if not (0.5 <= spd <= 2.0):
                raise ValueError
        except ValueError:
            await message.reply_text("Speed must be between `0.5` and `2.0`.")
            return

        track = current_tracks[chat_id]
        track.speed = spd
        await call_py.play(chat_id, build_media_stream(chat_id, track))
        await message.reply_text(f"Playback speed set to `{spd}x`.")

    @bot.on_message(pyro_filters.command("volume") & pyro_filters.group)
    @admins_only
    async def cmd_volume(_, message: Message) -> None:
        chat_id = message.chat.id
        if chat_id not in current_tracks:
            await message.reply_text("Nothing is playing right now.")
            return
        if len(message.command) < 2:
            await message.reply_text("Usage: `/volume 120` (range: `1` to `200`)")
            return
        try:
            vol = int(message.command[1])
            if not (1 <= vol <= 200):
                raise ValueError
        except ValueError:
            await message.reply_text("Volume must be between `1` and `200`.")
            return

        track = current_tracks[chat_id]
        track.volume = vol
        await call_py.play(chat_id, build_media_stream(chat_id, track))
        await message.reply_text(f"Volume set to `{vol}%`.")

    @bot.on_message(pyro_filters.command("pause") & pyro_filters.group)
    @admins_only
    async def cmd_pause(_, message: Message) -> None:
        await call_py.pause(message.chat.id)
        await message.reply_text("Paused.")

    @bot.on_message(pyro_filters.command("resume") & pyro_filters.group)
    @admins_only
    async def cmd_resume(_, message: Message) -> None:
        await call_py.resume(message.chat.id)
        await message.reply_text("Resumed.")

    @bot.on_message(pyro_filters.command("mute") & pyro_filters.group)
    @admins_only
    async def cmd_mute(_, message: Message) -> None:
        await call_py.mute(message.chat.id)
        await message.reply_text("Muted.")

    @bot.on_message(pyro_filters.command("unmute") & pyro_filters.group)
    @admins_only
    async def cmd_unmute(_, message: Message) -> None:
        await call_py.unmute(message.chat.id)
        await message.reply_text("Unmuted.")

    @bot.on_message(pyro_filters.command("skip") & pyro_filters.group)
    @admins_only
    async def cmd_skip(_, message: Message) -> None:
        chat_id = message.chat.id
        next_track = await play_next(call_py, bot, chat_id)
        if next_track:
            await message.reply_text(
                format_now_playing(chat_id, next_track),
                reply_markup=get_control_keyboard(chat_id),
            )
        else:
            await message.reply_text("Queue is empty.")

    @bot.on_message(pyro_filters.command("stop") & pyro_filters.group)
    @admins_only
    async def cmd_stop(_, message: Message) -> None:
        chat_id = message.chat.id
        async with chat_locks[chat_id]:
            cancel_idle_timer(chat_id)
            cur = current_tracks.pop(chat_id, None)
            if cur and cur.is_local:
                cleanup_file(cur.source)
            while queues[chat_id]:
                item = queues[chat_id].popleft()
                if item.is_local:
                    cleanup_file(item.source)
            loop_modes[chat_id] = "off"
            try:
                await call_py.leave_call(chat_id)
            except Exception:
                pass
        await message.reply_text("Stopped playback, cleared queue, and left voice chat.")

    @bot.on_message(pyro_filters.command("loop") & pyro_filters.group)
    @admins_only
    async def cmd_loop(_, message: Message) -> None:
        chat_id = message.chat.id
        if len(message.command) < 2 or message.command[1].lower() not in ("off", "one", "all"):
            await message.reply_text("Usage: `/loop off`, `/loop one`, or `/loop all`")
            return
        loop_modes[chat_id] = message.command[1].lower()
        await message.reply_text(f"Loop mode set to `{loop_modes[chat_id]}`.")

    @bot.on_message(pyro_filters.command("shuffle") & pyro_filters.group)
    @admins_only
    async def cmd_shuffle(_, message: Message) -> None:
        count = shuffle_queue(message.chat.id)
        await message.reply_text(f"Shuffled {count} queued tracks.")

    @bot.on_message(pyro_filters.command("remove") & pyro_filters.group)
    @admins_only
    async def cmd_remove(_, message: Message) -> None:
        chat_id = message.chat.id
        if len(message.command) < 2 or not message.command[1].isdigit():
            await message.reply_text("Usage: `/remove <queue_number>`")
            return
        idx = int(message.command[1]) - 1
        q = list(queues[chat_id])
        if idx < 0 or idx >= len(q):
            await message.reply_text("Invalid queue position.")
            return
        removed = q.pop(idx)
        if removed.is_local:
            cleanup_file(removed.source)
        queues[chat_id].clear()
        queues[chat_id].extend(q)
        await message.reply_text(f"Removed **{removed.title}** from queue.")

    @bot.on_message(pyro_filters.command("clear") & pyro_filters.group)
    @admins_only
    async def cmd_clear(_, message: Message) -> None:
        chat_id = message.chat.id
        while queues[chat_id]:
            item = queues[chat_id].popleft()
            if item.is_local:
                cleanup_file(item.source)
        await message.reply_text("Cleared upcoming queue.")

    @bot.on_message(pyro_filters.command(["now", "np"]) & pyro_filters.group)
    async def cmd_now(_, message: Message) -> None:
        chat_id = message.chat.id
        cur = current_tracks.get(chat_id)
        if not cur:
            await message.reply_text("Nothing is playing right now.")
            return
        await message.reply_text(
            format_now_playing(chat_id, cur),
            reply_markup=get_control_keyboard(chat_id),
        )

    @bot.on_message(pyro_filters.command("queue") & pyro_filters.group)
    async def cmd_queue(_, message: Message) -> None:
        chat_id = message.chat.id
        cur = current_tracks.get(chat_id)
        if not cur and not queues[chat_id]:
            await message.reply_text("Queue is empty.")
            return
        lines = [f"**Loop:** `{loop_modes[chat_id]}`"]
        if cur:
            lines.append(f"**Now:** {cur.title} (`{format_seconds(cur.duration)}`)")
        for idx, t in enumerate(list(queues[chat_id])[:20], start=1):
            lines.append(f"{idx}. {t.title} (`{format_seconds(t.duration)}`)")
        if len(queues[chat_id]) > 20:
            lines.append(f"...and {len(queues[chat_id]) - 20} more.")
        await message.reply_text("\n".join(lines))

    @bot.on_callback_query(pyro_filters.regex(r"^ctrl:(pause|resume|skip|loop|mute|stop)$"))
    async def cb_controls(_, cq: CallbackQuery) -> None:
        chat_id = cq.message.chat.id
        if not await is_authorized(bot, chat_id, cq.from_user.id):
            await cq.answer("Admins or authorized DJs only.", show_alert=True)
            return

        action = cq.data.split(":")[1]
        if action == "pause":
            await call_py.pause(chat_id)
            await cq.answer("Paused")
        elif action == "resume":
            await call_py.resume(chat_id)
            await cq.answer("Resumed")
        elif action == "mute":
            await call_py.mute(chat_id)
            await cq.answer("Muted")
        elif action == "loop":
            order = ["off", "one", "all"]
            loop_modes[chat_id] = order[(order.index(loop_modes[chat_id]) + 1) % 3]
            await cq.answer(f"Loop: {loop_modes[chat_id]}")
            await cq.message.edit_reply_markup(get_control_keyboard(chat_id))
        elif action == "skip":
            next_track = await play_next(call_py, bot, chat_id)
            await cq.answer("Skipped")
            if next_track:
                await cq.message.edit_text(
                    format_now_playing(chat_id, next_track),
                    reply_markup=get_control_keyboard(chat_id),
                )
            else:
                await cq.message.edit_text("Queue finished.")
        elif action == "stop":
            async with chat_locks[chat_id]:
                cancel_idle_timer(chat_id)
                cur = current_tracks.pop(chat_id, None)
                if cur and cur.is_local:
                    cleanup_file(cur.source)
                while queues[chat_id]:
                    item = queues[chat_id].popleft()
                    if item.is_local:
                        cleanup_file(item.source)
                loop_modes[chat_id] = "off"
                try:
                    await call_py.leave_call(chat_id)
                except Exception:
                    pass
            await cq.answer("Stopped")
            await cq.message.edit_text("Playback stopped and queue cleared.")
