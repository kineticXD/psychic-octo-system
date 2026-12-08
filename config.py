import os
from pathlib import Path
from dotenv import load_dotenv
from pytgcalls.types import VideoQuality

load_dotenv()

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]
SESSION_STRING = os.environ["SESSION_STRING"]

PORT = int(os.environ.get("PORT", "10000"))
MAX_FILE_SIZE_MB = int(os.environ.get("MAX_FILE_SIZE_MB", "600"))
MAX_PLAYLIST_ITEMS = int(os.environ.get("MAX_PLAYLIST_ITEMS", "15"))
AUTO_LEAVE_MINUTES = int(os.environ.get("AUTO_LEAVE_MINUTES", "5"))
DEFAULT_QUALITY_NAME = os.environ.get("VIDEO_QUALITY", "480p").lower()

SUDO_USERS: set[int] = {
    int(uid.strip())
    for uid in os.environ.get("SUDO_USERS", "").split(",")
    if uid.strip().isdigit()
}

DOWNLOAD_DIR = Path("/tmp/tg_downloads")
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

VIDEO_QUALITY_MAP = {
    "360p": VideoQuality.SD_360p,
    "480p": VideoQuality.SD_480p,
    "720p": VideoQuality.HD_720p,
    "1080p": VideoQuality.FHD_1080p,
}

COOKIES_PATH = Path("/tmp/yt_cookies.txt")
YT_COOKIES = os.environ.get("YT_COOKIES", "").strip()
if YT_COOKIES:
    COOKIES_PATH.write_text(YT_COOKIES, encoding="utf-8")
