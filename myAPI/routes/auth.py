from fastapi import APIRouter

router = APIRouter()


@router.get("/")
def auth():
    return {"message": "Connexion et inscription des utilisateurs"}
