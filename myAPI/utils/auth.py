from fastapi import Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from db.database import get_db
from models.user import User
from models.token import Token
from datetime import datetime

def _unauthorized():
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"message": "Unauthorized"}
    )

def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token_code = request.headers.get("Authorization")
    if not token_code:
        _unauthorized()

    token = db.query(Token).filter(Token.code == token_code.strip()).first()
    if not token:
        _unauthorized()

    if token.expired_at < datetime.utcnow():
        _unauthorized()

    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        _unauthorized()

    return user
