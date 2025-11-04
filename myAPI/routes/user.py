from fastapi import APIRouter, Depends, status, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc
from typing import Optional, List
import math

from db.database import get_db
from models.user import User
from utils.security import hash_password
from utils.auth import get_current_user
from schemas.user import UserCreate, UserUpdate

router = APIRouter()


@router.post("/user", status_code=status.HTTP_201_CREATED, response_model=dict)
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    errors = []

    if db.query(User).filter(User.email == user.email).first():
        errors.append("Email déjà utilisé")
    if db.query(User).filter(User.username == user.username).first():
        errors.append("Username déjà utilisé")

    if errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001, "data": errors}
        )

    new_user = User(
        username=user.username,
        pseudo=user.pseudo,
        email=user.email,
        password=hash_password(user.password)
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "message": "OK",
        "data": {
            "id": new_user.id,
            "username": new_user.username,
            "pseudo": new_user.pseudo,
            "created_at": new_user.created_at,
            "email": new_user.email
        }
    }


@router.put("/user/{user_id}", status_code=status.HTTP_200_OK, response_model=dict)
def update_user(
    user_id: int,
    payload: UserUpdate,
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

    errors: list[str] = []

    if payload.username is not None:
        exists_username = (
            db.query(User)
              .filter(and_(User.username == payload.username, User.id != user_id))
              .first()
        )
        if exists_username:
            errors.append("Username déjà utilisé")

    if payload.email is not None:
        exists_email = (
            db.query(User)
              .filter(and_(User.email == payload.email, User.id != user_id))
              .first()
        )
        if exists_email:
            errors.append("Email déjà utilisé")

    if errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10001, "data": errors}
        )

    if payload.username is not None:
        user.username = payload.username
    if payload.pseudo is not None:
        user.pseudo = payload.pseudo
    if payload.email is not None:
        user.email = payload.email
    if payload.password is not None:
        user.password = hash_password(payload.password)

    db.commit()
    db.refresh(user)

    return {
        "message": "OK",
        "data": {
            "id": user.id,
            "username": user.username,
            "pseudo": user.pseudo,
            "created_at": user.created_at,
            "email": user.email
        },
    }


@router.delete("/user/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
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

    db.delete(user)
    db.commit()
    return None


@router.get("/users", status_code=status.HTTP_200_OK, response_model=dict)
def list_users(
    pseudo: Optional[str] = Query(
        None, description="Filtre partiel sur le pseudo"),
    page: int = Query(1, ge=1, description="Numéro de page (>=1)"),
    perPage: int = Query(5, gt=0, description="Éléments par page"),
    per_page: Optional[int] = Query(
        None, alias="per_page", description="Alias accepté"),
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
                detail={"message": "Bad Request",
                        "code": 10010, "data": ["Invalid page"]}
            )
        return {
            "message": "OK",
            "data": [],
            "pager": {"current": 1, "total": 0},
        }

    if page > total_pages:
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request",
                    "code": 10010, "data": ["Invalid page"]}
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


@router.get("/user/{user_id}", status_code=status.HTTP_200_OK, response_model=dict)
def get_user_by_id(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"message": "Not found"}
        )

    data = {
        "id": user.id,
        "username": user.username,
        "pseudo": user.pseudo,
        "created_at": user.created_at,
    }

    if current_user.id == user.id:
        data["email"] = user.email

    return {
        "message": "OK",
        "data": data
    }
