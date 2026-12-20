"""Private visit photos. Never expose a bucket or object key to other users."""
import logging
from uuid import uuid4
from django.core.files.storage import storages
from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)
MAX_PHOTO_BYTES = 5 * 1024 * 1024

def save_photo(upload):
    if not 0 < upload.size <= MAX_PHOTO_BYTES:
        raise ValidationError("照片必須小於 5 MB。")
    signature = upload.read(12)
    upload.seek(0)
    if signature.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = "png"
    elif signature.startswith(b"\xff\xd8\xff"):
        extension = "jpg"
    else:
        raise ValidationError("只接受 JPG 或 PNG 照片。")
    return storages["user_uploads"].save(f"visit-photos/{uuid4().hex}.{extension}", upload)

def remove_photo(key):
    if key:
        try:
            storages["user_uploads"].delete(key)
        except Exception:
            logger.warning("Visit photo cleanup failed; retry via storage administration.")
