from fastapi import APIRouter, Depends, status, HTTPException
from sqlalchemy.orm import Session
from db.database import get_db
from models.user import User
from schemas.user import UserCreate, UserResponse
from utils.security import hash_password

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
            detail={
                "message": "Bad Request",
                "code": 10001,
                "data": errors
            }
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
        "message": "Ok",
        "data": {
            "id": new_user.id,
            "username": new_user.username,
            "pseudo": new_user.pseudo,
            "created_at": new_user.created_at,
            "email": new_user.email
        }
    }
