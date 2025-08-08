from fastapi import APIRouter, Depends, status, HTTPException
from sqlalchemy.orm import Session

from db.database import get_db
from models.user import User
from schemas.user import UserCreate
from utils.security import hash_password
from utils.auth import get_current_user

router = APIRouter()

@router.post("/", status_code=status.HTTP_201_CREATED, response_model=dict)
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
        password=hash_password(user.password),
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

@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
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