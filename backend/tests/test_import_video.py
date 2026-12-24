"""Video link import: URL recognition and page parsing on saved snippets (no network)."""

import json

import pytest

from app.import_url import ImportError_
from app.import_video import (
    MIN_CAPTION_CHARS,
    parse_social_page,
    parse_transcript_xml,
    parse_youtube_page,
    social_source_text,
    video_kind,
    youtube_id,
    youtube_source_text,
)


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/embed/dQw4w9WgXcQ",
])
def test_youtube_ids(url):
    assert youtube_id(url) == "dQw4w9WgXcQ"
    assert video_kind(url) == "youtube"


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/@somechannel",
    "https://www.youtube.com/watch?v=short",
    "https://notyoutube.com/watch?v=dQw4w9WgXcQ",
])
def test_not_a_youtube_video(url):
    assert youtube_id(url) is None


@pytest.mark.parametrize("url,kind", [
    ("https://www.tiktok.com/@chef/video/7300000000000000000", "social"),
    ("https://vm.tiktok.com/ZMabc123/", "social"),
    ("https://www.instagram.com/reel/Cxyz123/", "social"),
    ("https://www.facebook.com/watch/?v=123", "social"),
    ("https://fb.watch/abc/", "social"),
    ("https://www.bbcgoodfood.com/recipes/lentil-soup", None),
    ("https://faketiktok.com/x", None),
])
def test_video_kind(url, kind):
    assert video_kind(url) == kind


def _watch_page(player: dict) -> str:
    return f"<html><script>var ytInitialPlayerResponse = {json.dumps(player)};var meta = {{}};</script></html>"


def test_parses_youtube_watch_page_and_prefers_written_captions():
    player = {
        "playabilityStatus": {"status": "OK"},
        "videoDetails": {"title": "Easy shakshuka {in 20 min}", "author": "Kitchen Amina", "shortDescription": "Ingredients:\n4 eggs\n1 onion"},
        "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [
            {"baseUrl": "https://www.youtube.com/api/timedtext?v=x&lang=fr&kind=asr", "languageCode": "fr", "kind": "asr"},
            {"baseUrl": "https://www.youtube.com/api/timedtext?v=x&lang=fr", "languageCode": "fr"},
            {"baseUrl": "https://www.youtube.com/api/timedtext?v=x&lang=en&kind=asr", "languageCode": "en", "kind": "asr"},
        ]}},
    }
    info = parse_youtube_page(_watch_page(player))
    assert info["title"] == "Easy shakshuka {in 20 min}"
    assert info["channel"] == "Kitchen Amina"
    assert info["description"].startswith("Ingredients:")
    assert info["captionUrl"] == "https://www.youtube.com/api/timedtext?v=x&lang=fr"


def test_youtube_caption_url_must_stay_on_youtube():
    player = {"videoDetails": {"title": "t"}, "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [
        {"baseUrl": "https://evil.example/timedtext", "languageCode": "en"},
    ]}}}
    assert parse_youtube_page(_watch_page(player))["captionUrl"] is None


def test_youtube_page_without_player_data_is_rejected():
    with pytest.raises(ImportError_):
        parse_youtube_page("<html><body>consent</body></html>")


def test_transcript_xml_to_text():
    xml = (
        '<?xml version="1.0" encoding="utf-8" ?><transcript>'
        '<text start="0" dur="2">Crack &amp;amp; whisk four eggs</text>'
        '<text start="2" dur="3">then add\nthe tomatoes</text></transcript>'
    )
    assert parse_transcript_xml(xml) == "Crack & whisk four eggs then add the tomatoes"


def test_social_page_takes_the_longest_caption():
    caption = "Garlic butter pasta 🍝 200g spaghetti, 3 cloves garlic, 40g butter, parsley. Boil, toss, serve!"
    html = (
        '<html><head><meta property="og:title" content="Chef Sam on TikTok">'
        '<meta name="description" content="Watch more videos">'
        f'<meta property="og:description" content="{caption}"></head></html>'
    )
    info = parse_social_page(html, "https://www.tiktok.com/@chef/video/1")
    assert info["caption"] == caption
    assert info["title"] == "Chef Sam on TikTok"
    assert info["site"] == "tiktok.com"
    assert len(caption) >= MIN_CAPTION_CHARS


def test_social_page_reads_tiktok_embedded_caption():
    data = {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"itemInfo": {"itemStruct": {
        "desc": "One-pan lemon chicken: 4 thighs, 1 lemon, 2 tbsp olive oil, salt. Roast 35 min at 200C.",
        "author": {"uniqueId": "chefsam", "nickname": "Chef Sam"},
    }}}}}
    html = f'<html><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(data)}</script></html>'
    info = parse_social_page(html, "https://www.tiktok.com/@chefsam/video/1")
    assert info["caption"].startswith("One-pan lemon chicken")
    assert info["author"] == "Chef Sam"


def test_source_texts():
    yt = youtube_source_text({"title": "Soup", "author": "Ann", "description": "", "transcript": "chop the onion"})
    assert "Video title: Soup" in yt and "Transcript" in yt and "Video description" not in yt
    social = social_source_text({"title": "", "author": "Sam", "caption": "recipe text"})
    assert social == "Posted by: Sam\n\nCaption:\nrecipe text"


def test_recipe_links_skip_shops_and_social_sites():
    from app.import_video import recipe_links

    text = (
        "Full recipe: https://www.bbcgoodfood.com/recipes/lemon-tart. Gear https://amzn.to/x, "
        "https://linktr.ee/me (https://myblog.com/tart) https://www.instagram.com/me https://a.com/1 https://b.com/2"
    )
    assert recipe_links(text) == ["https://www.bbcgoodfood.com/recipes/lemon-tart", "https://myblog.com/tart", "https://a.com/1"]
    assert recipe_links("") == []


def test_transcript_library_failure_falls_back_to_empty(monkeypatch):
    import youtube_transcript_api

    from app import import_video

    class Blocked:
        def fetch(self, *a, **k):
            raise youtube_transcript_api.RequestBlocked("dQw4w9WgXcQ")

        def list(self, *a, **k):
            raise youtube_transcript_api.RequestBlocked("dQw4w9WgXcQ")

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", Blocked)
    assert import_video.fetch_transcript_text("dQw4w9WgXcQ") == ""


def test_transcript_library_text_is_joined(monkeypatch):
    import youtube_transcript_api

    from app import import_video

    class Snippet:
        def __init__(self, text):
            self.text = text

    class Api:
        def fetch(self, video_id, languages):
            assert languages[0] == "fr"
            return [Snippet("Bonjour,"), Snippet("  on prépare  "), Snippet("une tarte.")]

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", Api)
    assert import_video.fetch_transcript_text("dQw4w9WgXcQ", "fr") == "Bonjour, on prépare une tarte."


def test_blocked_youtube_page_falls_back_to_oembed(monkeypatch):
    from app import import_video
    from app.import_url import ImportError_

    calls = []

    def fake_fetch_text(url, **kw):
        calls.append(url)
        if "/watch" in url:
            raise ImportError_("The page answered with an error (429)")
        return url, '{"title": "Lemon tart in 60 seconds", "author_name": "Chef Lina"}'

    monkeypatch.setattr(import_video, "fetch_text", fake_fetch_text)
    monkeypatch.setattr(import_video, "fetch_transcript_text", lambda video_id, language="en": "")
    info = import_video.fetch_youtube("https://youtu.be/JidhKrTxt7Q?si=O4U8DqPMu6MD98li")
    assert info["url"] == "https://www.youtube.com/watch?v=JidhKrTxt7Q"
    assert (info["title"], info["author"], info["description"], info["transcript"]) == ("Lemon tart in 60 seconds", "Chef Lina", "", "")
    assert calls[1].startswith("https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DJidhKrTxt7Q")


def test_youtube_with_nothing_readable_still_returns_its_link(monkeypatch):
    from app import import_video
    from app.import_url import ImportError_

    def blocked(url, **kw):
        raise ImportError_("Couldn't load that page")

    monkeypatch.setattr(import_video, "fetch_text", blocked)
    monkeypatch.setattr(import_video, "fetch_transcript_text", lambda video_id, language="en": "")
    info = import_video.fetch_youtube("https://www.youtube.com/shorts/JidhKrTxt7Q")
    assert info["url"] == "https://www.youtube.com/watch?v=JidhKrTxt7Q" and info["title"] == ""


def test_unavailable_youtube_video_still_fails(monkeypatch):
    from app import import_video
    from app.import_url import ImportError_

    monkeypatch.setattr(import_video, "fetch_text", lambda url, **kw: (url, 'var ytInitialPlayerResponse = {"playabilityStatus": {"status": "ERROR"}};'))
    with pytest.raises(ImportError_, match="That video isn't available"):
        import_video.fetch_youtube("https://youtu.be/JidhKrTxt7Q")
