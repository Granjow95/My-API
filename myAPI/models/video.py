from sqlalchemy import Column, Integer, String, DateTime, Boolean, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from db.database import Base

class Video(Base):
    __tablename__ = "video"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(45), nullable=False)
    duration = Column(Integer, nullable=True)
    source = Column(String(45), nullable=False)
    created_at = Column(DateTime, nullable=False, default=func.now())
    view = Column(Integer, nullable=False, default=0)
    enabled = Column(Boolean, nullable=False, default=True)

    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    user = relationship("User", back_populates="videos")

    formats = relationship(
        "VideoFormat",
        back_populates="video",
        cascade="all, delete-orphan"
    )
    comments = relationship(
        "Comment",
        back_populates="video",
        cascade="all, delete-orphan"
    )
