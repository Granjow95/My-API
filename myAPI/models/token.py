from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from db.database import Base

class Token(Base):
    __tablename__ = "token"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(512), nullable=False, unique=True)
    expired_at = Column(DateTime, nullable=False)
    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)

    user = relationship("User", back_populates="tokens")

    __table_args__ = (
        Index("idx_token_user_id", "user_id"),
        Index("idx_token_expired_at", "expired_at"),
    )
