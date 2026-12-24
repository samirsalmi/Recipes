"""Photos of a recipe (cookbook page, handwritten card, screenshot) for the AI import.

`prepare_photo()` checks that the upload really is an image (JPEG, PNG, WebP, GIF or a phone's
HEIC/HEIF, through pillow-heif), applies the camera's rotation,
shrinks it to `MAX_EDGE` px on the long side (the model doesn't use more) and re-encodes it as
JPEG, so every photo sent on is small and in one format. Nothing is stored.
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from .import_url import ImportError_

try:  # iPhone and many Android cameras save HEIC/HEIF photos
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover - optional at runtime; JPEG/PNG/WebP still work
    pass

MAX_PHOTOS = 5  # default pages per import; an admin can change it (app/ai_draft.py)
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # phone camera photos run to 10-20 MB; they are shrunk here
MAX_EDGE = 1568
UPLOAD_EDGE = 2560  # recipe photos (POST /api/images) before Cloudinary stores them as AVIF
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "image/heif"}
# Some phone browsers send a camera photo with no type, or a generic one; Pillow then decides.
UNTYPED_CONTENT_TYPES = {"", "application/octet-stream"}

UNSUPPORTED = "Unsupported image type"
TOO_LARGE = "Image is too large (max 25MB)"
TOO_MANY = "Too many photos"
UNREADABLE = "Couldn't read that photo"

Image.MAX_IMAGE_PIXELS = 120_000_000  # 108 MP phone cameras pass; bigger files are refused


def normalize_image(data: bytes, max_edge: int, quality: int = 85) -> bytes:
    """Any photo Pillow can open -> an upright RGB JPEG at most `max_edge` px on its long side."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImportError_(TOO_LARGE)
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.draft("RGB", (max_edge * 2, max_edge * 2))  # JPEG: decode at a reduced size
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            img.thumbnail((max_edge, max_edge))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=quality)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ImportError_(UNREADABLE)


def prepare_photo(data: bytes) -> bytes:
    return normalize_image(data, MAX_EDGE)
