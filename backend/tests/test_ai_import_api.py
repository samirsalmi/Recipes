"""Video/photo import endpoints and the admin import settings (the AI call itself is faked)."""

import io

import pytest
from PIL import Image

from app import ai_draft
from app.config import settings
from app.models import UserRow
from app.routers import recipes as recipes_router

DRAFT = {"name": "Shakshuka", "ingredientLines": ["4 eggs", "1 onion"], "steps": ["Cook."], "isPublic": False}


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 100, 50)).save(buf, format="JPEG")
    return buf.getvalue()


def _make_admin(db, username):
    user = db.query(UserRow).filter_by(username=username).one()
    user.is_admin = True
    db.commit()


@pytest.fixture(autouse=True)
def reset_quota():
    ai_draft._usage.clear()  # in-memory counter outlives the per-test database
    yield


@pytest.fixture
def ai_key(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")


def test_video_and_photo_import_need_the_key(client, register, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    h = register("cook")
    res = client.post("/api/recipes/import-url", headers=h, json={"url": "https://youtu.be/dQw4w9WgXcQ"})
    assert res.status_code == 503
    res = client.post("/api/recipes/import-photo", headers=h, files=[("files", ("p.jpg", _jpeg(), "image/jpeg"))])
    assert res.status_code == 503


def test_photo_import_sends_pages_in_order_with_admin_model(client, register, db, ai_key, monkeypatch):
    seen = {}

    def fake(images, language, client_bundle, model, effort, fallback, attempt, backup=None):
        seen.update(count=len(images), model=model, effort=effort, fallback=fallback)
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_images", fake)
    admin_h = register("boss")
    _make_admin(db, "boss")
    res = client.put("/api/admin/ai-settings", headers=admin_h, json={
        "videoModel": "gemini-3.8-flash", "photoModel": "gemini-3.5-flash-lite", "effort": "medium", "maxPhotos": 2, "dailyLimit": 5,
    })
    assert res.status_code == 200, res.text

    h = register("cook")
    pages = [("files", (f"p{i}.jpg", _jpeg(), "image/jpeg")) for i in range(2)]
    res = client.post("/api/recipes/import-photo", headers=h, files=pages)
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "Shakshuka"
    assert seen == {"count": 2, "model": "gemini-3.5-flash-lite", "effort": "medium", "fallback": "gemini-3.5-flash-lite"}

    too_many = [("files", (f"p{i}.jpg", _jpeg(), "image/jpeg")) for i in range(3)]
    res = client.post("/api/recipes/import-photo", headers=h, files=too_many)
    assert res.status_code == 422
    assert res.json()["detail"] == "Too many photos"


def test_photo_import_rejects_other_files(client, register, ai_key):
    h = register("cook")
    res = client.post("/api/recipes/import-photo", headers=h, files=[("files", ("a.pdf", b"%PDF", "application/pdf"))])
    assert res.status_code == 400


def test_daily_limit_from_admin_settings(client, register, db, ai_key, monkeypatch):
    monkeypatch.setattr(recipes_router, "draft_from_images", lambda *a: DRAFT)
    admin_h = register("boss2")
    _make_admin(db, "boss2")
    client.put("/api/admin/ai-settings", headers=admin_h, json={
        "videoModel": "gemini-3.8-flash", "photoModel": "gemini-3.8-flash", "effort": "low", "maxPhotos": 5, "dailyLimit": 1,
    })
    h = register("limited")
    page = [("files", ("p.jpg", _jpeg(), "image/jpeg"))]
    assert client.post("/api/recipes/import-photo", headers=h, files=page).status_code == 200
    res = client.post("/api/recipes/import-photo", headers=h, files=page)
    assert res.status_code == 429
    assert res.json()["detail"] == "Daily import limit reached"


def test_admin_settings_are_admin_only_and_never_show_the_key(client, register, db, ai_key):
    h = register("cook")
    assert client.get("/api/admin/ai-settings", headers=h).status_code == 403
    admin_h = register("boss3")
    _make_admin(db, "boss3")
    res = client.get("/api/admin/ai-settings", headers=admin_h)
    assert res.status_code == 200
    body = res.json()
    assert body["settings"]["photoModel"] == "gemini-3.8-flash"
    assert body["keyConfigured"] is True
    assert "test-key" not in res.text
    bad = client.put("/api/admin/ai-settings", headers=admin_h, json={
        "videoModel": "gpt-4", "photoModel": "gemini-3.8-flash", "effort": "low", "maxPhotos": 5, "dailyLimit": 20,
    })
    assert bad.status_code == 422


def test_steps_keep_their_part(client, register):
    h = register("baker")
    res = client.post("/api/recipes", headers=h, json={
        "name": "Lemon tart",
        "ingredients": [{"name": "flour", "group": "Crust"}, {"name": "lemon juice", "group": "Lemon cream"}],
        "steps": [
            {"text": "Rub the butter into the flour.", "group": "Crust"},
            {"text": "Whisk the cream until thick.", "group": "Lemon cream"},
            {"text": "Fill and chill."},
        ],
    })
    assert res.status_code in (200, 201), res.text
    steps = client.get(f"/api/recipes/{res.json()['id']}", headers=h).json()["steps"]
    assert [s.get("group") for s in steps] == ["Crust", "Lemon cream", None]


def test_recipe_photo_upload_shrinks_camera_photos(client, register, monkeypatch):
    from app.routers import images as images_router

    sent = {}

    def fake_upload(data, **kwargs):
        with Image.open(io.BytesIO(data)) as img:
            sent.update(format=img.format, size=img.size)
        return {"secure_url": "https://res.cloudinary.com/demo/image/upload/x.avif"}

    monkeypatch.setattr(images_router.cloudinary.uploader, "upload", fake_upload)
    h = register("photographer")
    buf = io.BytesIO()
    Image.new("RGB", (4000, 3000), (120, 80, 40)).save(buf, format="JPEG")
    # a camera photo sent with no type, as some phone browsers do
    res = client.post("/api/images", headers=h, files={"file": ("photo", buf.getvalue(), "application/octet-stream")})
    assert res.status_code == 200, res.text
    assert sent == {"format": "JPEG", "size": (2560, 1920)}


def test_recipe_photo_upload_reports_storage_failure(client, register, monkeypatch):
    from app.routers import images as images_router

    def broken(*a, **k):
        raise RuntimeError("Invalid Signature")

    monkeypatch.setattr(images_router.cloudinary.uploader, "upload", broken)
    h = register("photographer2")
    res = client.post("/api/images", headers=h, files={"file": ("p.jpg", _jpeg(), "image/jpeg")})
    assert res.status_code == 502
    assert res.json()["detail"] == "Photo storage isn't working"



def test_busy_import_tells_the_app_which_try_is_next(client, register, ai_key, monkeypatch):
    def busy(images, language, client_bundle, model, effort, fallback, attempt, backup=None):
        if attempt < 3:
            raise ai_draft.AiBusy(next_attempt=attempt + 1, retry_after=1.0, next_is_backup=attempt + 1 >= 3)
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_images", busy)
    h = register("patient")
    page = [("files", ("p.jpg", _jpeg(), "image/jpeg"))]
    res = client.post("/api/recipes/import-photo?attempt=2", headers=h, files=page)
    assert res.status_code == 503
    assert res.json() == {
        "detail": "The AI is busy, try again in a minute", "nextAttempt": 3, "retryAfter": 1.0,
        "nextIsBackup": True, "nextProvider": "gemini", "nextStage": "text",
    }
    res = client.post("/api/recipes/import-photo?attempt=3", headers=h, files=page)
    assert res.status_code == 200


def test_only_finished_imports_count_toward_the_daily_limit(client, register, db, ai_key, monkeypatch):
    calls = {"n": 0}

    def flaky(images, language, client_bundle, model, effort, fallback, attempt, backup=None):
        calls["n"] += 1
        if calls["n"] % 2:
            raise ai_draft.AiBusy(next_attempt=attempt + 1, retry_after=1.0)
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_images", flaky)
    admin_h = register("boss4")
    _make_admin(db, "boss4")
    client.put("/api/admin/ai-settings", headers=admin_h, json={
        "videoModel": "gemini-3.8-flash", "photoModel": "gemini-3.8-flash", "effort": "low", "maxPhotos": 5, "dailyLimit": 1,
    })
    h = register("counted")
    page = [("files", ("p.jpg", _jpeg(), "image/jpeg"))]
    assert client.post("/api/recipes/import-photo?attempt=0", headers=h, files=page).status_code == 503
    assert client.post("/api/recipes/import-photo?attempt=1", headers=h, files=page).status_code == 200
    assert client.post("/api/recipes/import-photo?attempt=0", headers=h, files=page).status_code == 429


def test_owner_admin_migration_sql(client, register, db):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "m0007", Path(__file__).parent.parent / "migrations" / "versions" / "0007_make_owner_admin.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    register("samir.salmi")
    register("someone")
    db.execute(m.MAKE_ADMIN, {"username": m.OWNER_USERNAME})
    db.commit()
    admins = {u.username: u.is_admin for u in db.query(UserRow).all()}
    assert admins == {"samir.salmi": True, "someone": False}


def test_admin_can_pick_or_turn_off_the_backup_provider(client, register, db, ai_key, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "mistral_api_key", "")
    h = register("boss")
    db.query(UserRow).filter(UserRow.username == "boss").update({"is_admin": True})
    db.commit()
    res = client.get("/api/admin/ai-settings", headers=h).json()
    assert res["settings"]["backupModel"] == "mistral-small-latest"
    assert res["backupKeyConfigured"] is False
    assert [m["id"] for m in res["backupModelOptions"]] == ["mistral-small-latest", "ministral-14b-latest"]
    body = {**res["settings"], "backupModel": "ministral-14b-latest"}
    assert client.put("/api/admin/ai-settings", headers=h, json=body).json()["settings"]["backupModel"] == "ministral-14b-latest"
    body["backupModel"] = ""
    assert client.put("/api/admin/ai-settings", headers=h, json=body).json()["settings"]["backupModel"] == ""
    body["backupModel"] = "gpt-anything"
    assert client.put("/api/admin/ai-settings", headers=h, json=body).status_code == 422


@pytest.mark.parametrize(("key", "expected"), [("", None), ("mistral-test-key", "mistral-small-latest")])
def test_backup_is_used_only_with_its_key(client, register, ai_key, monkeypatch, key, expected):
    from app.config import settings

    monkeypatch.setattr(settings, "mistral_api_key", key)
    seen = {}

    def fake(images, language, client_bundle, model, effort, fallback, attempt, backup=None):
        seen["backup"] = backup
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_images", fake)
    h = register(f"cook{len(key)}")
    res = client.post("/api/recipes/import-photo", headers=h, files=[("files", ("p.jpg", _jpeg(), "image/jpeg"))])
    assert res.status_code == 200
    assert seen["backup"] == expected


YT = "https://youtu.be/dQw4w9WgXcQ"
YT_INFO = {
    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "Lemon tart", "author": "Chef",
    "description": "My favourite tart.", "transcript": "",
}


def _youtube(monkeypatch, **info):
    monkeypatch.setattr(recipes_router, "fetch_youtube", lambda url, language="en": {**YT_INFO, **info})


def test_caption_recipe_link_is_used_before_any_ai(client, register, ai_key, monkeypatch):
    _youtube(monkeypatch, description="Full recipe: https://cooking.example.com/lemon-tart and my shop https://amzn.to/abc")
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return url, "<html></html>"

    monkeypatch.setattr(recipes_router, "fetch_html", fake_fetch)
    monkeypatch.setattr(recipes_router, "parse_recipe_html", lambda html, url: {**DRAFT, "name": "Lemon tart from the blog"})
    monkeypatch.setattr(recipes_router, "draft_from_text", lambda *a, **k: pytest.fail("AI should not run"))
    res = client.post("/api/recipes/import-url", headers=register("linker"), json={"url": YT})
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "Lemon tart from the blog"
    assert fetched == ["https://cooking.example.com/lemon-tart"]


def test_youtube_text_first_then_watches_when_no_recipe(client, register, ai_key, monkeypatch):
    _youtube(monkeypatch, transcript="Hi everyone, today we cook. Mix, bake, done.")
    calls = []

    def text_draft(text, source, language, bundle, model, effort, fallback, attempt, backup=None):
        calls.append(("text", model, attempt))
        raise ai_draft.ImportError_(ai_draft.NO_RECIPE_VIDEO)

    def watch_draft(video, source, language, bundle, model, effort, fallback, attempt):
        calls.append(("watch", model, attempt, video.uri))
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_text", text_draft)
    monkeypatch.setattr(recipes_router, "draft_from_video", watch_draft)
    res = client.post("/api/recipes/import-url", headers=register("watcher"), json={"url": YT})
    assert res.status_code == 200, res.text
    assert calls == [
        ("text", "gemini-3.5-flash-lite", 0),
        ("watch", "gemini-3.8-flash", 0, "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ]


def test_youtube_without_words_is_watched_straight_away_and_busy_says_watch(client, register, ai_key, monkeypatch):
    _youtube(monkeypatch, description="", transcript="")

    def watch_draft(video, source, language, bundle, model, effort, fallback, attempt):
        if attempt == 0:
            raise ai_draft.AiBusy(next_attempt=1, retry_after=1.0)
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_text", lambda *a, **k: pytest.fail("nothing to read"))
    monkeypatch.setattr(recipes_router, "draft_from_video", watch_draft)
    h = register("silent")
    res = client.post("/api/recipes/import-url", headers=h, json={"url": YT})
    assert res.status_code == 503
    assert res.json()["nextStage"] == "watch" and res.json()["nextAttempt"] == 1
    res = client.post("/api/recipes/import-url?attempt=1&stage=watch", headers=h, json={"url": YT})
    assert res.status_code == 200, res.text


def test_watching_can_be_turned_off(client, register, db, ai_key, monkeypatch):
    admin_h = register("boss2")
    _make_admin(db, "boss2")
    settings_now = client.get("/api/admin/ai-settings", headers=admin_h).json()["settings"]
    assert client.put("/api/admin/ai-settings", headers=admin_h, json={**settings_now, "watchModel": ""}).status_code == 200
    _youtube(monkeypatch, transcript="Some words but no recipe here at all, just chatting away.")
    monkeypatch.setattr(recipes_router, "draft_from_text", lambda *a, **k: (_ for _ in ()).throw(ai_draft.ImportError_(ai_draft.NO_RECIPE_VIDEO)))
    monkeypatch.setattr(recipes_router, "draft_from_video", lambda *a, **k: pytest.fail("watching is off"))
    res = client.post("/api/recipes/import-url", headers=register("nowatch"), json={"url": YT})
    assert res.status_code == 422 and res.json()["detail"] == "No recipe found in that video"
    res = client.post("/api/recipes/import-video-file", headers=register("nowatch2"), files={"file": ("a.mp4", b"vid", "video/mp4")})
    assert res.status_code == 422 and res.json()["detail"] == "Watching videos is turned off"


def test_social_links_never_watch_the_video(client, register, ai_key, monkeypatch):
    monkeypatch.setattr(recipes_router, "fetch_social", lambda url: {
        "url": url, "title": "", "author": "", "site": "tiktok.com", "caption": "Lemon tart " * 10,
    })
    monkeypatch.setattr(recipes_router, "draft_from_text", lambda *a, **k: (_ for _ in ()).throw(ai_draft.ImportError_(ai_draft.NO_RECIPE_VIDEO)))
    monkeypatch.setattr(recipes_router, "draft_from_video", lambda *a, **k: pytest.fail("never download social videos"))
    res = client.post("/api/recipes/import-url", headers=register("tiktoker"), json={"url": "https://www.tiktok.com/@a/video/1"})
    assert res.status_code == 422 and res.json()["detail"] == "No recipe found in that video"


def test_video_file_import(client, register, db, ai_key, monkeypatch):
    seen = {}

    def watch_draft(video, source, language, bundle, model, effort, fallback, attempt):
        seen.update(mime=video.mime_type, size=len(video.data), model=model)
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_video", watch_draft)
    h = register("filmer")
    res = client.post("/api/recipes/import-video-file", headers=h, files={"file": ("clip.mov", b"x" * 1000, "video/quicktime")})
    assert res.status_code == 200, res.text
    assert seen == {"mime": "video/mov", "size": 1000, "model": "gemini-3.8-flash"}
    # Untyped upload: the file name decides.
    res = client.post("/api/recipes/import-video-file", headers=h, files={"file": ("clip.mp4", b"x", "application/octet-stream")})
    assert res.status_code == 200 and seen["mime"] == "video/mp4"
    res = client.post("/api/recipes/import-video-file", headers=h, files={"file": ("notes.txt", b"x", "text/plain")})
    assert res.status_code == 400 and res.json()["detail"] == "Unsupported video format"

    admin_h = register("boss3")
    _make_admin(db, "boss3")
    current = client.get("/api/admin/ai-settings", headers=admin_h).json()["settings"]
    assert client.put("/api/admin/ai-settings", headers=admin_h, json={**current, "maxVideoMb": 1}).status_code == 200
    res = client.post("/api/recipes/import-video-file", headers=h, files={"file": ("big.mp4", b"x" * (1024 * 1024 + 1), "video/mp4")})
    assert res.status_code == 413 and res.json()["detail"] == "Video is too large"


def test_import_limits_follow_admin_settings(client, register, db, ai_key):
    h = register("limits")
    assert client.get("/api/recipes/import-limits", headers=h).json() == {
        "maxPhotos": 5, "maxVideoMb": 50, "maxVideoSeconds": 180, "watchVideos": True,
    }
    admin_h = register("boss4")
    _make_admin(db, "boss4")
    current = client.get("/api/admin/ai-settings", headers=admin_h).json()["settings"]
    client.put("/api/admin/ai-settings", headers=admin_h, json={**current, "watchModel": "", "maxVideoSeconds": 60})
    limits = client.get("/api/recipes/import-limits", headers=h).json()
    assert limits["watchVideos"] is False and limits["maxVideoSeconds"] == 60


def test_blocked_youtube_page_is_watched_from_its_link(client, register, ai_key, monkeypatch):
    from app import import_video
    from app.import_url import ImportError_

    def blocked(url, **kw):
        raise ImportError_("The page answered with an error (429)")

    monkeypatch.setattr(import_video, "fetch_text", blocked)
    monkeypatch.setattr(import_video, "fetch_transcript_text", lambda video_id, language="en": "")
    seen = {}

    def watch_draft(video, source, language, bundle, model, effort, fallback, attempt):
        seen["uri"] = video.uri
        return DRAFT

    monkeypatch.setattr(recipes_router, "draft_from_text", lambda *a, **k: pytest.fail("nothing to read"))
    monkeypatch.setattr(recipes_router, "draft_from_video", watch_draft)
    res = client.post("/api/recipes/import-url", headers=register("shorts"), json={"url": "https://youtu.be/JidhKrTxt7Q?si=O4U8DqPMu6MD98li"})
    assert res.status_code == 200, res.text
    assert seen["uri"] == "https://www.youtube.com/watch?v=JidhKrTxt7Q"
