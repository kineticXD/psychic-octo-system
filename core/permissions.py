from collections import defaultdict
from functools import wraps
from pyrogram.enums import ChatMemberStatus
from pyrogram.types import Message

from config import SUDO_USERS

# chat_id -> set of authorized DJ user_ids
auth_users: dict[int, set[int]] = defaultdict(set)


async def is_authorized(client, chat_id: int, user_id: int) -> bool:
    if user_id in SUDO_USERS:
        return True
    if user_id in auth_users[chat_id]:
        return True
    try:
        member = await client.get_chat_member(chat_id, user_id)
        return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)
    except Exception:
        return False


def admins_only(func):
    @wraps(func)
    async def wrapper(client, message: Message, *args, **kwargs):
        if not message.from_user:
            return
        if await is_authorized(client, message.chat.id, message.from_user.id):
            return await func(client, message, *args, **kwargs)
        await message.reply_text("Only group admins or authorized DJs can use this command.")

    return wrapper
