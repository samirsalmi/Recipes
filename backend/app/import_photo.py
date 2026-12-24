"""Photos of a recipe (cookbook page, handwritten card, screenshot) for the AI import.

`prepare_photo()` checks that the upload really is an image, applies the camera's rotation,
shrinks it to `MAX_EDGE` px on the long side (the model doesn't use more) and re-encodes it as
JPEG, so every photo sent on is small and in one format. Nothing is stored.
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from .import_url import ImportError_

MAX_PHOTOS = 5  # default pages per import; an admin can change it (app/ai_draft.py)
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # same cap and message as POST /api/images
MAX_EDGE = 1568
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

UNSUPPORTED = "Unsupported image type"
TOO_LARGE = "Image is too large (max 8MB)"
TOO_MANY = "Too many photos"
UNREADABLE = "Couldn't read that photo"

Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse decompression bombs early


def prepare_photo(data: bytes) -> bytes:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImportError_(TOO_LARGE)
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            img.thumbnail((MAX_EDGE, MAX_EDGE))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ImportError_(UNREADABLE)
