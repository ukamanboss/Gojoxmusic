# Copyright (c) 2026 Nand Yaduwanshi <NoxxOP>
# All rights reserved.

import asyncio
import html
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

JIOSAAVN_WEB_API = "https://www.jiosaavn.com/api.php"
JIOSAAVN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}
JIOSAAVN_MIRRORS = [
    "https://saavn.dev/api/search/songs",
    "https://jiosaavn-api-privatecvc2.vercel.app/search/songs",
]

# In-memory cache for JioSaavn tracks when YouTube search is blocked
SAAVN_CACHE = {}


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


def _extract_saavn_media_urls(song: dict) -> list:
    """JioSaavn web API response se direct playable AAC URLs nikalta hai (no Crypto needed)."""
    urls = []
    preview = song.get("media_preview_url") or song.get("more_info", {}).get("vlink") or ""
    if preview and "saavncdn.com" in preview:
        base = preview.replace("preview.saavncdn.com", "aac.saavncdn.com")
        urls.append(base.replace("_96_p.mp4", "_320.mp4"))
        urls.append(base.replace("_96_p.mp4", "_160.mp4"))
        urls.append(base.replace("_96_p.mp4", "_96.mp4"))
        urls.append(preview)
    return [u for u in urls if u]


async def search_jiosaavn_web(query: str):
    """Official JioSaavn web API se track details + audio URLs fetch karta hai."""
    try:
        async with aiohttp.ClientSession(headers=JIOSAAVN_HEADERS) as session:
            async with session.get(
                JIOSAAVN_WEB_API,
                params={
                    "__call": "search.getResults",
                    "_format": "json",
                    "_marker": "0",
                    "cc": "in",
                    "ctx": "web6dot0",
                    "includeMetaTags": "1",
                    "q": query,
                    "n": "3",
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
                results = data.get("results") or []
                if not results:
                    return None
                song = results[0]
                raw_title = song.get("song") or song.get("title") or query
                title = html.unescape(raw_title)
                dur_sec = int(song.get("duration") or 180)
                duration_min = f"{dur_sec // 60}:{dur_sec % 60:02d}"
                sid = str(song.get("id") or extract_safe_id(title))
                vidid = f"saavn_{sid}"
                thumb = (song.get("image") or "").replace("150x150", "500x500")
                perma = song.get("perma_url") or f"https://www.jiosaavn.com/song/{sid}"
                media_urls = _extract_saavn_media_urls(song)

                info = {
                    "title": title,
                    "link": perma,
                    "vidid": vidid,
                    "duration_min": duration_min,
                    "duration_sec": dur_sec,
                    "thumb": thumb,
                    "media_urls": media_urls,
                }
                SAAVN_CACHE[vidid] = info
                return info
    except Exception:
        return None


async def download_jiosaavn(query: str, video_id: str):
    """Free JioSaavn audio downloader (Official Web API + Mirror fallback)."""
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    safe_id = extract_safe_id(video_id)
    file_path = os.path.join(DOWNLOAD_DIR, f"{safe_id}_saavn.m4a")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        return file_path, None

    candidate_urls = []
    cached = SAAVN_CACHE.get(video_id)
    if cached and cached.get("media_urls"):
        candidate_urls.extend(cached["media_urls"])

    clean_q = clean_query_title(query or "")
    if not candidate_urls and clean_q:
        web_info = await search_jiosaavn_web(clean_q)
        if web_info and web_info.get("media_urls"):
            candidate_urls.extend(web_info["media_urls"])

    last_err = "No audio URL"
    try:
        async with aiohttp.ClientSession(headers=JIOSAAVN_HEADERS) as session:
            # 1. Try direct JioSaavn CDN URLs first
            for url in candidate_urls:
                try:
                    async with session.get(url, timeout=aiohttp.ClientTimeout(total=120)) as dl_resp:
                        if dl_resp.status == 200:
                            with open(file_path, "wb") as f:
                                async for chunk in dl_resp.content.iter_chunked(131072):
                                    f.write(chunk)
                            if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                                return file_path, None
                        else:
                            last_err = f"CDN HTTP {dl_resp.status}"
                except Exception as e:
                    last_err = str(e)
                    continue

            # 2. Fallback to public mirrors if needed
            if clean_q:
                for api_base in JIOSAAVN_MIRRORS:
                    try:
                        async with session.get(
                            api_base,
                            params={"query": clean_q, "limit": 3},
                            timeout=aiohttp.ClientTimeout(total=10),
                        ) as resp:
                            if resp.status != 200:
                                last_err = f"Mirror HTTP {resp.status}"
                                continue
                            data = await resp.json(content_type=None)
                            results = data.get("data", {}).get("results", [])
                            if not results:
                                continue
                            dl_urls = results[0].get("downloadUrl", [])
                            if not dl_urls:
                                continue
                            audio_url = dl_urls[-1].get("url") or dl_urls[-1].get("link")
                            if not audio_url:
                                continue
                            async with session.get(audio_url, timeout=aiohttp.ClientTimeout(total=120)) as dl_resp:
                                if dl_resp.status == 200:
                                    with open(file_path, "wb") as f:
                                        async for chunk in dl_resp.content.iter_chunked(131072):
                                            f.write(chunk)
                                    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                                        return file_path, None
                    except Exception as e:
                        last_err = str(e)
                        continue

        return None, f"JioSaavn({last_err})"
    except Exception as e:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
        return None, f"JioSaavn Ex: {e}"


async def download_song(link: str):
    video_id = extract_safe_id(link)
    if not video_id or len(video_id) < 3 or video_id.startswith("saavn_"):
        return None, "Invalid YT video_id"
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
    video_id = extract_safe_id(link)
    if not video_id or len(video_id) < 3 or video_id.startswith("saavn_"):
        return None, "Invalid YT video_id"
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
            if str(videoid).startswith("saavn_") and videoid in SAAVN_CACHE:
                current_title = SAAVN_CACHE[videoid]["title"].lower()
            else:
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
        if str(link).startswith("saavn_") and link in SAAVN_CACHE:
            c = SAAVN_CACHE[link]
            return c["title"], c["duration_min"], c["duration_sec"], c["thumb"], c["vidid"]
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        try:
            results = VideosSearch(link, limit=1)
            res = (await results.next()).get("result")
            if res:
                result = res[0]
                title = result["title"]
                duration_min = result["duration"]
                thumbnail = result["thumbnails"][0]["url"].split("?")[0]
                vidid = result["id"]
                duration_sec = int(time_to_seconds(duration_min)) if duration_min else 0
                return title, duration_min, duration_sec, thumbnail, vidid
        except Exception:
            pass
        saavn = await search_jiosaavn_web(link)
        if saavn:
            return saavn["title"], saavn["duration_min"], saavn["duration_sec"], saavn["thumb"], saavn["vidid"]
        raise Exception("Track details not found")

    async def title(self, link: str, videoid: Union[bool, str] = None):
        if str(link).startswith("saavn_") and link in SAAVN_CACHE:
            return SAAVN_CACHE[link]["title"]
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["title"]

    async def duration(self, link: str, videoid: Union[bool, str] = None):
        if str(link).startswith("saavn_") and link in SAAVN_CACHE:
            return SAAVN_CACHE[link]["duration_min"]
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["duration"]

    async def thumbnail(self, link: str, videoid: Union[bool, str] = None):
        if str(link).startswith("saavn_") and link in SAAVN_CACHE:
            return SAAVN_CACHE[link]["thumb"]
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
        if str(link).startswith("saavn_") and link in SAAVN_CACHE:
            c = SAAVN_CACHE[link]
            return {
                "title": c["title"],
                "link": c["link"],
                "vidid": c["vidid"],
                "duration_min": c["duration_min"],
                "thumb": c["thumb"],
            }, c["vidid"]

        search_link = (self.base + link) if videoid else link
        if "&" in search_link:
            search_link = search_link.split("&")[0]

        yt_err = "Empty"
        try:
            results = VideosSearch(search_link, limit=1)
            res = (await results.next()).get("result")
            if res:
                result = res[0]
                return {
                    "title": result["title"],
                    "link": result["link"],
                    "vidid": result["id"],
                    "duration_min": result["duration"],
                    "thumb": result["thumbnails"][0]["url"].split("?")[0],
                }, result["id"]
        except Exception as e:
            yt_err = str(e)

        # Fallback 1: Official JioSaavn Web API
        saavn = await search_jiosaavn_web(link)
        if saavn:
            return {
                "title": saavn["title"],
                "link": saavn["link"],
                "vidid": saavn["vidid"],
                "duration_min": saavn["duration_min"],
                "thumb": saavn["thumb"],
            }, saavn["vidid"]

        # Fallback 2: JioSaavn Public Mirrors (Foreign IP friendly)
        mirror_err = "No results"
        async with aiohttp.ClientSession(headers=JIOSAAVN_HEADERS) as session:
            for api_base in JIOSAAVN_MIRRORS:
                try:
                    async with session.get(
                        api_base,
                        params={"query": link, "limit": 1},
                        timeout=aiohttp.ClientTimeout(total=10),
                    ) as resp:
                        if resp.status != 200:
                            mirror_err = f"HTTP {resp.status}"
                            continue
                        data = await resp.json(content_type=None)
                        results = data.get("data", {}).get("results", [])
                        if not results:
                            continue
                        song = results[0]
                        sid = str(song.get("id") or extract_safe_id(link))
                        vidid = f"saavn_{sid}"
                        title = html.unescape(song.get("name") or song.get("title") or link)
                        dur_sec = int(song.get("duration") or 180)
                        duration_min = f"{dur_sec // 60}:{dur_sec % 60:02d}"
                        imgs = song.get("image") or []
                        thumb = imgs[-1].get("url") or imgs[-1].get("link") if imgs else ""
                        dl_urls = [
                            u.get("url") or u.get("link")
                            for u in (song.get("downloadUrl") or [])
                            if (u.get("url") or u.get("link"))
                        ]
                        info = {
                            "title": title,
                            "link": song.get("url") or link,
                            "vidid": vidid,
                            "duration_min": duration_min,
                            "duration_sec": dur_sec,
                            "thumb": thumb,
                            "media_urls": list(reversed(dl_urls)),
                        }
                        SAAVN_CACHE[vidid] = info
                        return {
                            "title": title,
                            "link": info["link"],
                            "vidid": vidid,
                            "duration_min": duration_min,
                            "thumb": thumb,
                        }, vidid
                except Exception as e:
                    mirror_err = str(e)
                    continue

        raise Exception(f"Track Fetch Failed | YT: {yt_err} | Mirror: {mirror_err}")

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
        is_saavn_id = str(link).startswith("saavn_") or raw_id.startswith("saavn_")
        if videoid and not is_saavn_id:
            link = self.base + link

        jio_err = "Skipped"
        shruti_err = "Skipped"

        if video and not is_saavn_id:
            downloaded_file, shruti_err = await download_video(link)
        else:
            song_title = title
            if not song_title:
                if is_saavn_id and raw_id in SAAVN_CACHE:
                    song_title = SAAVN_CACHE[raw_id]["title"]
                else:
                    try:
                        song_title = await self.title(link)
                    except Exception:
                        song_title = None

            is_custom_edit = song_title and any(
                k in song_title.lower() for k in ["slowed", "reverb", "lofi", "8d", "remix", "mashup"]
            )
            downloaded_file = None
            if is_saavn_id or (song_title and not is_custom_edit):
                downloaded_file, jio_err = await download_jiosaavn(song_title or "", raw_id)

            if not downloaded_file and not is_saavn_id:
                downloaded_file, shruti_err = await download_song(link)

        if downloaded_file:
            return downloaded_file, True

        raise Exception(
            f"Download Failed | KEY_SET={API_KEY != 'YOUR_API_KEY'} | {jio_err} | {shruti_err}"
        )


YouTube = YouTubeAPI()
