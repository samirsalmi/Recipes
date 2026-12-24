import hashlib
import logging
import urllib.request
from urllib.parse import urlparse

import cloudinary.uploader
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from .. import cloudinary_client  # noqa: F401 - configures the cloudinary SDK on import
from ..cache import cache_get_bytes, cache_set_bytes
from ..import_photo import (
    ALLOWED_CONTENT_TYPES,
    MAX_UPLOAD_BYTES,
    UNSUPPORTED,
    UNTYPED_CONTENT_TYPES,
    UPLOAD_EDGE,
    normalize_image,
)
from ..import_url import ImportError_
from ..models import UserRow
from ..security import get_current_user

router = APIRouter(prefix="/api/images", tags=["images"])

STORAGE_FAILED = "Photo storage isn't working"
logger = logging.getLogger(__name__)


@router.get("/proxy")
def proxy_image(url: str, request: Request):
    """Dev-only helper: lets a phone on the PC's hotspot load Cloudinary photos through the
    PC (Redis-cached) instead of reaching Cloudinary itself. Restricted to Cloudinary image
    URLs so it can't be used as an open proxy."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "res.cloudinary.com" or "/image/upload/" not in parsed.path:
        raise HTTPException(status_code=400, detail="Only Cloudinary image URLs can be proxied")

    accept = request.headers.get("accept", "")
    wants_avif = "image/avif" in accept
    key = "img:" + hashlib.sha256(f"{url}|{wants_avif}".encode()).hexdigest()
    cached = cache_get_bytes(key)
    if cached is None:
        req = urllib.request.Request(url, headers={"Accept": accept or "image/*"})
        try:
            with urllib.request.urlopen(req, timeout=15) as upstream:
                content_type = upstream.headers.get("Content-Type", "image/jpeg")
                cached = content_type.encode() + b"\n" + upstream.read()
        except OSError:
            raise HTTPException(status_code=502, detail="Could not fetch image")
        cache_set_bytes(key, cached)
    content_type, _, body = cached.partition(b"\n")
    return Response(
        content=body,
        media_type=content_type.decode(),
        headers={"Cache-Control": "public, max-age=86400", "Vary": "Accept"},
    )


@router.post("")
async def upload_image(file: UploadFile, current_user: UserRow = Depends(get_current_user)):
    """A recipe photo -> Cloudinary (stored as AVIF). Phone camera photos (large JPEGs, HEIC,
    sometimes sent with no type) are rotated upright and shrunk to UPLOAD_EDGE px first, which
    also keeps them under Cloudinary's upload size limit."""
    if (file.content_type or "") not in ALLOWED_CONTENT_TYPES | UNTYPED_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail=UNSUPPORTED)

    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        jpeg = await run_in_threadpool(normalize_image, contents, UPLOAD_EDGE, 90)
    except ImportError_ as err:
        raise HTTPException(status_code=400, detail=str(err))

    try:
        result = cloudinary.uploader.upload(
            jpeg,
            folder="recipe-manager",
            resource_type="image",
            format="avif",  # stored as AVIF regardless of the uploaded format
        )
    except Exception:
        # Usually missing or wrong CLOUDINARY_* settings (a wrong secret reads "Invalid Signature").
        logger.exception("Cloudinary upload failed")
        raise HTTPException(status_code=502, detail=STORAGE_FAILED)
    return {"url": result["secure_url"]}
