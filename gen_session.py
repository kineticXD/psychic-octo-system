import asyncio
from pyrogram import Client


async def main() -> None:
    api_id = int(input("Enter API_ID: ").strip())
    api_hash = input("Enter API_HASH: ").strip()
    async with Client("gen_session", api_id=api_id, api_hash=api_hash, in_memory=True) as app:
        session_str = await app.export_session_string()
        print("\nYour SESSION_STRING (keep it secret!):\n")
        print(session_str)


if __name__ == "__main__":
    asyncio.run(main())
