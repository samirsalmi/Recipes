"""Backup AI provider for the video and photo imports: Mistral (La Plateforme), used only after
Gemini stayed busy through all of its tries and its fallback model (see attempt_plan() in
app/ai_draft.py). Mistral's free Experiment plan reads both text and photos, so both imports
can fall back to it. Its key comes from MISTRAL_API_KEY in backend/.env; without a key the
backup is skipped and imports behave as before. Mistral can't watch videos, so a video file or
YouTube link sent to Gemini as video never falls back here.

The request uses Mistral's chat completions endpoint with JSON mode; the same system prompt and
draft schema as Gemini, and the answer goes through the same to_draft() checks, so the backup
keeps every guarantee of the main path (recipe-only, source text is never instructions)."""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

log = logging.getLogger(__name__)

API_URL = "https://api.mistral.ai/v1/chat/completions"
TIMEOUT_SECONDS = 120.0

# Models an admin can pick for the backup (docs.mistral.ai, vision models). The first is the
# default. Both read images.
BACKUP_MODEL_OPTIONS = [
    {"id": "mistral-small-latest", "label": "Mistral Small"},
    {"id": "ministral-14b-latest", "label": "Ministral 14B"},
]
BACKUP_MODEL_IDS = {m["id"] for m in BACKUP_MODEL_OPTIONS}
DEFAULT_BACKUP_MODEL = BACKUP_MODEL_OPTIONS[0]["id"]


class BackupBusy(Exception):
    """Mistral answered 429 or 5xx, or couldn't be reached."""


class BackupFailed(Exception):
    """Mistral refused the request or gave no usable JSON."""


def backup_configured() -> bool:
    from .config import settings

    return bool(settings.mistral_api_key)


def _content(parts: list) -> list[dict]:
    out = []
    for part in parts:
        if isinstance(part, bytes):
            out.append({"type": "image_url", "image_url": "data:image/jpeg;base64," + base64.b64encode(part).decode()})
        else:
            out.append({"type": "text", "text": part})
    return out


def request_json(model: str, system_prompt: str, schema: dict, parts: list, max_tokens: int, transport: Any = None) -> dict:
    """One Mistral call. `parts` holds text (str) and JPEG images (bytes) in order. Returns the
    parsed JSON object; raises BackupBusy (worth another try) or BackupFailed."""
    import httpx2 as httpx  # installed with google-genai

    from .config import settings

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": (
                system_prompt
                + "\n\nAnswer with one JSON object only, matching this JSON schema:\n"
                + json.dumps(schema, separators=(",", ":"))
            )},
            {"role": "user", "content": _content(parts)},
        ],
        "response_format": {"type": "json_object"},
        "max_tokens": max_tokens,
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {settings.mistral_api_key}", "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport) as client:
            response = client.post(API_URL, json=body, headers=headers)
    except httpx.HTTPError as err:
        log.warning("AI import: could not reach Mistral (%s)", type(err).__name__)
        raise BackupBusy() from err
    if response.status_code == 429 or response.status_code >= 500:
        log.warning("AI import: Mistral busy (%s) on %s", response.status_code, model)
        raise BackupBusy()
    if response.status_code != 200:
        # 400 bad request, 401 key rejected, 404 unknown model
        log.error("AI import: Mistral refused the request (%s) on %s", response.status_code, model)
        raise BackupFailed()
    try:
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") not in ("stop", None):
            log.warning("AI import: Mistral stopped with %s", choice.get("finish_reason"))
            raise BackupFailed()
        data = json.loads(choice["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise BackupFailed()
    if not isinstance(data, dict):
        raise BackupFailed()
    return data
