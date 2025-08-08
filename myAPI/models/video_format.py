from sqlalchemy import Column, Integer, String, ForeignKey
from sqlalchemy.orm import relationship
from db.database import Base

class VideoFormat(Base):
    __tablename__ = "video_format"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(45), nullable=False)
    uri = Column(String(45), nullable=False)
    video_id = Column(Integer, ForeignKey("video.id"), nullable=False)

    video = relationship("Video", back_populates="formats")
