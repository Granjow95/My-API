from fastapi import APIRouter

router = APIRouter()


@router.get("/")
def get_videos():
    return {"message": "Liste des vidéos"}
