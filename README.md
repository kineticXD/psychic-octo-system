# Telegram Music & Movie Bot Pro

A modular, Render-Free-Tier-ready Telegram Group Voice & Video Chat bot built with **Pyrofork**, **PyTgCalls 3.0.1**, **yt-dlp**, **psutil**, and **aiohttp**.

## Features
- **Movie & Video Streaming (<600 MB)**: Reply to any Telegram video/document or pass a query/URL with `/vplay`.
- **Timestamp Start & Seek**: `/vplay 01:15:30`, `/vplay 45:10 movie name`, or `/seek 1:20:00`.
- **Force Play & Playlists**: `/playforce`, `/vplayforce`, `/playlist <url>` (up to 15 tracks), `/radio <stream_url>`.
- **Interactive Search & Controls**: `/search <query>` with 5 inline Audio/Video buttons + live inline player buttons (`Pause`, `Resume`, `Skip`, `Loop`, `Mute`, `Stop`).
- **Audio Effects & Quality**: `/speed <0.5-2.0>`, `/volume <1-200>`, `/quality <360p|480p|720p|1080p>`.
- **Queue Management**: `/loop <off|one|all>`, `/shuffle`, `/remove <n>`, `/clear`, `/now`, `/queue`.
- **Admin & System Tools**: `/auth`, `/unauth`, `/authlist`, `/ping` (RAM & latency), `/stats`, `/cleanup`, plus automatic idle voice-chat leave & temp file deletion.

## Setup & Render Deployment
1. Get `API_ID` & `API_HASH` from [my.telegram.org](https://my.telegram.org) and `BOT_TOKEN` from [@BotFather](https://t.me/BotFather).
2. Generate `SESSION_STRING` locally:
   ```bash
   pip install pyrofork tgcrypto
   python gen_session.py
   ```
3. Push this repo to GitHub and deploy on Render via **Blueprint** (`render.yaml`) or **Docker Web Service** (`free` plan).
4. Add `API_ID`, `API_HASH`, `BOT_TOKEN`, `SESSION_STRING`, and `SUDO_USERS` in Render Environment Variables.
