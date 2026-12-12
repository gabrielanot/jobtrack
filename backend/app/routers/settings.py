"""Settings the user manages from the app: the Anthropic API key."""

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import user_settings
from ..ats_service import check_api_key, credentials_source, is_configured
from ..config import ANTHROPIC_MODEL
from ..database import db

router = APIRouter(prefix="/api/settings", tags=["settings"])


class APIKeyUpdate(BaseModel):
    api_key: str = Field(..., min_length=1, max_length=500)


def _current() -> dict:
    saved = user_settings.saved_api_key()
    return {
        "ai": {
            "configured": is_configured(),
            "source": credentials_source(),
            # Enough to recognize the key, never the key itself.
            "key_ending": saved[-4:] if saved else None,
            "model": ANTHROPIC_MODEL,
        },
        "data_folder": str(Path(db.db_path).resolve().parent),
    }


@router.get("")
def get_settings():
    """Get the AI setup and where the data is stored"""
    return _current()


@router.put("/api-key")
def save_api_key(update: APIKeyUpdate):
    """Check an Anthropic API key with Anthropic and save it"""
    api_key = update.api_key.strip()
    verified = check_api_key(api_key)
    user_settings.save_api_key(api_key)
    return {**_current(), "verified": verified}


@router.delete("/api-key")
def forget_api_key():
    """Remove the saved API key"""
    user_settings.forget_api_key()
    return _current()
