"""Admin-only app settings (`require_admin`) for the video and photo recipe imports: the Gemini
model per import kind, how hard it thinks, pages per photo import and imports per account per
day. Saved in the `app_settings` row "ai_import"; backend/.env gives the defaults. The API key
itself stays in backend/.env: it is never returned or editable here."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..ai_backup import BACKUP_MODEL_IDS, BACKUP_MODEL_OPTIONS, backup_configured
from ..ai_draft import MODEL_IDS, MODEL_OPTIONS, SETTINGS_KEY, ai_configured, defaults, effective_settings
from ..database import get_db
from ..models import AppSettingRow, UserRow
from ..schemas import AiSettingsIn
from ..security import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"])


def ai_settings_out(row: AppSettingRow | None) -> dict:
    return {
        "settings": effective_settings(row.value if row else None),
        "defaults": defaults(),
        "modelOptions": MODEL_OPTIONS,
        "keyConfigured": ai_configured(),
        "backupModelOptions": BACKUP_MODEL_OPTIONS,
        "backupKeyConfigured": backup_configured(),
    }


@router.get("/ai-settings")
def get_ai_settings(db: Session = Depends(get_db), admin: UserRow = Depends(require_admin)):
    return ai_settings_out(db.get(AppSettingRow, SETTINGS_KEY))


@router.put("/ai-settings")
def update_ai_settings(body: AiSettingsIn, db: Session = Depends(get_db), admin: UserRow = Depends(require_admin)):
    if body.videoModel not in MODEL_IDS or body.photoModel not in MODEL_IDS or body.fallbackModel not in MODEL_IDS | {"", None} \
            or body.watchModel not in MODEL_IDS | {"", None}:
        raise HTTPException(status_code=422, detail="Unknown model")
    if body.backupModel not in BACKUP_MODEL_IDS | {"", None}:
        raise HTTPException(status_code=422, detail="Unknown model")
    value = body.model_dump(exclude_none=True)
    row = db.get(AppSettingRow, SETTINGS_KEY)
    if row is None:
        row = AppSettingRow(key=SETTINGS_KEY, value=value, updated_by=admin.id)
        db.add(row)
    else:
        row.value = value
        row.updated_by = admin.id
    db.commit()
    db.refresh(row)
    return ai_settings_out(row)
