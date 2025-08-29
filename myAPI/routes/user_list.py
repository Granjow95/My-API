from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from typing import List, Optional
import math

from db.database import get_db
from models.user import User

router = APIRouter()

@router.get("/users", status_code=status.HTTP_200_OK, response_model=dict)
def list_users(
    pseudo: Optional[str] = Query(None, description="Filtre partiel sur le pseudo"),
    page: int = Query(1, ge=1, description="Numéro de page (>=1)"),
    perPage: int = Query(5, gt=0, description="Éléments par page"),
    per_page: Optional[int] = Query(None, alias="per_page", description="Alias accepté par le sujet principal"),
    db: Session = Depends(get_db),
):
    if per_page is not None:
        perPage = per_page

    q = db.query(User)
    if pseudo:
        q = q.filter(User.pseudo.like(f"%{pseudo}%"))

    total_items = q.count()
    total_pages = math.ceil(total_items / perPage) if total_items else 0

    if total_items == 0:
        if page != 1:
            raise HTTPException(
                status_code=400,
                detail={"message": "Bad Request", "code": 10010, "data": ["Invalid page"]}
            )
        return {
            "message": "OK",
            "data": [],
            "pager": {"current": 1, "total": 0},
        }

    if page > total_pages:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10010, "data": ["Invalid page"]}
        )

    q = q.order_by(desc(User.id))

    offset = (page - 1) * perPage
    users: List[User] = q.offset(offset).limit(perPage).all()

    data = [
        {
            "id": u.id,
            "username": u.username,
            "pseudo": u.pseudo,
            "created_at": u.created_at,
        }
        for u in users
    ]

    return {
        "message": "OK",
        "data": data,
        "pager": {"current": page, "total": total_pages},
    }
