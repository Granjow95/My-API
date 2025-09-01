from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from routes import user, video, auth

app = FastAPI()

PUBLIC_DIR = Path("public")
(PUBLIC_DIR / "videos").mkdir(parents=True, exist_ok=True)

app.mount("/public", StaticFiles(directory=str(PUBLIC_DIR)), name="public")

app.include_router(user.router, tags=["User"])
app.include_router(video.router, tags=["Video"])
app.include_router(auth.router, prefix="/auth", tags=["Auth"])
