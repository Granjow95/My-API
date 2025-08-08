from pydantic import BaseModel

class AuthRequest(BaseModel):
    login: str      
    password: str

class TokenUser(BaseModel):
    id: int
    username: str
    pseudo: str | None = None
    created_at: str
    email: str

class AuthResponse(BaseModel):
    token: str
    user: TokenUser
