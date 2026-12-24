"""Video links for the recipe import: YouTube (title, description and captions) and social
video pages (TikTok, Instagram, Facebook: the caption).

Everything is fetched through `fetch_text()` in app/import_url.py, so the same SSRF guard,
redirect re-checks, timeout and size cap apply. The parse functions are pure and are what the
tests exercise. The text gathered here goes to `draft_from_text()` in app/ai_draft.py.

Limits (by design for now):
- YouTube captions are read with youtube-transcript-api first, then from the watch page's
  caption tracks. YouTube blocks many cloud servers from both; the description alone is then
  used, and when that holds no recipe the import has Gemini watch the public video instead
  (see `import_url()` in app/routers/recipes.py).
- A link in a caption or description that leads to a recipe page is read with the ordinary
  recipe-site import first (`recipe_links()`), so no AI is needed for it.
- Social platforms often answer servers with a login wall. Only the caption that the page
  exposes (og:description, TikTok's page data) is read; the audio is not transcribed. When no
  usable caption comes back, the import fails with `SOCIAL_BLOCKED`.
"""

import json
import logging
import re
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from .import_url import ImportError_, fetch_text

log = logging.getLogger(__name__)

VIDEO_PAGE_MAX_BYTES = 6 * 1024 * 1024  # YouTube watch pages run past 1 MB
TRANSCRIPT_MAX_BYTES = 2 * 1024 * 1024
TRANSCRIPT_MAX_CHARS = 50_000
MIN_CAPTION_CHARS = 60
SOCIAL_BLOCKED = "That site didn't share the video's caption"
VIDEO_UNAVAILABLE = "That video isn't available"
VIDEO_HEADERS = {"Accept-Language": "en-US,en;q=0.8", "Cookie": "CONSENT=YES+1"}

_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
_SOCIAL_HOSTS = ("tiktok.com", "instagram.com", "facebook.com", "fb.watch")
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def youtube_id(url: str) -> str | None:
    """The 11-character video id of a YouTube link (watch, youtu.be, shorts, embed, live)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        return None
    if host == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
    elif parsed.path == "/watch":
        candidate = (parse_qs(parsed.query).get("v") or [""])[0]
    else:
        parts = [p for p in parsed.path.split("/") if p]
        candidate = parts[1] if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v") else ""
    return candidate if _VIDEO_ID.match(candidate or "") else None


def video_kind(url: str) -> str | None:
    """"youtube", "social" or None (an ordinary recipe page)."""
    if youtube_id(url):
        return "youtube"
    host = _host(url)
    if any(host == h or host.endswith("." + h) for h in _SOCIAL_HOSTS):
        return "social"
    return None


# ---------- YouTube ----------


def _json_after(html: str, marker: str) -> dict | None:
    """The JSON object that follows `marker =` in a page script."""
    idx = html.find(marker)
    if idx < 0:
        return None
    start = html.find("{", idx)
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(html[start:])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_youtube_page(html: str) -> dict:
    """{title, channel, description, captionUrl} from a watch page's ytInitialPlayerResponse."""
    player = _json_after(html, "ytInitialPlayerResponse")
    if not player:
        raise ImportError_("Couldn't read that video page")
    status = (player.get("playabilityStatus") or {}).get("status")
    details = player.get("videoDetails") or {}
    if status not in (None, "OK") and not details:
        raise ImportError_(VIDEO_UNAVAILABLE)
    tracks = (((player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}).get("captionTracks")) or []
    return {
        "title": details.get("title") or "",
        "channel": details.get("author") or "",
        "description": details.get("shortDescription") or "",
        "captionUrl": _pick_track(tracks),
    }


def _pick_track(tracks: list[Any]) -> str | None:
    """Prefer captions a person wrote over automatic ones; English first, then any language."""
    def rank(t: dict) -> tuple[int, int]:
        auto = 1 if t.get("kind") == "asr" else 0
        english = 0 if str(t.get("languageCode", "")).startswith("en") else 1
        return (auto, english)

    usable = [t for t in tracks if isinstance(t, dict) and isinstance(t.get("baseUrl"), str)]
    if not usable:
        return None
    url = sorted(usable, key=rank)[0]["baseUrl"]
    return url if urlparse(url).hostname in ("www.youtube.com", "youtube.com") else None


class _TranscriptText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._in_text = False

    def handle_starttag(self, tag, attrs):
        if tag in ("text", "p"):
            self._in_text = True

    def handle_endtag(self, tag):
        if tag in ("text", "p"):
            self._in_text = False

    def handle_data(self, data):
        if self._in_text and data.strip():
            self.parts.append(data)


def parse_transcript_xml(xml: str) -> str:
    """Caption track XML (<text> or <p> cues) -> one plain paragraph."""
    collector = _TranscriptText()
    collector.feed(xml)
    text = " ".join(unescape(p) for p in collector.parts)  # cues can be double-escaped
    return re.sub(r"\s+", " ", text).strip()


def youtube_oembed(watch_url: str) -> dict:
    """Title and channel from YouTube's oEmbed endpoint, for when the watch page can't be read.
    Empty fields if that fails too; the video can still be watched from its link."""
    info = {"title": "", "channel": "", "description": "", "captionUrl": None}
    try:
        _, body = fetch_text(
            f"https://www.youtube.com/oembed?format=json&url={quote(watch_url, safe='')}",
            accept="application/json", allowed_types=("json",), max_bytes=64 * 1024, headers=VIDEO_HEADERS,
        )
        data = json.loads(body)
        info["title"] = str(data.get("title") or "")
        info["channel"] = str(data.get("author_name") or "")
    except (ImportError_, ValueError, AttributeError) as err:
        log.info("Video import: no oEmbed either (%s)", err)
    return info


TRANSCRIPT_LANGUAGES = ("en", "fr", "ar", "es", "it", "de", "pt")


def fetch_transcript_text(video_id: str, language: str = "en") -> str:
    """Captions through youtube-transcript-api: the user's language first, then common ones,
    then whatever track the video has. "" when YouTube refuses (it often blocks cloud servers)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        api = YouTubeTranscriptApi()
        languages = list(dict.fromkeys([language, *TRANSCRIPT_LANGUAGES]))
        try:
            fetched = api.fetch(video_id, languages=languages)
        except Exception:
            tracks = list(api.list(video_id))
            if not tracks:
                return ""
            fetched = tracks[0].fetch()
        text = " ".join(snippet.text.strip() for snippet in fetched if snippet.text and snippet.text.strip())
    except Exception as err:  # blocked, captions disabled, network...: fall back to the watch page
        log.info("Video import: no transcript from youtube-transcript-api (%s)", type(err).__name__)
        return ""
    return re.sub(r"\s+", " ", text)[:TRANSCRIPT_MAX_CHARS]


def fetch_youtube(url: str, language: str = "en") -> dict:
    video_id = youtube_id(url)
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        _, html = fetch_text(watch_url, max_bytes=VIDEO_PAGE_MAX_BYTES, headers=VIDEO_HEADERS)
        info = parse_youtube_page(html)
    except ImportError_ as err:
        if str(err) == VIDEO_UNAVAILABLE:
            raise
        # YouTube often answers servers with an error, a consent page or a bot check. The video
        # can still be watched by Gemini from its link, so carry on with what oEmbed tells us.
        log.warning("Video import: couldn't read the YouTube page (%s), using oEmbed", err)
        info = youtube_oembed(watch_url)
    transcript = fetch_transcript_text(video_id, language)
    if not transcript and info["captionUrl"]:
        try:
            _, xml = fetch_text(
                info["captionUrl"],
                accept="text/xml,application/xml",
                allowed_types=("xml", "text/plain"),
                max_bytes=TRANSCRIPT_MAX_BYTES,
                headers=VIDEO_HEADERS,
            )
            transcript = parse_transcript_xml(xml)
        except ImportError_:
            transcript = ""  # the description may still hold the recipe
    return {
        "url": watch_url,
        "title": info["title"],
        "author": info["channel"],
        "description": info["description"],
        "transcript": transcript,
    }


# ---------- social video pages ----------


class _MetaCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.scripts: dict[str, str] = {}
        self._script_id: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and a.get("content") and key not in self.meta:
                self.meta[key] = a["content"]
        elif tag == "script" and a.get("id") in ("__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE"):
            self._script_id, self._buf = a["id"], []

    def handle_endtag(self, tag):
        if tag == "script" and self._script_id:
            self.scripts[self._script_id] = "".join(self._buf)
            self._script_id = None

    def handle_data(self, data):
        if self._script_id:
            self._buf.append(data)


def _tiktok_caption(scripts: dict[str, str]) -> tuple[str, str]:
    """(caption, author) from TikTok's embedded page data, when present."""
    raw = scripts.get("__UNIVERSAL_DATA_FOR_REHYDRATION__")
    if not raw:
        return "", ""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return "", ""
    item = (((data.get("__DEFAULT_SCOPE__") or {}).get("webapp.video-detail") or {}).get("itemInfo") or {}).get("itemStruct") or {}
    author = item.get("author")
    author_name = (author.get("nickname") or author.get("uniqueId") or "") if isinstance(author, dict) else ""
    return str(item.get("desc") or ""), str(author_name)


def parse_social_page(html: str, url: str) -> dict:
    """{title, author, caption} from a social video page. The caption is the longest text the
    page exposes (embedded data or og:/meta description)."""
    collector = _MetaCollector()
    collector.feed(html)
    tiktok_desc, tiktok_author = _tiktok_caption(collector.scripts)
    candidates = [
        tiktok_desc,
        collector.meta.get("og:description", ""),
        collector.meta.get("description", ""),
        collector.meta.get("twitter:description", ""),
    ]
    caption = max((unescape(c).strip() for c in candidates), key=len)
    host = _host(url).removeprefix("www.").removeprefix("m.")
    return {
        "title": unescape(collector.meta.get("og:title", "")).strip(),
        "author": tiktok_author,
        "caption": caption,
        "site": host,
    }


def fetch_social(url: str) -> dict:
    try:
        final_url, html = fetch_text(url, max_bytes=VIDEO_PAGE_MAX_BYTES, headers=VIDEO_HEADERS)
    except ImportError_:
        raise ImportError_(SOCIAL_BLOCKED)
    info = parse_social_page(html, final_url)
    if len(info["caption"]) < MIN_CAPTION_CHARS:
        raise ImportError_(SOCIAL_BLOCKED)
    return {"url": url, **info}


# ---------- recipe links in captions ----------

_LINK = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
# Links that never lead to a recipe page: video and social sites, shops, link-in-bio pages.
_NOT_RECIPE_HOSTS = (
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com", "fb.watch", "fb.com",
    "twitter.com", "x.com", "threads.net", "pinterest.com", "pin.it", "snapchat.com", "spotify.com",
    "apple.com", "amazon.", "amzn.", "patreon.com", "linktr.ee", "beacons.ai", "discord.gg",
    "discord.com", "twitch.tv", "paypal.", "ko-fi.com", "buymeacoffee.com", "gofundme.com",
    "shopmy.us", "liketk.it", "ltk.app", "etsy.com", "ebay.",
)
MAX_RECIPE_LINKS = 3


def recipe_links(text: str) -> list[str]:
    """Links in a caption or description that might lead to the full recipe, in order, at most
    MAX_RECIPE_LINKS. Each is then fetched like any recipe link (same SSRF guard)."""
    out: list[str] = []
    for raw in _LINK.findall(text or ""):
        link = raw.rstrip(".,;:!?*")
        host = _host(link).removeprefix("www.")
        if not host or any(host == h or host.endswith("." + h) or (h.endswith(".") and h in host) for h in _NOT_RECIPE_HOSTS):
            continue
        if link not in out:
            out.append(link)
        if len(out) == MAX_RECIPE_LINKS:
            break
    return out


# ---------- text for the AI step ----------


def youtube_source_text(info: dict) -> str:
    parts = [f"Video title: {info['title']}", f"Channel: {info['author']}"]
    if info["description"]:
        parts.append(f"Video description:\n{info['description']}")
    if info["transcript"]:
        parts.append(f"Transcript of what is said in the video:\n{info['transcript']}")
    return "\n\n".join(parts)


def social_source_text(info: dict) -> str:
    return "\n\n".join(p for p in (
        f"Post title: {info['title']}" if info["title"] else "",
        f"Posted by: {info['author']}" if info["author"] else "",
        f"Caption:\n{info['caption']}",
    ) if p)
