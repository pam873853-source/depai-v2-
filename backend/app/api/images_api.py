"""Menyajikan gambar hasil generate (hanya untuk pemiliknya)."""
from fastapi import APIRouter
from fastapi.responses import Response

from app.api.deps import CurrentUser
from app.core.errors import DepaiError
from app.database import db

router = APIRouter(prefix="/api/images", tags=["images"])


@router.get("/{image_id}")
async def get_image(image_id: str, download: bool = False, user=CurrentUser):
    try:
        row = await db.fetch_one("SELECT mime_type, data, prompt FROM generated_images WHERE id=%s AND user_id=%s", image_id, user["id"])
    except Exception:
        row = None
    if not row:
        raise DepaiError("Gambar tidak ditemukan", code="not_found", status_code=404)
    ext = row["mime_type"].split("/")[-1].replace("jpeg", "jpg")
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="depai-{image_id[:8]}.{ext}"'
    return Response(bytes(row["data"]), media_type=row["mime_type"], headers=headers)
