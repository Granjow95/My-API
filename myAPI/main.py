from fastapi import FastAPI
from routes import user, video, auth

app = FastAPI()

app.include_router(user.router, prefix="/user", tags=["User"])
app.include_router(video.router, prefix="/video", tags=["Video"])
app.include_router(auth.router, prefix="/auth", tags=["Auth"])
