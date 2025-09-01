from fastapi import APIRouter, Depends, status, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from pathlib import Path
import uuid

from db.database import get_db
from models.user import User
from models.video import Video
from utils.auth import get_current_user

router = APIRouter()

VIDEO_DIR = Path("public") / "videos"
ALLOWED_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024

@router.post("/user/{user_id}/video", status_code=status.HTTP_201_CREATED, response_model=dict)
async def create_video_for_user(
    user_id: int,
    name: str = Form(...),
    source: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"message": "Forbidden"}
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"message": "Not found"}
        )

    errors = []
    if not name or not name.strip():
        errors.append("Le champ 'name' est obligatoire.")
    if not source or not source.filename:
        errors.append("Aucun fichier reçu dans 'source'.")
    if errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001, "data": errors}
        )

    ext = Path(source.filename).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10002, "data": [f"Extension non autorisée: {ext}"]}
        )
    if source.content_type and not source.content_type.startswith("video/"):
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10003, "data": [f"Type MIME invalide: {source.content_type}"]}
        )

    user_dir = VIDEO_DIR / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex}{ext}"
    disk_path = user_dir / unique_name

    bytes_written = 0
    with disk_path.open("wb") as f:
        while True:
            chunk = await source.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
            bytes_written += len(chunk)
            if bytes_written > MAX_FILE_BYTES:
                try:
                    disk_path.unlink(missing_ok=True)
                except Exception:
                    pass
                raise HTTPException(
                    status_code=400,
                    detail={"message": "Bad Request", "code": 10004, "data": ["Fichier trop volumineux"]}
                )

    public_path = f"/public/videos/{user_id}/{unique_name}"

    video = Video(
        name=name,
        source=public_path,
        user_id=user.id,
        enabled=True,
        view=0,
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    format_payload = {
        "1080": "",
        "720": "",
        "480": "",
        "360": "",
        "240": "",
        "144": ""
    }

    return {
        "message": "OK",
        "data": {
            "id": video.id,
            "source": video.source,
            "created_at": video.created_at,
            "views": video.view,
            "enabled": video.enabled,
            "user": {
                "id": user.id,
                "username": user.username,
                "pseudo": user.pseudo,
                "created_at": user.created_at,
                "email": user.email,
            },
            "format": format_payload
        }
    }
