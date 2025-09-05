from fastapi import (
    APIRouter, Depends, status, HTTPException,
    UploadFile, File, Form, Query
)
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc
from typing import Optional, List
from pathlib import Path
import uuid
import math

from db.database import get_db
from models.user import User
from models.video import Video
from models.video_format import VideoFormat
from utils.auth import get_current_user

router = APIRouter()

VIDEO_DIR = Path("public") / "videos"
ALLOWED_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024

def _format_dict_from_video(video: Video) -> dict:
    """Construit l'objet 'format' attendu avec les 6 clés, vides si manquantes."""
    fm = {vf.code: vf.uri for vf in (video.formats or [])}
    return {
        "1080": fm.get("1080", ""),
        "720":  fm.get("720",  ""),
        "480":  fm.get("480",  ""),
        "360":  fm.get("360",  ""),
        "240":  fm.get("240",  ""),
        "144":  fm.get("144",  ""),
    }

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
            "format": _format_dict_from_video(video)
        }
    }

@router.get("/videos", status_code=status.HTTP_200_OK, response_model=dict)
def list_videos(
    name: Optional[str] = Query(None, description="Filtre partiel sur le nom de la vidéo"),
    user: Optional[str] = Query(None, description="Filtre par user id (int) ou username (string - contient)"),
    duration: Optional[int] = Query(None, description="Durée exacte en secondes"),
    page: int = Query(1, ge=1),
    perPage: int = Query(5, gt=0),
    per_page: Optional[int] = Query(None, alias="per_page"),
    db: Session = Depends(get_db),
):
    if per_page is not None:
        perPage = per_page

    q = (
        db.query(Video)
          .options(
              joinedload(Video.user),
              joinedload(Video.formats)
          )
    )

    if name:
        q = q.filter(Video.name.like(f"%{name}%"))

    if user:
        if user.isdigit():
            q = q.filter(Video.user_id == int(user))
        else:
            from models.user import User as UserModel
            subq = db.query(UserModel.id).filter(UserModel.username.like(f"%{user}%"))
            q = q.filter(Video.user_id.in_(subq))

    if duration is not None:
        q = q.filter(Video.duration == duration)

    total_items = q.count()
    total_pages = math.ceil(total_items / perPage) if total_items else 0

    if total_items == 0:
        if page != 1:
            raise HTTPException(
                status_code=400,
                detail={"message": "Bad Request", "code": 10010, "data": ["Invalid page"]}
            )
        return {"message": "OK", "data": [], "pager": {"current": 1, "total": 0}}

    if page > total_pages:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10010, "data": ["Invalid page"]}
        )

    q = q.order_by(desc(Video.id))

    offset = (page - 1) * perPage
    videos: List[Video] = q.offset(offset).limit(perPage).all()

    data = []
    for v in videos:
        data.append({
            "id": v.id,
            "source": v.source,
            "created_at": v.created_at,
            "views": v.view,           
            "enabled": v.enabled,
            "user": {
                "id": v.user.id,
                "username": v.user.username,
                "pseudo": v.user.pseudo,
                "created_at": v.user.created_at,
            },
            "format": _format_dict_from_video(v),
        })

    return {
        "message": "OK",
        "data": data,
        "pager": {"current": page, "total": total_pages},
    }
