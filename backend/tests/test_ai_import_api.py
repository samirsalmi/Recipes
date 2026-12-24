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

    def fake(images, language, client_bundle, model, effort):
        seen.update(count=len(images), model=model, effort=effort)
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
    assert seen == {"count": 2, "model": "gemini-3.5-flash-lite", "effort": "medium"}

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
