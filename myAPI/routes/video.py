import json
import shlex
import shutil
import subprocess
import logging
from uuid import uuid4
from pathlib import Path
from typing import Optional, List
import math

from fastapi import (
    APIRouter, Depends, status, HTTPException,
    UploadFile, File, Form, Query, Request, Body, Path as PathParam,
    Response
)
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, desc

from db.database import get_db
from models.user import User
from models.video import Video
from models.video_format import VideoFormat
from models.comment import Comment
from utils.auth import get_current_user

router = APIRouter()
log = logging.getLogger(__name__)

VIDEO_DIR = Path("public") / "videos"
PUBLIC_ROOT = VIDEO_DIR.parent.resolve()
ALLOWED_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
ALLOWED_FORMATS = {"1080", "720", "480", "360", "240", "144"}
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


def _format_dict_from_video(video: Video) -> dict:
    """Construit l'objet 'format' attendu avec les 6 clés, vides si manquantes."""
    fm = {vf.code: vf.uri for vf in (getattr(video, "formats", None) or [])}
    return {
        "1080": fm.get("1080", ""),
        "720":  fm.get("720",  ""),
        "480":  fm.get("480",  ""),
        "360":  fm.get("360",  ""),
        "240":  fm.get("240",  ""),
        "144":  fm.get("144",  ""),
    }


def _build_absolute_url(request: Request, public_path: str) -> str:
    """Construit l'URL absolue depuis un chemin public (ex: /public/videos/1/abc.mp4)."""
    base = str(request.base_url).rstrip("/")
    return f"{base}{public_path}"


def probe_duration_seconds(path: Path) -> Optional[float]:
    """
    Retourne la durée (en secondes) via ffprobe. None si indisponible/erreur.
    Couvre format.duration puis streams[].duration (max).
    """
    if shutil.which("ffprobe") is None:
        log.warning("ffprobe introuvable dans le PATH")
        return None

    try:
        cmd = f'ffprobe -v quiet -print_format json -show_format -show_streams {shlex.quote(str(path))}'
        out = subprocess.check_output(cmd, shell=True)
        info = json.loads(out)

        dur = info.get("format", {}).get("duration")
        if dur is not None:
            try:
                return float(dur)
            except (ValueError, TypeError):
                pass

        streams = info.get("streams", []) or []
        candidates = []
        for s in streams:
            sd = s.get("duration")
            if sd is not None:
                try:
                    candidates.append(float(sd))
                except (ValueError, TypeError):
                    continue
        if candidates:
            return max(candidates)

        return None
    except subprocess.CalledProcessError as e:
        log.warning("ffprobe failed (rc=%s): %s", e.returncode, e)
        return None
    except Exception as e:
        log.exception("ffprobe unexpected error: %s", e)
        return None


@router.post("/user/{user_id}/video", status_code=status.HTTP_201_CREATED, response_model=dict)
async def create_video_for_user(
    request: Request,
    user_id: int,
    name: str = Form(...),
    source: UploadFile = File(...),
    duration: Optional[int] = Form(None),
    return_absolute_url: bool = Query(
        False, description="Si true, ajoute 'source_url' absolue dans la réponse."),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={
                            "message": "Forbidden"})

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={
                            "message": "Not found"})

    errors = []
    if not name or not name.strip():
        errors.append("Le champ 'name' est obligatoire.")
    if not source or not source.filename:
        errors.append("Aucun fichier reçu dans 'source'.")
    if errors:
        raise HTTPException(status_code=400, detail={
                            "message": "Bad Request", "code": 10001, "data": errors})

    ext = Path(source.filename).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail={
                            "message": "Bad Request", "code": 10002, "data": [f"Extension non autorisée: {ext}"]})

    if source.content_type and not source.content_type.startswith("video/"):
        raise HTTPException(status_code=400, detail={"message": "Bad Request", "code": 10003, "data": [
                            f"Type MIME invalide: {source.content_type}"]})

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_FILE_BYTES:
                raise HTTPException(status_code=400, detail={
                                    "message": "Bad Request", "code": 10004, "data": ["Fichier trop volumineux (header)"]})
        except ValueError:
            pass

    user_dir = VIDEO_DIR / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    unique_name = f"{uuid4().hex}{ext}"
    disk_path = user_dir / unique_name
    public_path = f"/public/videos/{user_id}/{unique_name}"

    bytes_written = 0
    try:
        with disk_path.open("wb") as f:
            while True:
                chunk = await source.read(CHUNK_SIZE)
                if not chunk:
                    break
                f.write(chunk)
                bytes_written += len(chunk)
                if bytes_written > MAX_FILE_BYTES:
                    try:
                        disk_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    raise HTTPException(status_code=400, detail={
                                        "message": "Bad Request", "code": 10004, "data": ["Fichier trop volumineux"]})
    except HTTPException:
        raise
    except Exception:
        try:
            disk_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(status_code=500, detail={
                            "message": "Internal Server Error", "code": 10005, "data": ["Echec d'écriture du fichier"]})

    if duration is None:
        d = probe_duration_seconds(disk_path)
        if d is not None:
            duration = int(d)
    else:
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            duration = None

    video = Video(
        name=name.strip(),
        source=public_path,
        user_id=user.id,
        enabled=True,
        views=0,
        duration=duration
    )

    try:
        db.add(video)
        db.commit()
        db.refresh(video)
    except Exception:
        try:
            disk_path.unlink(missing_ok=True)
        except Exception:
            pass
        db.rollback()
        raise HTTPException(status_code=500, detail={
                            "message": "Internal Server Error", "code": 10006, "data": ["Echec d'enregistrement en base"]})

    created_iso = video.created_at.isoformat() if getattr(
        video, "created_at", None) else None
    payload = {
        "id": video.id,
        "name": video.name,
        "duration": video.duration,
        "source": video.source,
        "created_at": created_iso,
        "views": video.views,
        "enabled": video.enabled,
        "user": {
            "id": user.id,
            "username": user.username,
            "pseudo": user.pseudo,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "email": user.email,
        },
        "format": _format_dict_from_video(video)
    }
    if return_absolute_url:
        payload["source_url"] = _build_absolute_url(request, video.source)

    return {"message": "OK", "data": payload}


@router.get("/videos", status_code=status.HTTP_200_OK, response_model=dict)
def list_videos(
    name: Optional[str] = Query(
        None, description="Recherche partielle (insensible à la casse) sur le nom de la vidéo"),
    user: Optional[str] = Query(
        None, description="id utilisateur OU chaîne cherchant dans username/pseudo"),
    duration: Optional[int] = Query(
        None, description="Durée exacte (en secondes)"),
    page: int = Query(1, ge=1, description="Numéro de page (>=1)"),
    perPage: int = Query(5, gt=0, description="Éléments par page"),
    per_page: Optional[int] = Query(
        None, alias="per_page", description="Alias accepté"),
    db: Session = Depends(get_db),
):
    if per_page is not None:
        perPage = per_page

    q = (
        db.query(Video)
          .options(joinedload(Video.formats), joinedload(Video.user))
          .order_by(desc(Video.id))
    )

    if name:
        like = f"%{name.strip()}%"
        q = q.filter(Video.name.ilike(like))

    if user:
        u = str(user).strip()
        if u.isdigit():
            q = q.filter(Video.user_id == int(u))
        else:
            q = q.join(User, User.id == Video.user_id).filter(
                or_(
                    User.username.ilike(f"%{u}%"),
                    User.pseudo.ilike(f"%{u}%"),
                )
            )

    if duration is not None:
        q = q.filter(Video.duration == duration)

    total_items = q.count()
    total_pages = math.ceil(total_items / perPage) if total_items else 0

    if total_items == 0:
        if page != 1:
            raise HTTPException(status_code=400, detail={
                                "message": "Bad Request", "code": 10010, "data": ["Invalid page"]})
        return {"message": "OK", "data": [], "pager": {"current": 1, "total": 0}}

    if page > total_pages:
        raise HTTPException(status_code=400, detail={
                            "message": "Bad Request", "code": 10010, "data": ["Invalid page"]})

    offset = (page - 1) * perPage
    videos: List[Video] = q.offset(offset).limit(perPage).all()

    data = []
    for v in videos:
        user_obj = None
        if v.user:
            user_obj = {
                "id": v.user.id,
                "username": v.user.username,
                "pseudo": v.user.pseudo,
                "created_at": v.user.created_at.isoformat() if getattr(v.user, "created_at", None) else None,
            }
        data.append({
            "id": v.id,
            "source": v.source,
            "created_at": v.created_at.isoformat() if getattr(v, "created_at", None) else None,
            "views": v.views,
            "enabled": v.enabled,
            "user": user_obj,
            "format": _format_dict_from_video(v),
        })

    return {"message": "OK", "data": data, "pager": {"current": page, "total": total_pages}}


@router.get("/user/{user_id}/videos", status_code=status.HTTP_200_OK, response_model=dict)
def list_videos_by_user(
    user_id: int,
    page: int = Query(1, ge=1, description="Numéro de page (>=1)"),
    perPage: int = Query(5, gt=0, description="Éléments par page"),
    per_page: Optional[int] = Query(
        None, alias="per_page", description="Alias accepté"),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail={"message": "Not found"})

    if per_page is not None:
        perPage = per_page

    q = (
        db.query(Video)
          .filter(Video.user_id == user_id)
          .options(joinedload(Video.formats), joinedload(Video.user))
          .order_by(desc(Video.id))
    )

    total_items = q.count()
    total_pages = math.ceil(total_items / perPage) if total_items else 0

    if total_items == 0:
        if page != 1:
            raise HTTPException(status_code=400, detail={
                                "message": "Bad Request", "code": 10010, "data": ["Invalid page"]})
        return {"message": "OK", "data": [], "pager": {"current": 1, "total": 0}}

    if page > total_pages:
        raise HTTPException(status_code=400, detail={
                            "message": "Bad Request", "code": 10010, "data": ["Invalid page"]})

    offset = (page - 1) * perPage
    videos: List[Video] = q.offset(offset).limit(perPage).all()

    data = []
    for v in videos:
        user_obj = None
        if v.user:
            user_obj = {
                "id": v.user.id,
                "username": v.user.username,
                "pseudo": v.user.pseudo,
                "created_at": v.user.created_at.isoformat() if getattr(v.user, "created_at", None) else None,
            }
        data.append({
            "id": v.id,
            "source": v.source,
            "created_at": v.created_at.isoformat() if getattr(v, "created_at", None) else None,
            "views": v.views,
            "enabled": v.enabled,
            "user": user_obj,
            "format": _format_dict_from_video(v),
        })

    return {"message": "OK", "data": data, "pager": {"current": page, "total": total_pages}}


@router.patch("/video/{video_id}", status_code=status.HTTP_200_OK, response_model=dict)
def encode_video_by_id(
    video_id: int = PathParam(..., ge=1),
    format: str = Body(..., description="1080|720|480|360|240|144"),
    file: str = Body(...,
                     description="URI public encodé ex: /public/videos/1/xxx_480.mp4"),
    db: Session = Depends(get_db),
):
    fmt = (format or "").strip()
    uri = (file or "").strip()

    if fmt not in ALLOWED_FORMATS:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": [f"format invalide: {fmt}. Autorisés: {sorted(ALLOWED_FORMATS)}"]}
        )
    if not uri:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["file ne peut pas être vide"]}
        )
    if not (uri.startswith("/public/") or uri.startswith("public/")):
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["file doit pointer vers /public/..."]}
        )

    video = (
        db.query(Video)
        .options(joinedload(Video.user), joinedload(Video.formats))
        .filter(Video.id == video_id)
        .first()
    )
    if not video:
        raise HTTPException(status_code=404, detail={"message": "Not found"})

    norm_uri = uri[1:] if uri.startswith("/") else uri
    disk_rel = Path(norm_uri)
    try:
        disk_abs = (Path.cwd() / disk_rel).resolve()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["file path invalide"]}
        )

    try:
        disk_abs.relative_to(PUBLIC_ROOT)
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["file doit être sous /public"]}
        )

    expected_dir = (VIDEO_DIR / str(video.user_id)).resolve()
    try:
        disk_abs.relative_to(expected_dir)
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": [f"file doit se trouver dans /public/videos/{video.user_id}/"]}
        )

    if not (disk_abs.exists() and disk_abs.is_file()):
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["file introuvable sur le disque"]}
        )

    stored_uri = norm_uri if norm_uri.startswith("public/") else f"public/{norm_uri}" \
        if not norm_uri.startswith("public/") else norm_uri
    stored_uri = "/" + \
        stored_uri if not stored_uri.startswith("/") else stored_uri

    vf = next((f for f in (video.formats or []) if f.code == fmt), None)
    if vf:
        vf.uri = stored_uri
    else:
        db.add(VideoFormat(video_id=video.id, code=fmt, uri=stored_uri))

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001, "data": [
                "Impossible d'enregistrer le format encodé"]}
        )

    video = (
        db.query(Video)
        .options(joinedload(Video.user), joinedload(Video.formats))
        .filter(Video.id == video_id)
        .first()
    )

    user_obj = None
    if video.user:
        user_obj = {
            "id": video.user.id,
            "username": video.user.username,
            "pseudo": video.user.pseudo,
            "created_at": video.user.created_at.isoformat() if getattr(video.user, "created_at", None) else None,
        }

    data = {
        "id": video.id,
        "source": video.source,
        "created_at": video.created_at.isoformat() if getattr(video, "created_at", None) else None,
        "views": video.views,
        "enabled": video.enabled,
        "user": user_obj,
        "format": _format_dict_from_video(video),
    }
    return {"message": "OK", "data": data}


@router.put("/video/{video_id}", status_code=status.HTTP_200_OK, response_model=dict)
def update_video(
    video_id: int,
    name: Optional[str] = Body(None, description="Nouveau nom de la vidéo"),
    user: Optional[int] = Body(
        None, description="Nouvel owner user_id (réassignation)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = (
        db.query(Video)
        .options(joinedload(Video.user), joinedload(Video.formats))
        .filter(Video.id == video_id)
        .first()
    )
    if not video:
        raise HTTPException(status_code=404, detail={"message": "Not found"})

    if current_user.id != video.user_id:
        raise HTTPException(status_code=403, detail={"message": "Forbidden"})

    changes = []

    if name is not None:
        new_name = str(name).strip()
        if not new_name:
            raise HTTPException(
                status_code=400,
                detail={"message": "Bad Request", "code": 10001,
                        "data": ["'name' ne peut pas être vide"]}
            )
        if new_name != video.name:
            video.name = new_name
            changes.append("name")

    if user is not None:
        try:
            new_user_id = int(user)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail={"message": "Bad Request", "code": 10001,
                        "data": ["'user' doit être un entier"]}
            )

        target_user = db.query(User).filter(User.id == new_user_id).first()
        if not target_user:
            raise HTTPException(status_code=404, detail={
                                "message": "Not found"})

        if new_user_id != video.user_id:
            video.user_id = new_user_id
            changes.append("user")

    if not changes:
        user_obj = None
        if video.user:
            user_obj = {
                "id": video.user.id,
                "username": video.user.username,
                "pseudo": video.user.pseudo,
                "created_at": video.user.created_at.isoformat() if getattr(video.user, "created_at", None) else None,
            }
            if current_user.id == video.user_id:
                user_obj["email"] = video.user.email

        data = {
            "id": video.id,
            "source": video.source,
            "created_at": video.created_at.isoformat() if getattr(video, "created_at", None) else None,
            "views": video.views,
            "enabled": video.enabled,
            "user": user_obj,
            "format": _format_dict_from_video(video),
        }
        return {"message": "OK", "data": data}

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["Impossible de mettre à jour la vidéo"]}
        )

    video = (
        db.query(Video)
        .options(joinedload(Video.user), joinedload(Video.formats))
        .filter(Video.id == video_id)
        .first()
    )

    user_obj = None
    if video.user:
        user_obj = {
            "id": video.user.id,
            "username": video.user.username,
            "pseudo": video.user.pseudo,
            "created_at": video.user.created_at.isoformat() if getattr(video.user, "created_at", None) else None,
        }
        if current_user.id == video.user_id:
            user_obj["email"] = video.user.email

    data = {
        "id": video.id,
        "source": video.source,
        "created_at": video.created_at.isoformat() if getattr(video, "created_at", None) else None,
        "views": video.views,
        "enabled": video.enabled,
        "user": user_obj,
        "format": _format_dict_from_video(video),
    }
    return {"message": "OK", "data": data}


@router.delete("/video/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_video(
    video_id: int = PathParam(..., ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = (
        db.query(Video)
        .options(joinedload(Video.formats), joinedload(Video.user))
        .filter(Video.id == video_id)
        .first()
    )
    if not video:
        raise HTTPException(status_code=404, detail={"message": "Not found"})

    if current_user.id != video.user_id:
        raise HTTPException(status_code=403, detail={"message": "Forbidden"})

    def _safe_unlink(uri: Optional[str]):
        if not uri:
            return
        u = uri.strip()
        if u.startswith("./"):
            u = u[2:]
        if u.startswith("/"):
            u = u[1:]
        p = Path(u)
        try:
            p.unlink(missing_ok=True)
        except Exception:
            log.warning("Impossible de supprimer le fichier: %s", p)

    _safe_unlink(video.source)

    for vf in (video.formats or []):
        _safe_unlink(vf.uri)

    try:
        for vf in (video.formats or []):
            db.delete(vf)
        db.delete(video)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail={"message": "Internal Server Error", "code": 10007,
                    "data": ["Echec de suppression en base"]},
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/video/{video_id}/comment", status_code=status.HTTP_201_CREATED, response_model=dict)
def create_comment_for_video(
    video_id: int = PathParam(..., ge=1),
    body: Optional[str] = Body(
        None, embed=True, description="Contenu du commentaire"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail={"message": "Not found"})

    text = (body or "").strip()
    if text == "":
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["'body' is required"]}
        )

    comment = Comment(
        body=text,
        user_id=current_user.id,
        video_id=video.id,
    )

    try:
        db.add(comment)
        db.commit()
        db.refresh(comment)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001,
                    "data": ["unable to save comment"]}
        )

    user_obj = {
        "id": current_user.id,
        "username": current_user.username,
        "pseudo": current_user.pseudo,
        "created_at": current_user.created_at.isoformat() if getattr(current_user, "created_at", None) else None,
    }
    if getattr(current_user, "email", None):
        user_obj["email"] = current_user.email

    return {
        "message": "OK",
        "data": {
            "id": comment.id,
            "body": comment.body,
            "user": user_obj,
        }
    }


@router.get("/video/{video_id}/comments", status_code=status.HTTP_200_OK, response_model=dict)
def list_comments_for_video(
    video_id: int = PathParam(..., ge=1),
    page: int = Query(1, ge=1, description="Numéro de page (>=1)"),
    perPage: int = Query(5, gt=0, description="Éléments par page"),
    per_page: Optional[int] = Query(
        None, alias="per_page", description="Alias accepté"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail={"message": "Not found"})

    if per_page is not None:
        perPage = per_page

    q = (
        db.query(Comment, User)
          .join(User, User.id == Comment.user_id)
          .filter(Comment.video_id == video_id)
          .order_by(desc(Comment.id))
    )

    total_items = q.count()
    total_pages = math.ceil(total_items / perPage) if total_items else 0

    if total_items == 0:
        if page != 1:
            raise HTTPException(
                status_code=400,
                detail={"message": "Bad Request",
                        "code": 10010, "data": ["Invalid page"]}
            )
        return {"message": "OK", "data": [], "pager": {"current": 1, "total": 0}}

    if page > total_pages:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request",
                    "code": 10010, "data": ["Invalid page"]}
        )

    offset = (page - 1) * perPage
    rows = q.offset(offset).limit(perPage).all()

    data = []
    for c, u in rows:
        user_obj = {
            "id": u.id,
            "username": u.username,
            "pseudo": u.pseudo,
            "created_at": u.created_at.isoformat() if getattr(u, "created_at", None) else None,
        }
        if current_user.id == u.id and getattr(u, "email", None):
            user_obj["email"] = u.email

        data.append({
            "id": c.id,
            "body": c.body,
            "user": user_obj,
        })

    return {"message": "OK", "data": data, "pager": {"current": page, "total": total_pages}}
