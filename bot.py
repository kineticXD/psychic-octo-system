import asyncio
import logging

from aiohttp import web
from pyrogram import Client
from pyrogram.types import Message
from pytgcalls import PyTgCalls, filters as tg_filters

from config import API_HASH, API_ID, BOT_TOKEN, PORT, SESSION_STRING
from core.media import purge_all_downloads
from core.player import format_now_playing, get_control_keyboard, play_next
from handlers.admin import register_admin_handlers
from handlers.controls import register_control_handlers
from handlers.play import register_play_handlers

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("tg-music-bot")

bot = Client(
    "music_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    workdir="/tmp",
)

assistant = Client(
    "assistant",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=SESSION_STRING,
    in_memory=True,
)

call_py = PyTgCalls(assistant)


@bot.on_message(group=-1)
async def log_incoming(_, message: Message) -> None:
    logger.info(
        "Incoming message | chat=%s | user=%s | text=%r",
        message.chat.id,
        message.from_user.id if message.from_user else None,
        message.text or message.caption,
    )


register_play_handlers(bot, assistant, call_py)
register_control_handlers(bot, call_py)
register_admin_handlers(bot)


@call_py.on_update(tg_filters.stream_end())
async def on_stream_end(_, update) -> None:
    chat_id = update.chat_id
    next_track = await play_next(call_py, bot, chat_id)
    if next_track:
        try:
            await bot.send_message(
                chat_id,
                format_now_playing(chat_id, next_track),
                reply_markup=get_control_keyboard(chat_id),
            )
        except Exception:
            pass


async def health_handler(_: web.Request) -> web.Response:
    me = getattr(bot, "me", None)
    username = f"@{me.username}" if me and me.username else "starting"
    return web.Response(text=f"OK | bot={username}")


async def start_web_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", health_handler)
    app.router.add_get("/health", health_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info("Health server listening on port %s", PORT)
    return runner


async def main() -> None:
    purge_all_downloads()
    runner = await start_web_server()
    await bot.start()
    me = await bot.get_me()
    logger.info("Bot logged in as @%s (id=%s)", me.username, me.id)
    await assistant.start()
    await call_py.start()
    logger.info("Bot, assistant, and PyTgCalls started.")
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await assistant.stop()
        await bot.stop()


if __name__ == "__main__":
    asyncio.run(main())
