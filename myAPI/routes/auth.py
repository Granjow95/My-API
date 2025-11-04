from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import or_
from datetime import datetime, timezone

from db.database import get_db
from models.user import User
from models.token import Token
from utils.security import verify_password, create_access_token
from schemas.auth import AuthRequest

router = APIRouter()


@router.post("/", status_code=status.HTTP_201_CREATED)
def login(payload: AuthRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(
        or_(User.username == payload.login, User.email == payload.login)
    ).first()

    if not user or not verify_password(payload.password, user.password):
        raise HTTPException(
            status_code=400,
            detail={"message": "Bad Request", "code": 10002,
                    "data": ["Invalid credentials"]}
        )

    db.query(Token).filter(
        Token.expired_at < datetime.now(timezone.utc).replace(tzinfo=None)
    ).delete(synchronize_session=False)

    db.query(Token).filter(Token.user_id == user.id).delete(
        synchronize_session=False)
    db.commit()

    token_str, exp = create_access_token(str(user.id))
    db_token = Token(code=token_str, expired_at=exp, user_id=user.id)
    db.add(db_token)
    db.commit()
    db.refresh(db_token)

    return {
        "message": "OK",
        "data": {
            "token": token_str,
            "user": {
                "id": user.id,
                "username": user.username,
                "pseudo": user.pseudo,
                "created_at": user.created_at,
                "email": user.email
            }
        }
    }
