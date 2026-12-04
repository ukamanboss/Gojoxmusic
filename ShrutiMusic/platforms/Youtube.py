# Copyright (c) 2026 Nand Yaduwanshi <NoxxOP>
# All rights reserved.

import asyncio
import os
import re
import random
from datetime import datetime, timedelta
from typing import Union
import yt_dlp
from pyrogram.enums import MessageEntityType
from pyrogram.types import Message
from py_yt import VideosSearch, Playlist
import aiohttp
import config

API_URL = (
    getattr(config, "API_URL", None)
    or os.environ.get("SHRUTI_API_URL")
    or os.environ.get("API_URL")
    or "https://api.shrutibots.in"
)
API_KEY = (
    getattr(config, "API_KEY", None)
    or os.environ.get("SHRUTI_API_KEY")
    or os.environ.get("API_KEY")
    or "YOUR_API_KEY"
)
DOWNLOAD_DIR = "downloads"

JIOSAAVN_APIS = [
    "https://saavn.dev/api/search/songs",
    "https://jiosaavn-api-privatecvc2.vercel.app/search/songs",
]

def time_to_seconds(time):
    stringt = str(time)
    return sum(int(x) * 60 ** i for i, x in enumerate(reversed(stringt.split(":"))))

def extract_safe_id(link: str) -> str:
    if not link:
        return "track"
    raw_id = link.split("v=")[-1].split("&")[0] if "v=" in link else link.split("/")[-1].split("?")[0]
    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '', raw_id)
    return safe_id or "track"

def clean_query_title(title: str) -> str:
    cleaned = re.sub(
        r'\[.*?\]|\(.*?\)|\{.*?\}|official|video|lyrical|audio|full song|4k|hd|mv|\|.*',
        '',
        title,
        flags=re.IGNORECASE,
    )
    return " ".join(cleaned.split()).strip()

async def download_jiosaavn(query: str, video_id: str):
    """Returns (file_path, error_msg)"""
    if not query:
        return None, "Empty query"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    safe_id = extract_safe_id(video_id)
    file_path = os.path.join(DOWNLOAD_DIR, f"{safe_id}_saavn.m4a")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        return file_path, None

    clean_q = clean_query_title(query)
    if not clean_q:
        return None, "Empty cleaned query"

    last_err = "No results"
    try:
        async with aiohttp.ClientSession() as session:
            audio_url = None
            for api_base in JIOSAAVN_APIS:
                try:
                    async with session.get(
                        api_base,
                        params={"query": clean_q, "limit": 3},
                        timeout=aiohttp.ClientTimeout(total=10),
                    ) as resp:
                        if resp.status != 200:
                            last_err = f"HTTP {resp.status}"
                            continue
                        data = await resp.json()
                        results = data.get("data", {}).get("results", [])
                        if not results:
                            last_err = "No song match"
                            continue
                        song = results[0]
                        dl_urls = song.get("downloadUrl", [])
                        if dl_urls:
                            best = dl_urls[-1]
                            audio_url = best.get("url") or best.get("link")
                            if audio_url:
                                break
                except Exception as e:
                    last_err = str(e)
                    continue

            if not audio_url:
                return None, f"JioSaavn({last_err})"

            async with session.get(audio_url, timeout=aiohttp.ClientTimeout(total=120)) as dl_resp:
                if dl_resp.status != 200:
                    return None, f"JioSaavn DL HTTP {dl_resp.status}"
                with open(file_path, "wb") as f:
                    async for chunk in dl_resp.content.iter_chunked(131072):
                        f.write(chunk)

        if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
            return file_path, None
        return None, "JioSaavn empty file"
    except Exception as e:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
        return None, f"JioSaavn Ex: {e}"

async def download_song(link: str):
    """Returns (file_path, error_msg)"""
    video_id = extract_safe_id(link)
    if not video_id or len(video_id) < 3:
        return None, "Invalid video_id"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    file_path = os.path.join(DOWNLOAD_DIR, f"{video_id}.mp3")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        return file_path, None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{API_URL}/download",
                params={"url": video_id, "type": "audio", "api_key": API_KEY},
                timeout=aiohttp.ClientTimeout(total=300),
            ) as resp:
                if resp.status != 200:
                    body = (await resp.text())[:150]
                    return None, f"ShrutiAPI HTTP {resp.status} ({body})"
                with open(file_path, "wb") as f:
                    async for chunk in resp.content.iter_chunked(131072):
                        f.write(chunk)
        if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
            return file_path, None
        return None, "ShrutiAPI empty file"
    except Exception as e:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
        return None, f"ShrutiAPI Ex: {e}"

async def download_video(link: str):
    """Returns (file_path, error_msg)"""
    video_id = extract_safe_id(link)
    if not video_id or len(video_id) < 3:
        return None, "Invalid video_id"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    file_path = os.path.join(DOWNLOAD_DIR, f"{video_id}.mp4")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        return file_path, None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{API_URL}/download",
                params={"url": video_id, "type": "video", "api_key": API_KEY},
                timeout=aiohttp.ClientTimeout(total=600),
            ) as resp:
                if resp.status != 200:
                    body = (await resp.text())[:150]
                    return None, f"ShrutiAPI Video HTTP {resp.status} ({body})"
                with open(file_path, "wb") as f:
                    async for chunk in resp.content.iter_chunked(131072):
                        f.write(chunk)
        if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
            return file_path, None
        return None, "ShrutiAPI Video empty file"
    except Exception as e:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
        return None, f"ShrutiAPI Video Ex: {e}"

class YouTubeAPI:
    def __init__(self):
        self.base = "https://www.youtube.com/watch?v="
        self.regex = r"(?:youtube\.com|youtu\.be)"
        self.listbase = "https://youtube.com/playlist?list="

    async def get_autoplay(self, videoid: str, history: list):
        try:
            results = VideosSearch(videoid, limit=1)
            res_data = await results.next()
            current_title = res_data["result"][0]["title"].lower()

            vibe_addon = ""
            if "slowed" in current_title or "reverb" in current_title:
                vibe_addon = "slowed reverb"
            elif "lofi" in current_title:
                vibe_addon = "lofi"
            elif "sad" in current_title:
                vibe_addon = "sad"
            elif "mashup" in current_title:
                vibe_addon = "mashup"

            punjabi_artists = ["karan aujla", "shubh", "sidhu moose wala", "ap dhillon", "diljit"]
            is_punjabi = any(artist in current_title for artist in punjabi_artists)

            ist_now = datetime.utcnow() + timedelta(hours=5, minutes=30)
            if ist_now.hour >= 23 or ist_now.hour <= 4:
                if not vibe_addon and not is_punjabi:
                    vibe_addon = "chill night vibes"

            clean_title = re.sub(
                r'\[.*?\]|\(.*?\)|\{.*?\}|official|video|lyrical|audio|remix|4k',
                '',
                current_title,
                flags=re.IGNORECASE,
            ).strip()
            keywords = " ".join(clean_title.split()[:3])

            search_query = f"{keywords} {vibe_addon} hits".strip()
            if is_punjabi and "punjabi" not in search_query:
                search_query += " punjabi"

            rel_search = VideosSearch(search_query, limit=15)
            rel_data = await rel_search.next()

            trash_keywords = ["8d", "cover", "karaoke", "instrumental", "live performance", "reaction"]

            for item in rel_data.get("result", []):
                vid = item["id"]
                item_title = item["title"].lower()

                if vid not in history and vid != videoid:
                    is_trash = any(trash in item_title for trash in trash_keywords)
                    if is_trash and not any(trash in current_title for trash in trash_keywords):
                        continue

                    dur_str = item.get("duration", "0:00")
                    sec = int(time_to_seconds(dur_str))
                    if 120 <= sec <= 420:
                        return vid, item["title"], dur_str
            return None, None, None
        except Exception:
            return None, None, None

    async def exists(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        return bool(re.search(self.regex, link))

    async def url(self, message_1: Message) -> Union[str, None]:
        messages = [message_1]
        if message_1.reply_to_message:
            messages.append(message_1.reply_to_message)
        for message in messages:
            if message.entities:
                for entity in message.entities:
                    if entity.type == MessageEntityType.URL:
                        text = message.text or message.caption
                        return text[entity.offset: entity.offset + entity.length]
            elif message.caption_entities:
                for entity in message.caption_entities:
                    if entity.type == MessageEntityType.TEXT_LINK:
                        return entity.url
        return None

    async def details(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            title = result["title"]
            duration_min = result["duration"]
            thumbnail = result["thumbnails"][0]["url"].split("?")[0]
            vidid = result["id"]
            duration_sec = int(time_to_seconds(duration_min)) if duration_min else 0
        return title, duration_min, duration_sec, thumbnail, vidid

    async def title(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["title"]

    async def duration(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["duration"]

    async def thumbnail(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["thumbnails"][0]["url"].split("?")[0]

    async def video(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        try:
            downloaded_file, err = await download_video(link)
            if downloaded_file:
                return 1, downloaded_file
            return 0, f"Video download failed: {err}"
        except Exception as e:
            return 0, f"Video download error: {e}"

    async def playlist(self, link, limit, user_id, videoid: Union[bool, str] = None):
        if videoid:
            link = self.listbase + link
        if "&" in link:
            link = link.split("&")[0]
        try:
            plist = await Playlist.get(link)
        except Exception:
            return []
        videos = plist.get("videos") or []
        ids = []
        for data in videos[:limit]:
            if not data:
                continue
            vid = data.get("id")
            if not vid:
                continue
            ids.append(vid)
        return ids

    async def track(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            title = result["title"]
            duration_min = result["duration"]
            vidid = result["id"]
            yturl = result["link"]
            thumbnail = result["thumbnails"][0]["url"].split("?")[0]
        return {"title": title, "link": yturl, "vidid": vidid, "duration_min": duration_min, "thumb": thumbnail}, vidid

    async def formats(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        ydl = yt_dlp.YoutubeDL({"quiet": True})
        with ydl:
            formats_available = []
            r = ydl.extract_info(link, download=False)
            for format in r["formats"]:
                try:
                    if "dash" not in str(format["format"]).lower():
                        formats_available.append({
                            "format": format["format"],
                            "filesize": format.get("filesize"),
                            "format_id": format["format_id"],
                            "ext": format["ext"],
                            "format_note": format["format_note"],
                            "yturl": link,
                        })
                except Exception:
                    continue
        return formats_available, link

    async def slider(self, link: str, query_type: int, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        a = VideosSearch(link, limit=10)
        result = (await a.next()).get("result")
        return (
            result[query_type]["title"],
            result[query_type]["duration"],
            result[query_type]["thumbnails"][0]["url"].split("?")[0],
            result[query_type]["id"],
        )

    async def download(
        self,
        link: str,
        mystic,
        video: Union[bool, str] = None,
        videoid: Union[bool, str] = None,
        songaudio: Union[bool, str] = None,
        songvideo: Union[bool, str] = None,
        format_id: Union[bool, str] = None,
        title: Union[bool, str] = None,
    ) -> str:
        raw_id = extract_safe_id(link)
        if videoid:
            link = self.base + link
        jio_err = "Skipped"
        shruti_err = "Skipped"
        if video:
            downloaded_file, shruti_err = await download_video(link)
        else:
            song_title = title
            if not song_title:
                try:
                    song_title = await self.title(link)
                except Exception:
                    song_title = None

            is_custom_edit = song_title and any(
                k in song_title.lower() for k in ["slowed", "reverb", "lofi", "8d", "remix", "mashup"]
            )
            downloaded_file = None
            if song_title and not is_custom_edit:
                downloaded_file, jio_err = await download_jiosaavn(song_title, raw_id)

            if not downloaded_file:
                downloaded_file, shruti_err = await download_song(link)

        if downloaded_file:
            return downloaded_file, True

        raise Exception(
            f"Download Failed | KEY_SET={API_KEY != 'YOUR_API_KEY'} | {jio_err} | {shruti_err}"
        )

YouTube = YouTubeAPI()
